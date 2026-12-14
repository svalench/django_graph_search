"""Build the isolated demo catalog and vector index."""

import hashlib
import itertools
import json
import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction, connection

from django_graph_search.graph_resolver import GraphResolver
from django_graph_search.indexer import get_indexer
from django_graph_search.settings import get_settings
from ...inventory import DEPARTMENTS, SIZE, inventory
from ...models import Product, Department, Tag


BATCH = 5000


@transaction.atomic
def populate():
    if Product.objects.exists() or Department.objects.exists() or Tag.objects.exists():
        raise CommandError(
            "Demo tables already populated. Use --index-only to rebuild the index."
        )
    departments = {name: Department.objects.create(name=name) for name in DEPARTMENTS}
    records = iter(inventory())
    tags = {}
    through = Product._meta.get_field("tags").remote_field.through
    cfg = get_settings().models[0]
    resolver = GraphResolver()
    while batch := list(itertools.islice(records, BATCH)):
        products, links = [], []
        for row in batch:
            feature = row.pop("feature")
            if feature not in tags:
                tags[feature] = Tag.objects.create(name=feature)
            row["department"] = departments[row["department"]]
            product = Product(**row)
            products.append(product)
            links.append((product, tags[feature]))
        Product.objects.bulk_create(products, batch_size=500)
        through.objects.bulk_create(
            [through(product_id=p.pk, tag_id=t.pk) for p, t in links], batch_size=500
        )
        rows = list(
            Product.objects.filter(pk__range=(products[0].pk, products[-1].pk))
            .select_related("department")
            .prefetch_related("tags")
        )
        for row in rows:
            row.search_text = resolver.build_searchable_text(row, cfg)
        Product.objects.bulk_update(rows, ["search_text"], batch_size=300)


class CachedEmbeddings:
    """Reuse identical document batches across the two stores, outside timed searches."""

    def __init__(self, backend, progress):
        self.backend = backend
        self.progress = progress
        self.total = 0

    def embed_batch(self, texts, *, is_query=False):
        import numpy as np

        key = json.dumps([settings.MODEL, settings.REVISION, texts]).encode()
        path = settings.DATA / (hashlib.sha256(key).hexdigest() + ".npy")
        if path.exists():
            vectors = np.load(path, allow_pickle=False)
            if vectors.shape != (len(texts), 384):
                raise CommandError(f"Unexpected vector shape in {path}")
        else:
            vectors = np.asarray(
                self.backend.embed_batch(texts, is_query=False), dtype="float32"
            )
            tmp = path.with_suffix(".tmp.npy")
            np.save(tmp, vectors, allow_pickle=False)
            tmp.replace(path)
        self.total += len(texts)
        self.progress(f"Document vectors ready: {self.total}/{SIZE}")
        return vectors.tolist()


class Command(BaseCommand):
    help = "Seed a new 100k store, or rebuild its dedicated index with --index-only."

    def add_arguments(self, parser):
        parser.add_argument("--index-only", action="store_true")
        parser.add_argument(
            "--cache-vectors",
            action="store_true",
            help="Reuse document embeddings across database builds.",
        )

    def handle(self, *args, **options):
        started = time.perf_counter()
        if not options["index_only"]:
            populate()
        if Product.objects.count() != SIZE:
            raise CommandError("Expected the complete demo catalog.")
        self.stdout.write(f"Catalog ready in {time.perf_counter() - started:.2f}s")
        started = time.perf_counter()
        indexer = get_indexer()
        if options["cache_vectors"]:
            indexer.embedding_backend = CachedEmbeddings(
                indexer.embedding_backend, self.stdout.write
            )
        indexer.vector_store.clear_collection()
        count = indexer.index_queryset(
            Product.objects.order_by("pk"), get_settings().models[0], batch_size=BATCH
        )
        if count != SIZE or indexer.vector_store.count_documents() != SIZE:
            raise CommandError("Index size mismatch.")
        self.stdout.write(f"{count} documents indexed in {time.perf_counter() - started:.2f}s")
        if settings.POSTGRES:
            with connection.cursor() as cursor:
                cursor.execute("ANALYZE catalog_product")
                cursor.execute("ANALYZE demo_vectors")
