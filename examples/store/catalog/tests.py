"""Model-free checks for the demo, ground truth, and all saved benchmark rows."""

import gzip
import itertools
import json
from collections import Counter, defaultdict
from importlib.util import find_spec
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest import skipUnless
from unittest.mock import Mock, patch

from django.conf import settings
from django.test import SimpleTestCase, TestCase
from django.core.management.base import CommandError

from .inventory import BASE_SIZE, inventory, SIZE
from .management.commands.benchmark import score, summarize
from .management.commands import seed_store
from .models import Product, Department
from .queries import cases
from .search import django_search, MODES
from .views import page_data


class CatalogTests(SimpleTestCase):
    def test_inventory_and_relevance(self):
        rows = list(inventory())
        self.assertEqual(len(rows), 100_000)
        self.assertEqual(len({p["sku"] for p in rows}), SIZE)
        self.assertEqual(len({p["name"] for p in rows}), SIZE)
        questions = list(cases())
        self.assertEqual(len({q for _, q, _ in questions}), 100)
        self.assertEqual(
            Counter(g for g, _, _ in questions),
            {
                "sku": 20,
                "name": 20,
                "attribute": 20,
                "intent": 20,
                "russian": 20,
            },
        )
        expected = {"sku": 1, "name": 1, "attribute": 50, "intent": 2000, "russian": 2000}
        baseline = {p["sku"] for p in rows[:BASE_SIZE]}
        for group, _, labels in questions:
            self.assertEqual(len(labels), expected[group])
            if group in {"sku", "name"}:
                self.assertTrue(labels.issubset(baseline))
            else:
                self.assertEqual(len(labels & baseline), expected[group] // 10)

    @skipUnless(find_spec("numpy"), "Vector caching uses the local embedding extra.")
    def test_vector_cache_keys_include_order_and_model_revision(self):
        backend = Mock()
        backend.embed_batch.return_value = [[0.5] * 384, [0.25] * 384]
        with TemporaryDirectory() as directory, self.settings(DATA=Path(directory)):
            encoder = seed_store.CachedEmbeddings(backend, Mock())
            expected = encoder.embed_batch(["first", "second"])
            self.assertEqual(encoder.embed_batch(["first", "second"]), expected)
            backend.embed_batch.assert_called_once()
            encoder.embed_batch(["second", "first"])
            with self.settings(REVISION="changed"):
                encoder.embed_batch(["first", "second"])
            self.assertEqual(backend.embed_batch.call_count, 3)

    def test_scoring(self):
        self.assertEqual(score([], {"a"})["hit10"], 0)
        self.assertEqual(score(["x", "a"], {"a"})["mrr10"], 0.5)
        self.assertEqual(score(["a", "b"], {"a", "b"})["ndcg10"], 1.0)

    def test_saved_reports(self):
        labels = {q: (group, relevant) for group, q, relevant in cases()}
        keys = {p["sku"] for p in inventory()}
        fingerprints = set()
        for backend in ("postgres", "sqlite"):
            for variant in ("default", "balanced"):
                path = settings.BASE_DIR / "reports" / f"{backend}-{variant}.json.gz"
                with gzip.open(path, "rt", encoding="utf-8") as handle:
                    report = json.load(handle)
                fingerprints.add(report["catalog_sha256"])
                self.assertEqual(report["catalog_size"], SIZE)
                modes = MODES if variant == "default" else ("balanced",)
                self.assertEqual(report["rounds"], 5)
                self.assertEqual(len(report["trials"]), 500 * len(modes))
                grouped = defaultdict(list)
                seen = set()
                for trial in report["trials"]:
                    group, relevant = labels[trial["query"]]
                    self.assertEqual(trial["group"], group)
                    mode = trial["mode"]
                    self.assertIn(mode, modes)
                    self.assertIn(trial["round"], range(1, 6))
                    seen.add((trial["round"], trial["query"], mode))
                    hits = trial["top10"]
                    if mode == "adaptive":
                        route = trial["ranking"]
                        self.assertEqual(route["semantic_weight"] + route["keyword_weight"], 1)
                        if group == "sku":
                            self.assertEqual(route["reason"], "exact_sku")
                            self.assertEqual(hits, [trial["query"]])
                        else:
                            self.assertNotEqual(route["reason"], "exact_sku")
                    else:
                        self.assertNotIn("ranking", trial)
                    self.assertLessEqual(len(hits), 10)
                    self.assertEqual(len(hits), len(set(hits)))
                    self.assertTrue(keys.issuperset(hits))
                    for metric, value in score(hits, relevant).items():
                        self.assertEqual(trial[metric], value)
                    for suffix in ("all", group):
                        grouped[f"{mode}.{suffix}"].append(trial)
                self.assertEqual(len(seen), len(report["trials"]))
                self.assertEqual(
                    {k: summarize(v) for k, v in grouped.items()}, report["summary"]
                )
        self.assertEqual(len(fingerprints), 1)


class SeedTests(TestCase):
    def test_seed_batches_preserve_relations_and_resolved_text(self):
        records = list(itertools.islice(inventory(), 5))
        with (
            patch.object(seed_store, "BATCH", 2),
            patch.object(seed_store, "inventory", return_value=[row.copy() for row in records]),
        ):
            seed_store.populate()
        rows = list(Product.objects.order_by("pk"))
        self.assertEqual(len(rows), len(records))
        for obj, record in zip(rows, records):
            self.assertEqual(obj.sku, record["sku"])
            self.assertEqual(obj.tags.get().name, record["feature"])
            self.assertIn(record["department"], obj.search_text)
            self.assertIn(record["feature"], obj.search_text)
        with self.assertRaises(CommandError):
            seed_store.populate()


class StoreTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        dept = Department.objects.create(name="Audio")
        cls.item = Product.objects.create(
            name="Vela Headphones Air Ivory",
            sku="VX12345",
            kind="Headphones",
            color="Ivory",
            description="Over ear",
            department=dept,
            price=95,
            search_text="Vela Headphones Air Ivory VX12345 Over ear Audio wireless",
        )

    def test_token_search(self):
        self.assertEqual(django_search("WIRELESS ivory"), [self.item])
        self.assertEqual(django_search("VX12345"), [self.item])
        self.assertEqual(django_search("Ivory toaster"), [])

    def test_compact_catalog(self):
        Product.objects.create(
            name="Dune Headphones Air Ivory",
            sku="VX99999",
            kind=self.item.kind,
            color=self.item.color,
            description=self.item.description,
            department=self.item.department,
            price=102,
        )
        data = page_data(replay=True)
        self.assertEqual(len(data["variants"]), 1)
        for obj in Product.objects.all():
            brand, variant, price = data["products"][obj.sku]
            suffix, kind, color, dept, _ = data["variants"][variant]
            self.assertEqual(f"{brand} {suffix}", obj.name)
            self.assertEqual(
                (kind, color, dept, price), ("Headphones", "Ivory", "Audio", obj.price)
            )

    def test_interface(self):
        page = self.client.get("/")
        self.assertContains(page, "100,000 products")
        self.assertContains(page, "Headphones Air Ivory")
        with patch("catalog.search.search", return_value=[{"pk": self.item.pk}]) as retrieve:
            data = self.client.get("/search/", {"q": "wireless", "mix": "50"}).json()
            self.assertEqual(list(data), ["django", "semantic", "balanced"])
            self.assertEqual(data["balanced"]["ids"], ["VX12345"])
            self.assertEqual(retrieve.call_args.kwargs["semantic_weight"], 0.5)
            data = self.client.get("/search/", {"q": "wireless", "mix": "70"}).json()
            self.assertEqual(list(data), ["django", "semantic", "hybrid"])
            self.assertEqual(retrieve.call_args.kwargs["mode"], "hybrid")
            retrieve.return_value = [{"pk": self.item.pk, "ranking": {"reason": "exact_sku"}}]
            data = self.client.get("/search/", {"q": self.item.sku}).json()
            self.assertEqual(list(data), ["django", "semantic", "adaptive"])
            self.assertEqual(retrieve.call_args.kwargs["mode"], "adaptive")
            self.assertEqual(data["adaptive"]["ranking"]["reason"], "exact_sku")
        for query in ("", "word " * 21, "a" * 161):
            self.assertEqual(self.client.get("/search/", {"q": query}).status_code, 400)

    def test_auto_detects_explicit_sku_field(self):
        from django_graph_search.searcher import Searcher

        store, embeddings = Mock(), Mock()
        store.count_documents.return_value = 1
        searcher = Searcher(vector_store=store, embedding_backend=embeddings)
        result = searcher.search("артикул: vx12345", mode="adaptive")
        self.assertEqual([hit["pk"] for hit in result], [self.item.pk])
        self.assertEqual(result[0]["ranking"]["reason"], "exact_sku")
        store.count_documents.assert_called_once()
        embeddings.embed.assert_not_called()
        store.search.assert_not_called()
