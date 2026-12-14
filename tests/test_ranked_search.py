"""Public search, QuerySet, request context and weighted RRF regression tests."""
# pylint: disable=redefined-outer-name
from types import SimpleNamespace

import pytest
from django.test import RequestFactory

from django_graph_search import SemanticQuerySet, get_similar, search
from django_graph_search.backends.base import SearchResult
from django_graph_search.ranking import fuse
from django_graph_search.settings import clear_graph_search_caches
from django_graph_search.views import SearchAPIView, SimilarAPIView
from .dummy_vector_backend import DummyVectorBackend
from .test_app.models import Category, Product

pytestmark = pytest.mark.django_db


class Store(DummyVectorBackend):
    def iter_metadata(self):
        for doc in self._documents:
            yield doc.id, doc.metadata

    def search(self, query_vector, limit, filters=None):
        return [
            SearchResult(doc.id, 0.9 if i == 0 else 0.2, doc.metadata)
            for i, doc in enumerate(self._documents[:limit])
        ]


class Embeddings:
    def __init__(self, **kwargs):
        pass

    def embed(self, text, *, is_query=False):
        return [1.0, 0.0] if "pixel" in text.lower() else [0.0, 1.0]

    def embed_batch(self, texts, *, is_query=False):
        return [self.embed(text) for text in texts]


def allowed_products(rows, *, user, tenant):
    return rows.exclude(name="Hidden")


@pytest.fixture
def catalog(settings):
    settings.GRAPH_SEARCH = {
        "MODELS": [{
            "model": "test_app.Product",
            "fields": ["name", "description", "category__name"],
            "follow_relations": False,
        }],
        "VECTOR_STORE": {"BACKEND": f"{__name__}.Store"},
        "EMBEDDINGS": {"default": {"BACKEND": f"{__name__}.Embeddings", "MODEL_NAME": "test"}},
        "AUTO_INDEX": False,
    }
    clear_graph_search_caches()
    first = Category.objects.create(name="Phones")
    other = Category.objects.create(name="Other")
    a = Product.objects.create(name="Alpha", description="Original", category=first)
    b = Product.objects.create(name="Pixel", description="PX42", category=first)
    Product.objects.create(name="Hidden", description="PX42", category=first)
    Product.objects.create(name="OtherTenant", description="PX42", category=other)
    yield a, b, other
    clear_graph_search_caches()


@pytest.fixture
def protected(catalog, settings):
    settings.GRAPH_SEARCH["MODELS"][0].pop("follow_relations")
    settings.GRAPH_SEARCH["MODELS"][0].update(
        tenant_field="category_id", queryset_filter=f"{__name__}.allowed_products"
    )
    clear_graph_search_caches()
    build()
    return catalog


def build():
    from django_graph_search.indexer import get_indexer
    get_indexer().rebuild_all()


def test_rank_fusion_and_explanation(catalog):
    build()
    assert search("Pixel", limit=1)[0]["model"] == "test_app.Product"
    assert search("Pixel", limit=1)[0]["pk"] == catalog[0].pk
    hit = search("Pixel", mode="hybrid", limit=1, explain=True)[0]
    assert hit["pk"] == catalog[1].pk
    assert hit["explanation"]["ranks"] == {"semantic": 2, "keyword": 1}
    assert hit["explanation"]["field_cosine"] == {
        "name": 1.0, "description": 0.0, "category__name": 0.0,
    }
    assert hit["score"] == pytest.approx(0.7 * 61 / 62 + 0.3)
    assert search("PX42", mode="hybrid", semantic_weight=0)[0]["pk"] != catalog[0].pk
    assert search("Pixel", mode="hybrid", keyword_weight=0)[0]["pk"] == catalog[0].pk


def test_weights_and_unknown_mode(catalog):
    for weights in [(0, 0), (1, -1), (float("nan"), 0.1)]:
        with pytest.raises(ValueError):
            fuse([], [], *weights)
    with pytest.raises(ValueError):
        search("a", mode="invalid")


def test_queryset_filters_before_limit_and_preserves_order(catalog):
    build()
    rows = SemanticQuerySet(model=Product).filter(category=catalog[0].category)
    hits = rows.exclude(name="Alpha").semantic_search("Pixel", limit=1).select_related("category")
    assert list(hits[:1]) == [catalog[1]]
    assert list(rows.semantic_search("Pixel", mode="hybrid")[:2]) == [catalog[1], catalog[0]]
    assert not rows.none().semantic_search("X").exists()
    with pytest.raises(TypeError):
        rows[:1].semantic_search("X")


