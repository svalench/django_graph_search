"""Build the isolated demo catalog and vector index."""

import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction, connection

from django_graph_search.graph_resolver import GraphResolver
from django_graph_search.indexer import get_indexer
from django_graph_search.settings import get_settings
from ...inventory import DEPARTMENTS, SIZE, inventory
from ...models import Product, Department, Tag


@transaction.atomic
def populate():
    if Product.objects.exists() or Department.objects.exists() or Tag.objects.exists():
        raise CommandError(
            "Demo tables already populated. Use --index-only to rebuild the index."
        )
    departments = {name: Department.objects.create(name=name) for name in DEPARTMENTS}
    records = list(inventory())
    tags = {
        name: Tag.objects.create(name=name) for name in sorted({r["feature"] for r in records})
    }
    products, links = [], []
    for row in records:
        tag = tags[row.pop("feature")]
        row["department"] = departments[row["department"]]
        product = Product(**row)
        products.append(product)
        links.append((product, tag))
    Product.objects.bulk_create(products, batch_size=500)
    through = Product._meta.get_field("tags").remote_field.through
    through.objects.bulk_create(
        [through(product_id=p.pk, tag_id=t.pk) for p, t in links], batch_size=500
    )
    cfg = get_settings().models[0]
    resolver = GraphResolver()
    rows = list(Product.objects.select_related("department").prefetch_related("tags"))
    for row in rows:
        row.search_text = resolver.build_searchable_text(row, cfg)
    Product.objects.bulk_update(rows, ["search_text"], batch_size=300)


class Command(BaseCommand):
    help = "Seed a new 10k store, or rebuild its dedicated index with --index-only."

    def add_arguments(self, parser):
        parser.add_argument("--index-only", action="store_true")

    def handle(self, *args, **options):
        started = time.perf_counter()
        if not options["index_only"]:
            populate()
        if Product.objects.count() != SIZE:
            raise CommandError("Expected the complete demo catalog.")
        self.stdout.write(f"Catalog ready in {time.perf_counter() - started:.2f}s")
        started = time.perf_counter()
        indexer = get_indexer()
        indexer.vector_store.clear_collection()
        count = indexer.index_queryset(
            Product.objects.order_by("pk"), get_settings().models[0], batch_size=SIZE
        )
        if count != SIZE or indexer.vector_store.count_documents() != SIZE:
            raise CommandError("Index size mismatch.")
        self.stdout.write(f"{count} documents indexed in {time.perf_counter() - started:.2f}s")
        if settings.POSTGRES:
            with connection.cursor() as cursor:
                cursor.execute("ANALYZE catalog_product")
                cursor.execute("ANALYZE demo_vectors")
