"""One front end for the live Django shop and the portable benchmark replay."""

import gzip
import json
from functools import lru_cache
from statistics import median

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from .inventory import DEPARTMENTS
from .models import Product
from .queries import cases
from .search import MODES, run


@lru_cache(maxsize=1)
def questions():
    return {q: (group, relevant) for group, q, relevant in cases()}


@lru_cache(maxsize=1)
def benchmark_data():
    reports = {}
    for key in ("postgres", "sqlite"):
        summary, timings, answers = {}, {}, {}
        for variant in ("default", "balanced"):
            path = settings.BASE_DIR / "reports" / f"{key}-{variant}.json.gz"
            if not path.exists():
                continue
            with gzip.open(path, "rt", encoding="utf-8") as handle:
                data = json.load(handle)
            summary.update(data["summary"])
            for trial in data["trials"]:
                query, mode = trial["query"], trial["mode"]
                timings.setdefault((query, mode), []).append(trial["ms"])
                if trial["round"] == 1:
                    answers.setdefault(query, {})[mode] = {
                        "ids": trial["top10"],
                        "ranking": trial.get("ranking"),
                    }
        for (query, mode), values in timings.items():
            answers[query][mode]["ms"] = median(values)
        reports[key] = {"summary": summary, "answers": answers}
    return reports


def page_data(replay=False):
    # The 50 brands share 2,000 variants. Send each variant's details just once
    # so the offline replay can include every SKU without repeating the full text.
    rows = Product.objects.order_by("sku").values_list(
        "sku", "name", "price", "kind", "color", "department__name", "tags__name"
    )
    variants, products = {}, {}
    for sku, name, price, kind, color, department, tag in rows.iterator(chunk_size=5000):
        brand, _, suffix = name.partition(" ")
        variant = (suffix, kind, color, department, tag)
        products[sku] = (brand, variants.setdefault(variant, len(variants)), price)
    return {
        "replay": replay,
        "backend": "postgres" if settings.POSTGRES else "sqlite",
        "products": products,
        "variants": list(variants),
        "departments": DEPARTMENTS,
        "reports": benchmark_data(),
        "queries": {q: [group, sorted(keys)] for q, (group, keys) in questions().items()},
    }


@require_GET
def storefront(request):
    return render(request, "store.html", {"store": page_data()})


@require_GET
def compare(request):
    query = request.GET.get("q", "").strip()
    if not query or len(query) > 160 or len(query.split()) > 20:
        return JsonResponse({"error": "Use 1–20 words, up to 160 characters."}, status=400)
    mix = {"70": "hybrid", "50": "balanced", "auto": "adaptive"}
    selected = mix.get(request.GET.get("mix", "auto"))
    if not selected:
        return JsonResponse({"error": "Invalid hybrid weights."}, status=400)
    modes = (*MODES[:2], selected)
    results = {}
    for mode in modes:
        rows, elapsed, ranking = run(query, mode)
        results[mode] = {"ids": [row.sku for row in rows], "ms": elapsed, "ranking": ranking}
    return JsonResponse(results)
