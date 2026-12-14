"""The benchmark and the interactive store call exactly the same search functions."""

from time import perf_counter_ns

from django.db.models import Case, When, Value, IntegerField
from django_graph_search import search

from .models import Product

MODES = ("django", "semantic", "hybrid", "adaptive")
LIMIT = 10


def django_search(query):
    rows = Product.objects.all()
    for token in query.split():
        rows = rows.filter(search_text__icontains=token)
    priority = Case(
        When(sku__iexact=query, then=Value(0)),
        When(name__iexact=query, then=Value(1)),
        When(name__istartswith=query, then=Value(2)),
        default=Value(3),
        output_field=IntegerField(),
    )
    return list(rows.order_by(priority, "sku")[:LIMIT])


def ranked_search(query, mode):
    options = {"mode": mode}
    if mode == "balanced":
        options = {"mode": "hybrid", "semantic_weight": 0.5, "keyword_weight": 0.5}
    hits = search(query, models=["catalog.Product"], limit=LIMIT, **options)
    keys = [hit["pk"] for hit in hits]
    products = Product.objects.in_bulk(keys)
    routing = hits[0].get("ranking") if hits else None
    return [products[key] for key in keys], routing


def run(query, mode):
    started = perf_counter_ns()
    if mode == "django":
        rows, routing = django_search(query), None
    else:
        rows, routing = ranked_search(query, mode)
    elapsed = (perf_counter_ns() - started) / 1e6
    return rows, elapsed, routing