@pytest.mark.parametrize("mode", ["semantic", "hybrid"])
def test_acl_and_similar_sources(protected, mode):
    first, second, other = protected
    user = SimpleNamespace(is_authenticated=True, pk=7)
    assert not search("Pixel", tenant=first.category, mode=mode)
    assert not search("Pixel", user=user, mode=mode)
    params = {"user": user, "tenant": first.category}
    hits = search("Pixel", mode=mode, **params)
    assert {hit["pk"] for hit in hits} == {first.pk, second.pk}
    assert [r["pk"] for r in get_similar(first, **params)] == [second.pk]
    assert not get_similar(first, user=user, tenant=other)
    assert not get_similar(Product.objects.get(name="Hidden"), **params)
    assert list(SemanticQuerySet(model=Product).semantic_search("Pixel", **params)) == [
        first, second
    ]


def test_stale_snapshot_and_tenant_transfer(protected):
    first, _, other = protected
    user = SimpleNamespace(is_authenticated=True, pk=7)
    rows = SemanticQuerySet(model=Product).semantic_search("a", user=user, tenant=first.category)
    Product.objects.filter(pk=first.pk).update(category=other, description="Replaced")
    assert first not in rows
    hits = search("a", user=user, tenant=other)
    assert "Original" not in str(hits)
    assert "Replaced" in hits[0]["text"]


def test_rest_uses_trusted_context(protected):
    first, second, other = protected
    req = RequestFactory().get("/", {
        "q": "Pixel", "mode": "hybrid", "explain": "1", "tenant": other.pk, "user": 7,
    })
    req.user = SimpleNamespace(is_authenticated=True, pk=7)
    req.tenant = first.category
    response = SearchAPIView.as_view()(req)
    assert response.status_code == 200
    import json
    hits = json.loads(response.content)["results"]
    assert [r["pk"] for r in hits] == [second.pk, first.pk]
    assert "explanation" in hits[0]
    req.tenant = other
    denied = SimilarAPIView.as_view()(req, model="test_app.Product", pk=str(first.pk))
    assert denied.status_code == 404


@pytest.mark.parametrize("params", [
    {"explain": "bad"}, {"mode": "oops"}, {"keyword_weight": "NaN"},
    {"mode": "hybrid", "keyword_weight": "0", "semantic_weight": "0"},
])
def test_bad_rest_options(params):
    req = RequestFactory().get("/", {"q": "Pixel", **params})
    assert SearchAPIView.as_view()(req).status_code == 400


def test_restricted_search_expands_window_and_checks_live_policy(catalog, settings):
    from django_graph_search.settings import get_settings
    first, _, other = catalog
    settings.GRAPH_SEARCH["MODELS"][0].update(tenant_field="category_id")
    Product.objects.filter(category=other).delete()
    Product.objects.bulk_create([
        Product(name=f"Phone {i}", category=first.category) for i in range(35)
    ])
    tail = Product.objects.create(name="Last", category=other)
    clear_graph_search_caches()
    build()
    assert get_settings().models[0].tenant_field == "category_id"
    assert search("a", tenant=other, limit=1)[0]["pk"] == tail.pk


def test_restricted_models_default_to_explicit_paths(protected):
    from django_graph_search.settings import get_settings
    assert not get_settings().models[0].follow_relations


def test_restricted_search_never_exposes_unfiltered_candidates_to_graph(
    protected, settings, monkeypatch
):
    from django_graph_search.searcher import Searcher
    settings.GRAPH_SEARCH["LANGGRAPH"] = {"ENABLED": True, "FALLBACK_ON_ERROR": False}
    clear_graph_search_caches()
    build()
    monkeypatch.setattr(Searcher, "_search_via_graph", lambda *a, **k: pytest.fail("raw hits"))
    assert not search("Pixel", tenant=protected[0].category)


@pytest.mark.parametrize("query,expected", [
    ("sku: ab-123_C.4/2", "ab-123_C.4/2"), (" #007001 ", "007001"),
    ("Артикул № Я-45", "Я-45"), ("арт. PX42", "PX42"), ("SKU9", "SKU9"),
    ("case for PX42", None), ("PX42 or PX43", None), ("cable", None),
    ("", None), ("---1", None), ("12/../34", None), ("A" * 64 + "1", None),
])
def test_sku_candidate(query, expected):
    from django_graph_search.adaptive import sku_candidate
    assert sku_candidate(query) == expected


@pytest.fixture
def codes(catalog, settings):
    settings.GRAPH_SEARCH["MODELS"][0]["sku_field"] = "description"
    clear_graph_search_caches()
    build()
    return catalog


