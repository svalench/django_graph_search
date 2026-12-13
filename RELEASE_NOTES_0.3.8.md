# django-graph-search 0.3.8

## Upgrade

**Local embeddings now require the `local` extra on fresh installs.** Select the
same vector store as before. For example, with Qdrant run

```bash
python -m pip install -U "django-graph-search[local,qdrant]==0.3.8"
python manage.py build_search_index
```

Rebuild after upgrading to pick up deduplicated text. Delta cache keys have
changed, so plan for a full embedding pass. Rebuilding with a hosted embedding
provider may incur charges. The pgvector backend creates a GIN index on stored
text on first table initialization. Allow index creation time on large tables.

**Optional dependencies.** The base runtime audit passed. Avoid the optional
`chromadb` and `all` extras pending upstream fixes for ChromaDB and orjson.
See the [dependency review](https://github.com/svalench/django_graph_search/blob/v0.3.8/SECURITY.md).

## Search

- Combine semantic and keyword ranks with weighted reciprocal rank fusion.
  PostgreSQL uses full-text search. ChromaDB, Qdrant and FAISS use a metadata
  scan intended for smaller collections.
- Chain `SemanticQuerySet.semantic_search()` with Django filters and ordering.
- Configure `tenant_field` and an authenticated `queryset_filter` for row access.
  Models without these options keep their existing visibility.
- Request `explain=True` to see component ranks and cosine similarity for each
  configured field. This adds an embedding batch for the returned records.
- The base package depends on Django only. Use `[local]` for Sentence Transformers
  or choose a cloud provider extra and configure it separately.

## Index reliability

- Refresh directly dependent documents after related saves and M2M changes,
  including reverse add, remove and clear. Rollbacks discard pending updates.
- Rotate only the affected store's delta namespace on `clear_search_index` so
  an immediate build restores unchanged documents.
- Avoid counting explicitly weighted paths again during automatic traversal.
- Prefetch explicit direct relations and skip traversal beyond the depth limit.

See the [usage and migration guide](https://github.com/svalench/django_graph_search/blob/v0.3.8/README.md#hybrid-search-and-explanations).
