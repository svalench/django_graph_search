"""Model-free checks for the demo, ground truth, and all saved benchmark rows."""

import gzip
import json
from collections import Counter, defaultdict
from unittest.mock import patch

from django.conf import settings
from django.test import SimpleTestCase, TestCase

from .inventory import inventory, SIZE
from .management.commands.benchmark import score, summarize
from .models import Product, Department
from .queries import cases
from .search import django_search, MODES


class CatalogTests(SimpleTestCase):
    def test_inventory_and_relevance(self):
        rows = list(inventory())
        self.assertEqual(len(rows), 10000)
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
        expected = {"sku": 1, "name": 1, "attribute": 5, "intent": 200, "russian": 200}
        for group, _, labels in questions:
            self.assertEqual(len(labels), expected[group])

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

    def test_interface(self):
        self.assertContains(self.client.get("/"), "Vela Headphones Air Ivory")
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
        from unittest.mock import Mock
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