def test_exact_sku_shortcut(codes, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("A known SKU needs neither vector nor keyword retrieval.")

    monkeypatch.setattr(Embeddings, "embed", unexpected)
    monkeypatch.setattr(Store, "search", unexpected)
    monkeypatch.setattr(Store, "iter_metadata", unexpected)
    hits = search("  SKU: px42 ", mode="adaptive", limit=1)
    assert len(hits) == 1
    assert hits[0]["pk"] == codes[1].pk
    assert hits[0]["score"] == 1.0
    assert hits[0]["ranking"] == {
        "reason": "exact_sku", "semantic_weight": 0.0, "keyword_weight": 1.0,
    }
    assert not search("PX42", mode="adaptive", models=["test_app.Category"])


def test_live_sku_and_index_membership(codes):
    first, second, _ = codes
    Product.objects.filter(description="PX42").update(description="AB-007")
    assert search("PX42", mode="adaptive")[0]["ranking"]["reason"] != "exact_sku"
    hits = search("ab-007", mode="adaptive", explain=True)
    assert hits[0]["pk"] == second.pk
    assert "AB-007" in hits[0]["text"]
    assert hits[0]["explanation"]["ranks"] == {"sku": 1}
    assert "description" in hits[0]["explanation"]["field_cosine"]
    Product.objects.create(name="New", description="123456", category=first.category)
    result = search("123456", mode="adaptive")[0]
    assert result["ranking"]["reason"] == "no_keyword_hits"
    assert result["data"]["name"] != "New"


def test_exact_sku_visibility(codes, settings):
    first, second, other = codes
    settings.GRAPH_SEARCH["MODELS"][0].update(
        tenant_field="category_id", queryset_filter=f"{__name__}.allowed_products"
    )
    clear_graph_search_caches()
    build()
    user = SimpleNamespace(is_authenticated=True, pk=7)
    params = {"user": user, "tenant": first.category, "mode": "adaptive"}
    assert not search("PX42", mode="adaptive", user=user)
    assert not search("PX42", mode="adaptive", tenant=first.category)
    assert [h["pk"] for h in search("PX42", **params)] == [second.pk]
    rows = SemanticQuerySet(model=Product).exclude(pk=second.pk)
    assert list(rows.semantic_search("PX42", **params)) == [first]
    Product.objects.filter(pk=second.pk).update(category=other)
    hits = search("PX42", **params)
    assert [hit["pk"] for hit in hits] == [first.pk]
    assert hits[0]["ranking"]["reason"] == "no_keyword_hits"


@pytest.mark.parametrize("query,reason,weights", [
    ("Pixel", "all_terms", (0.4, 0.6)),
    ("case for PX42", "partial_terms", (0.8, 0.2)),
    ("not-in-index", "no_keyword_hits", (1.0, 0.0)),
])
def test_adaptive_fusion(codes, query, reason, weights):
    adaptive = search(query, mode="adaptive", explain=True)
    manual = search(query, mode="hybrid", semantic_weight=weights[0],
                    keyword_weight=weights[1], explain=True)
    for result in adaptive:
        assert result.pop("ranking") == {
            "reason": reason, "semantic_weight": weights[0], "keyword_weight": weights[1]
        }
    assert adaptive == manual


def test_adaptive_without_vectors(codes, monkeypatch):
    monkeypatch.setattr(Store, "search", lambda *args, **kwargs: [])
    hit = search("Pixel", mode="adaptive")[0]
    assert hit["pk"] == codes[1].pk
    assert hit["ranking"]["reason"] == "no_semantic_hits"
    assert hit["score"] == 1.0


def test_adaptive_rest_and_manual_override(codes):
    import json
    params = {"q": "PX42", "mode": "adaptive", "explain": "1"}
    response = SearchAPIView.as_view()(RequestFactory().get("/", params))
    assert json.loads(response.content)["results"][0]["ranking"]["reason"] == "exact_sku"
    for option in ("semantic_weight", "keyword_weight"):
        with pytest.raises(ValueError, match="manual weights"):
            search("PX42", mode="adaptive", **{option: 0.5})
        req = RequestFactory().get("/", {**params, option: "0.5"})
        assert SearchAPIView.as_view()(req).status_code == 400
    assert "ranking" not in search("PX42", mode="hybrid")[0]


@pytest.mark.parametrize("field", ["category__name", "password", "missing", "", 12])
def test_invalid_sku_field(catalog, settings, field):
    from django_graph_search.exceptions import ConfigurationError
    from django_graph_search.settings import get_settings
    settings.GRAPH_SEARCH["MODELS"][0]["sku_field"] = field
    clear_graph_search_caches()
    with pytest.raises(ConfigurationError, match="sku_field"):
        get_settings()


def test_zero_weight_field_is_not_a_sku(catalog, settings):
    settings.GRAPH_SEARCH["MODELS"][0].update(
        sku_field="description", weight_fields={"description": 0}
    )
    clear_graph_search_caches()
    build()
    assert search("PX42", mode="adaptive")[0]["ranking"]["reason"] == "no_keyword_hits"
