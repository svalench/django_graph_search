"""Regression cases for automatic indexing, traversal and delta cache generation."""
# pylint: disable=redefined-outer-name
import pytest
from django.core.management import call_command
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext

from django_graph_search.component_registry import get_shared_components
from django_graph_search.indexer import get_indexer
from django_graph_search.settings import clear_graph_search_caches, get_settings
from .test_app.models import Category, Product, Tag

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(params=["dummy", pytest.param("qdrant", marks=pytest.mark.integration)])
def catalog(settings, tmp_path, request):
    store_config = {"BACKEND": "tests.dummy_vector_backend.DummyVectorBackend"}
    if request.param == "qdrant":
        pytest.importorskip("qdrant_client")
        store_config = {
            "BACKEND": "django_graph_search.backends.QdrantBackend",
            "OPTIONS": {"location": ":memory:"},
        }
    settings.GRAPH_SEARCH = {
        "MODELS": [{
            "model": "test_app.Product",
            "fields": ["name", "description", "category__name", "tags__name"],
            "follow_relations": True,
            "relation_depth": 2,
        }],
        "VECTOR_STORE": store_config,
        "EMBEDDINGS": {"default": {
            "BACKEND": "tests.dummy_embedding_backend.DummyEmbeddingBackend",
            "MODEL_NAME": "dummy",
        }},
        "AUTO_INDEX": True,
        "AUTO_INDEX_NON_BLOCKING": False,
        "DELTA_INDEXING": True,
        "CACHE": {"BACKEND": "file", "OPTIONS": {"path": str(tmp_path)}, "TTL": 86400},
    }
    clear_graph_search_caches()
    cfg = get_settings()
    _, store, _, _ = get_shared_components(cfg)
    try:
        category = Category.objects.create(name="Phones")
        product = Product.objects.create(name="Pixel", category=category)
        assert store.count_documents() == 1
        yield product, store
    finally:
        if request.param == "qdrant":
            store.client.close()
        clear_graph_search_caches()


def indexed_text(store):
    if hasattr(store, "_documents"):
        return store._documents[-1].text
    return store.search([1.0], limit=1)[0].metadata["text"]


def test_tag_add_refreshes_product(catalog):
    product, store = catalog
    product.tags.add(Tag.objects.create(name="Android"))
    assert "Android" in indexed_text(store).split()


def test_category_save_refreshes_product(catalog):
    product, store = catalog
    product.category.name = "Smartphones"
    product.category.save()
    words = indexed_text(store).split()
    assert "Smartphones" in words and "Phones" not in words


def test_clear_then_build_restores_documents_with_delta_cache(catalog):
    _, store = catalog
    call_command("clear_search_index")
    assert store.count_documents() == 0
    call_command("build_search_index")
    assert store.count_documents() == 1


def test_explicit_category_not_repeated_by_automatic_traversal(catalog):
    _, store = catalog
    assert indexed_text(store).split().count("Phones") == 1


def test_sql_count_stays_flat_within_one_batch(catalog):
    product, _ = catalog
    product.tags.add(Tag.objects.create(name="Android"))
    indexer = get_indexer()
    model_cfg = get_settings().models[0]

    def count_queries():
        with CaptureQueriesContext(connection) as captured:
            indexer.index_queryset(Product.objects.all(), model_cfg, batch_size=100)
        return len(captured)

    small = count_queries()
    Product.objects.bulk_create([
        Product(name=f"Phone {i}", category=product.category) for i in range(49)
    ])
    large = count_queries()
    assert large <= small + 1, f"1 product: {small} queries, 50 products: {large}"


def test_reverse_add_remove_clear_and_rename(catalog):
    product, store = catalog
    tag = Tag.objects.create(name="Android")
    tag.product_set.add(product)
    assert "Android" in indexed_text(store)
    tag.name = "Budget"
    tag.save(update_fields=["name"])
    assert "Budget" in indexed_text(store)
    product.tags.remove(tag)
    assert "Budget" not in indexed_text(store)
    product.tags.add(tag)
    tag.product_set.clear()
    assert "Budget" not in indexed_text(store)
    tag.product_set.add(product)
    tag.product_set.remove(product)
    assert "Budget" not in indexed_text(store)
    product.tags.add(tag)
    product.tags.clear()
    assert "Budget" not in indexed_text(store)


def test_relation_updates_wait_for_commit_and_respect_rollback(catalog):
    product, store = catalog
    before = indexed_text(store)
    with transaction.atomic():
        product.tags.add(Tag.objects.create(name="Android"))
        product.category.name = "New"
        product.category.save()
        assert indexed_text(store) == before
        transaction.set_rollback(True)
    assert indexed_text(store) == before


def test_explicit_weights_override_automatic_traversal(catalog):
    product, _ = catalog
    product.tags.add(Tag.objects.create(name="Budget"))
    cfg = get_settings().models[0]
    cfg.weight_fields.update({"category__name": 0.0, "tags__name": 2.0})
    text = get_indexer().resolver.build_searchable_text(product, cfg)
    assert "Phones" not in text
    assert text.split().count("Budget") == 2


def test_disabled_auto_index_and_explicit_paths(catalog, settings):
    product, _ = catalog
    settings.GRAPH_SEARCH["MODELS"][0]["follow_relations"] = False
    settings.GRAPH_SEARCH["AUTO_INDEX"] = False
    clear_graph_search_caches()
    product.category.name = "Revised"
    product.category.save()
    product.tags.add(Tag.objects.create(name="Budget"))
    _, store, _, _ = get_shared_components(get_settings())
    try:
        assert store.count_documents() == 0
        call_command("build_search_index")
        text = indexed_text(store)
        assert "Revised" in text and "Budget" in text
    finally:
        if hasattr(store, "client"):
            store.client.close()
