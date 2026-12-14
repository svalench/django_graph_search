"""Single-client retrieval benchmark. No HTTP, rendering or index build in timed region."""

import gzip
import hashlib
import json
import math
import platform
import random
from collections import defaultdict
from importlib.metadata import version
from pathlib import Path
from statistics import median, mean

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django_graph_search.component_registry import get_shared_components

from ...inventory import SIZE
from ...models import Product
from ...queries import cases
from ...search import run, MODES, LIMIT


def score(skus, relevant):
    positions = [pos for pos, sku in enumerate(skus, 1) if sku in relevant]
    ideal = sum(1 / math.log2(pos + 1) for pos in range(1, min(LIMIT, len(relevant)) + 1))
    return {
        "hit1": int(positions[:1] == [1]),
        "hit10": int(bool(positions)),
        "mrr10": 1 / positions[0] if positions else 0,
        "ndcg10": sum(1 / math.log2(pos + 1) for pos in positions) / ideal,
    }


def summarize(samples):
    times = sorted(row["ms"] for row in samples)
    return {
        "n": len(times),
        "p50_ms": round(median(times), 3),
        "p95_ms": round(times[math.ceil(0.95 * len(times)) - 1], 3),
        **{
            key: round(mean(row[key] for row in samples), 5)
            for key in ("hit1", "hit10", "mrr10", "ndcg10")
        },
    }


def environment():
    import torch

    with connection.cursor() as cursor:
        if settings.POSTGRES:
            cursor.execute("SHOW server_version")
            db = f"PostgreSQL {cursor.fetchone()[0]}"
            cursor.execute("SELECT extversion FROM pg_extension WHERE extname='vector'")
            backend = f"pgvector {cursor.fetchone()[0]}"
        else:
            cursor.execute("SELECT sqlite_version()")
            db = f"SQLite {cursor.fetchone()[0]}"
            backend = f"FAISS {version('faiss-cpu')}"
    return {
        "source": f"django-graph-search {version('django-graph-search')}",
        "database": db,
        "backend": backend,
        "model": settings.MODEL,
        "revision": settings.REVISION,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "torch_threads": torch.get_num_threads(),
        **{
            p: version(p)
            for p in ("django", "django-graph-search", "sentence-transformers", "torch")
        },
    }


def measure(workload, rounds, progress, modes):
    rng = random.Random(83)
    grouped = defaultdict(list)
    trials = []
    for mode in modes:
        for query in ("VX00000", "portable speaker", "кофе"):
            run(query, mode)
    for cycle in range(rounds):
        tasks = [
            (group, query, relevant, mode)
            for group, query, relevant in workload
            for mode in modes
        ]
        rng.shuffle(tasks)
        for group, query, relevant, mode in tasks:
            rows, ms, routing = run(query, mode)
            skus = [row.sku for row in rows]
            trial = {
                "round": cycle + 1,
                "group": group,
                "query": query,
                "mode": mode,
                "ms": round(ms, 6),
                "top10": skus,
                **score(skus, relevant),
            }
            if routing:
                trial["ranking"] = routing
            grouped[mode, group].append(trial)
            grouped[mode, "all"].append(trial)
            trials.append(trial)
        progress(f"Round {cycle + 1}/{rounds} complete")
    summary = {
        f"{mode}.{group}": summarize(samples)
        for (mode, group), samples in sorted(grouped.items())
    }
    return summary, trials


class Command(BaseCommand):
    help = "Run the labeled workload and save raw rankings, times and aggregate metrics."

    def add_arguments(self, parser):
        parser.add_argument(
            "--balanced", action="store_true", help="Separate 50/50 hybrid check"
        )
        parser.add_argument("--rounds", type=int, default=5)
        parser.add_argument("--output", type=Path)

    def handle(self, *args, **options):
        workload = list(cases())
        if options["rounds"] < 1:
            raise CommandError("Use at least one round.")
        store = get_shared_components()[1]
        rows = dict(Product.objects.order_by("sku").values_list("sku", "search_text"))
        if len(rows) != SIZE or store.count_documents() != SIZE:
            raise CommandError("Run seed_store before benchmarking.")
        if any(not relevant or not relevant.issubset(rows) for _, _, relevant in workload):
            raise CommandError("The labels do not match this catalog.")
        env = environment()
        modes = ("balanced",) if options["balanced"] else MODES
        summary, trials = measure(workload, options["rounds"], self.stdout.write, modes)
        report = {
            "environment": env,
            "catalog_size": SIZE,
            "rounds": options["rounds"],
            "catalog_sha256": hashlib.sha256(
                json.dumps(rows, sort_keys=True).encode()
            ).hexdigest(),
            "summary": summary,
            "trials": trials,
        }
        variant = "balanced" if options["balanced"] else "default"
        backend = "postgres" if settings.POSTGRES else "sqlite"
        path = options["output"] or settings.DATA / f"{backend}-{variant}.json"
        data = (json.dumps(report, ensure_ascii=False) + "\n").encode()
        path.write_bytes(gzip.compress(data, mtime=0) if path.suffix == ".gz" else data)
        for mode in modes:
            self.stdout.write(f"{mode}: {summary[mode + '.all']}")
