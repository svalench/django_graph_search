# django-graph-search 0.3.9

## Adaptive hybrid search

Use `mode="adaptive"` with the Python API, a filtered QuerySet or the search
endpoint. Semantic search remains the default. Use `mode="hybrid"` for manual
weights.

```python
from django_graph_search import search

hits = search("SKU: px-42", models=["shop.Product"], mode="adaptive")
if hits:
    print(hits[0]["ranking"])
```

- A standalone product code is checked against the live queryset, tenant,
  access policy and search index. A verified match skips embedding and rank
  fusion unless field explanations require embedding.
- For other queries, visible keyword matches determine how much weight to
  give semantic and keyword ranks. Each adaptive result reports the weights
  and decision in `ranking`.
- ChromaDB document counts now combine multiple metadata filters correctly.

## Upgrade from 0.3.8

Keep your existing extras. For example, with local embeddings and Qdrant run

```bash
python -m pip install --upgrade "django-graph-search[local,qdrant]==0.3.9"
```

No migration or index rebuild is needed for an unchanged configuration.
Explicitly list `sku` in the model's indexed fields or set `sku_field` to
another listed text field. Rebuild if you add a field to the index.
See the [configuration guide](https://github.com/svalench/django_graph_search/blob/v0.3.9/README.md#adaptive-hybrid-search)
and [dependency advisories](https://github.com/svalench/django_graph_search/blob/v0.3.9/SECURITY.md).

## Demo store

In the 10,000-product synthetic benchmark, adaptive ranking returned the
correct SKU first for all 20 code queries on both databases. Across 100 queries,
Hit@1 improved from 76% with equal weights to 89% on PostgreSQL and 91% on
SQLite. Hit@10 stayed at 91% and 93%, respectively. Validate the rules on
your own traffic.

[Try the store](https://svalench.github.io/django_graph_search/store.html) ·
[Reproduce the benchmark](https://github.com/svalench/django_graph_search/tree/v0.3.9/examples/store)
