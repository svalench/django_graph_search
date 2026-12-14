# Django Graph Search

[![PyPI version](https://badge.fury.io/py/django-graph-search.svg)](https://badge.fury.io/py/django-graph-search)
[![Python Version](https://img.shields.io/pypi/pyversions/django-graph-search.svg)](https://pypi.org/project/django-graph-search/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](https://github.com/svalench/django_graph_search/blob/main/LICENSE)
[![Django](https://img.shields.io/badge/Django-4.2%2B-092E20?logo=django)](https://djangoproject.com)
[![Vector Search](https://img.shields.io/badge/Vector%20Search-ChromaDB%20%7C%20FAISS%20%7C%20Qdrant-blueviolet)](#supported-backends)
[![Docs](https://img.shields.io/badge/site-svalench.github.io%2Fdjango__graph__search-blue)](https://svalench.github.io/django_graph_search/)

> **Semantic and hybrid search for Django** — searches across FK, M2M, and reverse relations by traversing your model graph. Pluggable backends: ChromaDB, FAISS, Qdrant, pgvector.

```bash
python -m pip install "django-graph-search[local,qdrant]"
```

## 100,000-product search benchmark

[Try the interactive store](https://svalench.github.io/django_graph_search/store.html) · [Run live Django search](https://github.com/svalench/django_graph_search/blob/main/examples/store/README.md) · [Raw rankings and timings](https://github.com/svalench/django_graph_search/tree/main/examples/store/reports/)

**Adaptive hybrid ranked a relevant product first for 88 of 100 queries on
PostgreSQL and 90 on SQLite.** It put all 20 exact SKUs first on both
backends. The median adaptive search took **24 ms** with pgvector and
**552 ms** with FAISS. Semantic search had the lowest median latency in
both configurations.

| Storage | Search | Hit@1 ↑ | Hit@10 ↑ | MRR@10 ↑ | nDCG@10 ↑ | p50 ms ↓ | p95 ms ↓ |
|---|---|---:|---:|---:|---:|---:|---:|
| PostgreSQL + pgvector | Django `icontains` | 60% | 60% | 0.600 | 0.600 | 22.427 | 46.900 |
|  | Semantic | 52% | 55% | 0.529 | 0.514 | 15.595 | 21.128 |
|  | Hybrid 70/30 | 55% | 55% | 0.550 | 0.542 | 22.596 | 29.673 |
|  | Hybrid 50/50 | 74% | 88% | 0.810 | 0.798 | 23.302 | 40.666 |
|  | Adaptive hybrid | 88% | 88% | 0.880 | 0.872 | 24.251 | 88.711 |
| SQLite + FAISS | Django `icontains` | 60% | 60% | 0.600 | 0.600 | 33.503 | 83.927 |
|  | Semantic | 60% | 68% | 0.630 | 0.622 | 19.732 | 65.312 |
|  | Hybrid 70/30 | 67% | 70% | 0.681 | 0.684 | 563.956 | 1253.839 |
|  | Hybrid 50/50 | 76% | 92% | 0.838 | 0.812 | 534.110 | 600.739 |
|  | Adaptive hybrid | 90% | 92% | 0.908 | 0.911 | 551.890 | 1152.367 |

Hit@1 and Hit@10 measure whether a relevant product appears first or in the
top ten. MRR rewards an earlier first match and nDCG rewards more relevant
products near the top. Each row summarizes 500 warm searches.

### What changed from 10,000 to 100,000 products?

We kept the [original 10,000 products and 100 query strings](https://github.com/svalench/django_graph_search/tree/v0.3.9/examples/store/reports)
and added 45 brands. A name or SKU still has one correct result. An attribute
query now has 50 relevant products and a product type has 2,000. The comparison
measures competition from similar variants. Timings come from separate runs
on the same machine and can vary with load.

| Storage | Search | Hit@1 · 10k → 100k | Hit@10 · 10k → 100k | Median ms · 10k → 100k |
|---|---|---:|---:|---:|
| PostgreSQL + pgvector | Django `icontains` | 60% → 60% | 60% → 60% | 6.09 → 22.43 |
|  | Semantic | 60% → 52% | 65% → 55% | 16.54 → 15.60 |
|  | Hybrid 70/30 | 64% → 55% | 66% → 55% | 17.52 → 22.60 |
|  | Hybrid 50/50 | 76% → 74% | 91% → 88% | 14.76 → 23.30 |
|  | Adaptive hybrid | 89% → 88% | 91% → 88% | 17.04 → 24.25 |
| SQLite + FAISS | Django `icontains` | 60% → 60% | 60% → 60% | 4.10 → 33.50 |
|  | Semantic | 63% → 60% | 73% → 68% | 14.23 → 19.73 |
|  | Hybrid 70/30 | 70% → 67% | 73% → 70% | 73.98 → 563.96 |
|  | Hybrid 50/50 | 76% → 76% | 93% → 92% | 69.44 → 534.11 |
|  | Adaptive hybrid | 91% → 90% | 93% → 92% | 72.63 → 551.89 |

### Where did adaptive search succeed?

Each column counts queries with a relevant product at the indicated cutoff.

| Query group (20 each) | PostgreSQL Hit@1 | PostgreSQL Hit@10 | SQLite Hit@1 | SQLite Hit@10 |
|---|---:|---:|---:|---:|
| Exact SKU | 20 | 20 | 20 | 20 |
| Full product name | 20 | 20 | 19 | 20 |
| Attributes | 20 | 20 | 20 | 20 |
| English use case | 15 | 15 | 15 | 16 |
| Russian query | 13 | 13 | 16 | 16 |

**Exact codes.** PostgreSQL's median adaptive SKU latency rose from 8.6 to
85.1 ms. For `VX45925`, `EXPLAIN ANALYZE` showed sequential scans for
both the case-insensitive SKU lookup and the JSONB index-membership check.
On SQLite the median rose from 5.2 to 39.1 ms. Exact matches skip query
embedding, but still check visibility and index membership.

**Other queries.** FAISS uses a Python keyword scan over the entire catalog
for hybrid searches. PostgreSQL uses a GIN full-text index. The vector
searches also differ, with exact L2 on FAISS and approximate cosine on
pgvector. These numbers compare the complete configurations.

**Method.** django-graph-search 0.3.9, the same multilingual MiniLM model
and document vectors for both stores, five shuffled rounds, one client
and one PyTorch thread. Timings include query embedding when used and
retrieving product objects. Model loading, indexing, HTTP and rendering
are excluded. The Django baseline applies `icontains` to every query token
on the same materialized text and prioritizes exact SKU and name matches.
The 50/50 check ran separately. The workload informed the adaptive rules.
Validate them on independent traffic before deployment.
[Reproduction guide and labels](https://github.com/svalench/django_graph_search/blob/main/examples/store/README.md#benchmark-method).

## Why Django Graph Search?

**Django Graph Search** builds search documents from related Django models and refreshes them when direct relations change.

- A `Product` becomes searchable by its `category__name`, `tags__name`, `brand__description`, etc. — automatically
- Uses **sentence-transformers embeddings** for multilingual semantic similarity
- **Delta indexing** — only re-index what changed
- **Admin UI** — semantic search inside `/admin/` out of the box
- **REST API** — ready-to-use search endpoint

Want to check relation traversal without downloading an embedding model? The
[lightweight contributor test setup](#contributing) includes a test that creates
a product with a category and tags, then verifies that their text is included in
the document to be indexed.

**New in [0.3.9](https://github.com/svalench/django_graph_search/blob/main/RELEASE_NOTES_0.3.9.md)**
— [adaptive hybrid search](#adaptive-hybrid-search) with exact SKU lookup and
automatic weights. Existing 0.3.8 indexes work unchanged. Rebuild if you add
new indexed fields. For upgrades from earlier versions, follow the
[0.3.8 migration guide](https://github.com/svalench/django_graph_search/blob/main/RELEASE_NOTES_0.3.8.md).

## Installation

Requires **Python 3.10+** and **Django 4.2+**. Use a virtual environment:

```bash
python -m venv .venv
source .venv/bin/activate
```

On Windows PowerShell, activate with `.venv\Scripts\Activate.ps1` instead.
Choose the extra for your vector store; installing the base package alone does
not install a vector store. Quote extras so shells such as zsh do not interpret
the brackets as filename patterns.

```bash
# FAISS backend (fast CPU similarity, no server needed)
python -m pip install "django-graph-search[local,faiss]"

# Qdrant backend (local path or remote server)
python -m pip install "django-graph-search[local,qdrant]"

# pgvector (PostgreSQL extension)
python -m pip install "django-graph-search[local,pgvector]"

# Qdrant with OpenAI / Cohere embeddings (configure the provider separately)
python -m pip install "django-graph-search[qdrant,openai]"
python -m pip install "django-graph-search[qdrant,cohere]"

```

**Optional dependency notice.** Avoid `[chromadb]` and `[all]` while the
[ChromaDB and orjson advisories](https://github.com/svalench/django_graph_search/blob/main/SECURITY.md)
remain unresolved. The quick start uses local Qdrant.

The base install requires only Django. The `local` extra installs
`sentence-transformers` and its dependencies, including PyTorch. The model
downloads on first use. Cloud providers require credentials and network access
and may charge per request. Extras install dependencies. Choose your
`VECTOR_STORE` and `EMBEDDINGS` in settings.

<details>
<summary>Previous release highlights</summary>

## Previous release 0.3.7

Security and reliability maintenance: consistent password-field protection,
per-user authenticated conversation history, CSRF middleware protection,
request validation, and filtered pgvector search fixes.
[Release notes](RELEASE_NOTES_0.3.7.md). Upgrade and rebuild existing indexes.

```bash
python -m pip install "django-graph-search[chromadb]==0.3.7"
```

## Previous release: 0.3.6

Bug-fix and security release. See the
[0.3.6 release notes](https://github.com/svalench/django_graph_search/blob/main/RELEASE_NOTES_0.3.6.md)
and [CHANGELOG.md](https://github.com/svalench/django_graph_search/blob/main/CHANGELOG.md).

```bash
python -m pip install "django-graph-search[chromadb]==0.3.6"
```

| Area | Change |
|------|--------|
| **Security** | With `follow_relations=True` the indexed text no longer includes *unlisted* fields of the root object (e.g. the `auth.User` password hash, which leaked via the REST `text` field). `password` is never indexed. **Rebuild your index after upgrading.** |
| **Qdrant works** | Point ids are UUID5-derived (Qdrant rejects arbitrary strings) and the `distance` option resolves correctly (`"Cosine"` used to raise). `query_points` is used on modern clients. |
| **`LANGGRAPH.TIMEOUT_SECONDS` enforced** | Passed to the LLM backend as `self.timeout` and applied as a hard limit around every `expand_query`/`rerank` call, with fallback on overrun. |
| **Fewer 500s** | `/similar/` returns 404/400 for unknown model / invalid pk; stale index entries and missing `django.contrib.admin` no longer crash; UUID primary keys are supported in metadata. |
| **Performance** | Search hits are hydrated with one `pk__in` query per model (was one per hit); in-process throttle evicts stale windows. |
| **Testing & compat** | Real-client integration tests (Qdrant `:memory:`, ChromaDB, FAISS); CI matrix Django 4.2 / 5.1 / 5.2 / 6.0 × Python 3.10–3.13; `mypy` clean. |

<details>
<summary><strong>0.3.5 highlights</strong> (maintenance)</summary>

Installation instructions, distribution contents and package validation, including
dependency checks and ChromaDB/FAISS CI.
See the [0.3.5 release notes](https://github.com/svalench/django_graph_search/blob/main/RELEASE_NOTES_0.3.5.md).

</details>

## Previous release: 0.3.4

Reliability & security hardening of the stable **0.3** line. Install with:

```bash
python -m pip install "django-graph-search[chromadb]==0.3.4"
```

Highlights vs **0.3.3** (full detail in [CHANGELOG.md](https://github.com/svalench/django_graph_search/blob/main/CHANGELOG.md) and [RELEASE_NOTES_0.3.4.md](https://github.com/svalench/django_graph_search/blob/main/RELEASE_NOTES_0.3.4.md)):

| Area | Change |
|------|--------|
| **Upsert everywhere** | Re-indexing no longer raises `DuplicateIDError` (ChromaDB) or duplicates documents (FAISS). |
| **Transaction-safe signals** | `AUTO_INDEX` dispatches via `transaction.on_commit`; delete captures `pk` before commit; bounded daemon thread pool (`THREAD_POOL_SIZE`). |
| **API security** | `/api/search/similar/` now enforces `GRAPH_SEARCH["API"]` permissions/throttling; REST `data` exposes only configured fields. |
| **FAISS persistence** | `VECTOR_STORE.OPTIONS: {"persist_path": ...}` saves and reloads the index across restarts. |
| **Search quality** | Model filters are pushed into the vector store (filtered queries fill `limit`); `find_similar` excludes the object itself. |
| **Indexing guardrails** | `MAX_RELATED_ITEMS` / `MAX_TEXT_LENGTH` limits, first-level prefetch against N+1. |

<details>
<summary><strong>0.3.3 highlights</strong> (stable 0.3 line vs 0.2.0)</summary>

| Area | Change |
|------|--------|
| **REST hits** | Each result includes `score` (0.0–1.0) and `text`. Optional `min_score` query parameter filters weak matches; responses may include `min_score_applied`. |
| **Indexing** | `weight_fields` is always honored, including with `fields: "__all__"`; weight `0.0` drops a field from indexed text. |
| **Async / non-blocking signals** | `ASYNC_INDEXING` (Celery, `thread` pool, django-q) or default `AUTO_INDEX_NON_BLOCKING` (pooled background threads for local SentenceTransformer). `AUTO_INDEX_SKIP_UPDATE_FIELDS` / per-model `skip_update_fields` skip noisy saves (`last_login`, etc.). Signals fire via `transaction.on_commit`. |
| **Admin** | Sidebar **Поиск** and **Статус индексации**; index coverage page; `min_score` on admin search. |
| **Backends / embeddings** | **Pgvector** (`[pgvector]`). **OpenAI** / **Cohere** (`[openai]`, `[cohere]`). Shared component registry per worker. |
| **Scores** | ChromaDB / FAISS / Qdrant normalize distances to 0–1; Chroma respects collection metric (L2 / cosine / IP). |
| **Security / API** | Optional `GRAPH_SEARCH["API"]`: permissions, throttling, `REQUIRE_AUTHENTICATION` (defaults stay open). |
| **Validation** | Invalid `limit` → **400**; values above 1000 clamped with a log warning. |
| **Fixes** | LangGraph empty `final_results`; Chroma metadata; delta cache TTL; conversational memory registry warning. |

</details>

</details>

## Quick Start

This walkthrough uses Qdrant and local embeddings. Install the `[local,qdrant]`
extra above first. It assumes an existing Django project with a migrated
`shop.Product` model and some saved products, including `name`, `description`,
`category` (FK), and `tags` (M2M). Replace the model label and field paths with
your own; the package does not create a `shop` app or sample records.

Use the local Qdrant path from one process at a time. Stop the development
server before running a separate indexing command. For multiple workers,
configure a Qdrant server URL instead of a local path.

### 1. Add to INSTALLED_APPS

```python
INSTALLED_APPS = [
    ...,
    "django_graph_search",
]
```

### 2. Configure GRAPH_SEARCH

```python
# settings.py
GRAPH_SEARCH = {
    "MODELS": [
        {
            "model": "shop.Product",
            # Index local fields + traverse relations with __ notation
            "fields": ["name", "description", "category__name", "tags__name"],
            "follow_relations": True,
            "relation_depth": 2,
        },
        # Or index all concrete fields (weight_fields still apply by field name):
        # {"model": "shop.Review", "fields": "__all__",
        #  "weight_fields": {"title": 2.0, "body": 1.0, "internal_note": 0.0}},
    ],
    "VECTOR_STORE": {
        "BACKEND": "django_graph_search.backends.QdrantBackend",
        "OPTIONS": {
            "path": "vector_db",
            "collection_name": "django_search",
        },
    },
    "EMBEDDINGS": {
        "default": {
            "BACKEND": "django_graph_search.embeddings.SentenceTransformerBackend",
            # Multilingual model — works with Russian, English, etc.
            "MODEL_NAME": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        },
        "fast": {
            "BACKEND": "django_graph_search.embeddings.SentenceTransformerBackend",
            "MODEL_NAME": "sentence-transformers/all-MiniLM-L6-v2",
        },
    },
    "DEFAULT_EMBEDDING": "default",
    "DEFAULT_RESULTS_LIMIT": 20,
    "DELTA_INDEXING": True,
    "CACHE": {
        "BACKEND": "file",   # Options: file | redis | db
        "OPTIONS": {"path": "graph_search_cache"},
        "TTL": 86400,
    },
    # Optional REST hardening — permissions / throttling (see "Securing the REST API"):
    # "API": { ... },
}
```

To restrict access to the main search, streaming, and conversational HTTP endpoints,
add an `"API"` block as described [below](#securing-the-rest-api-optional).

**Search relevance (semantic noise).** Vector search scores the full string built for indexing (all configured fields plus related rows when `follow_relations` is true). If results feel noisy or scores look flat, narrow `fields` to the attributes users actually query (e.g. `username`, `email`), set `follow_relations` / `relation_depth` lower, then rebuild the index. Admin Graph Search shows a **text preview** of indexed text per hit and supports optional **`min_score`** (same semantics as the REST API).

### 3. Add URLs

```python
# urls.py
from django.urls import path, include

urlpatterns = [
    ...,
    path("api/search/", include("django_graph_search.urls")),
]
```

### 4. Build the index

```bash
python manage.py build_search_index
```

This embeds the configured models' existing records. With the default local
embedding backend, the first non-empty index build also downloads the model.

### 5. Search

Start your local Django development server:

```bash
python manage.py runserver
```

In another terminal:

```bash
# REST API
curl "http://127.0.0.1:8000/api/search/?q=wireless+headphones&models=shop.Product&limit=5"

# Find similar items (replace 42 with an existing product's primary key)
curl "http://127.0.0.1:8000/api/search/similar/shop.Product/42/?limit=5"
```

The search endpoint returns JSON with a `results` list. The matches depend on
your records and embedding model; an empty index returns no matches. Add
`&min_score=0.75` only if you want to filter out lower-scoring matches.
The REST endpoints are open by default: configure [API access controls](#securing-the-rest-api-optional)
before exposing them outside local development.

## How It Works

```
Django ORM Model Graph
        │
        ▼
  Relation Traversal    <- FK, M2M, reverse relations up to depth N
        │
        ▼
  Text Concatenation    <- fields + related fields merged into one document
        │
        ▼
  Sentence Transformer  <- embeddings (dimensions depend on the model)
        │
        ▼
  Vector Store          <- ChromaDB / FAISS / Qdrant
        │
        ▼
  Semantic Search       <- cosine similarity, top-K results
```

## Python API

```python
from django_graph_search import search, index, get_similar

# Semantic search across models
results = search("red smartphone", models=["shop.Product"], limit=5)

# Index a single instance (e.g. in a signal)
index(product_instance)

# Find similar objects
similar = get_similar(product_instance, limit=5)
```

## Hybrid search and explanations

```python
from django_graph_search import search

hits = search(
    "Pixel PX42", models=["shop.Product"], limit=5,
    mode="hybrid", semantic_weight=0.7, keyword_weight=0.3, explain=True,
)
if hits:
    print(hits[0]["explanation"])
```

The regular search endpoint also accepts
`?q=Pixel&mode=hybrid&semantic_weight=0.7&keyword_weight=0.3&explain=true`.
Both weights must be in [0, 1] with a positive sum. Setting one to zero disables
that retrieval channel. Semantic search remains the default.

Hybrid scores use weighted reciprocal rank fusion with a rank constant of 60.
For each retrieved list, the contribution is `weight * 61 / (60 + rank)`,
starting at rank 1. Missing hits contribute zero. The sum is divided by the
sum of the weights. This score measures rank agreement, not probability.

PostgreSQL uses a GIN index, `plainto_tsquery('simple', ...)` and
`ts_rank_cd` over the indexed document, including related text. Query terms
must all match. Other built-in stores scan metadata and rank by token coverage,
phrase match and frequency. Prefer pgvector for large hybrid collections.
A custom backend needs `keyword_search(query, limit, filters)` or
`iter_metadata()` yielding `(document_id, metadata)` pairs.

`explanation.ranks` reports the component ranks. `explanation.field_cosine`
compares the query vector with fresh embeddings of configured fields on the
returned objects. These values range from -1 to 1 and do not sum to the score.
Zero-weight fields and password fields are excluded. This costs an extra
embedding batch, including when a hosted provider is used. Limit access and
request size accordingly.

### Adaptive hybrid search

Set `mode="adaptive"` in version 0.3.9 or later. Existing semantic and
fixed-weight hybrid calls keep their defaults.

```python
from django_graph_search import search

# Include "sku" in the model's fields, e.g. ["name", "sku", "description"].
hits = search("SKU: px-42", models=["shop.Product"], mode="adaptive")
if hits:
    print(hits[0]["ranking"])
    # On a verified SKU match:
    # {'semantic_weight': 0.0, 'keyword_weight': 1.0, 'reason': 'exact_sku'}
```

The same mode works with `.semantic_search(..., mode="adaptive")` and
`?q=PX-42&mode=adaptive`. Use `mode="hybrid"` to supply manual weights.
Every adaptive hit includes the decision in `ranking`, even without `explain`.

| Decision | Semantic / keyword | Rule |
|---|---:|---|
| `exact_sku` | 0 / 100 | Return only verified code matches with score 1. Skip fusion and query embedding unless field explanations are requested. |
| `all_terms` | 40 / 60 | A visible keyword candidate contains every distinct query token. |
| `partial_terms` | 80 / 20 | Keyword candidates cover only part of the query. |
| `no_keyword_hits` | 100 / 0 | Fall back to the semantic ranking. |
| `no_semantic_hits` | 0 / 100 | Only keyword candidates are available. |

A code must occupy the entire query, contain a digit and be 2–64 characters
long. Letters, digits and internal `-`, `_`, `.` and `/` separators are supported.
Optional prefixes include `SKU:`, `#`, `арт.` and `артикул`. Leading zeroes
and separators are significant. A request like *case for PX42* or an unknown
code goes through regular adaptive fusion. The rule uses the retrieved texts
and never consults benchmark labels.

Explicitly listing the direct text field `sku` enables lookup. Set
`"sku_field": "product_code"` in the model config for another listed text
field or `"sku_field": None` to disable lookup. Fields with nonpositive
weight are ignored. `fields="__all__"` does not opt in. Matching uses the
database's `iexact` behavior, subject to its Unicode and collation rules.
The current queryset, tenant and access policy apply before checking index
membership by model and primary key. Use a unique code per tenant where
possible. Multiple matches follow model configuration order, then primary key.
Use `explain=True` to include component ranks (`sku` on direct matches)
and field similarities.

## Searching a QuerySet

```python
from django.db import models
from django_graph_search import SemanticManager

class Product(models.Model):
    # Existing fields and relations go here.
    objects = SemanticManager()

products = (
    Product.objects.filter(is_active=True, price__lte=1000)
    .semantic_search("travel phone", mode="hybrid", limit=20)
    .select_related("category")[:5]
)
```

For a custom queryset, subclass `SemanticQuerySet` and use `.as_manager()`.
Search ranks candidates immediately and returns an ordered Django queryset.
Apply eligibility filters before calling it and slice afterwards. The default
limit is `DEFAULT_RESULTS_LIMIT`. Selective filters expand the candidate pool
up to 10,000 hits per channel and may return fewer results. A later
`order_by()` replaces relevance ordering.

## Tenant and object permissions

Configure each restricted model explicitly in `GRAPH_SEARCH["MODELS"]`.

```python
{
    "model": "shop.Product",
    "fields": ["name", "sku", "category__name", "tags__name"],
    "follow_relations": False,
    "tenant_field": "company_id",
    "queryset_filter": "shop.access.visible_products",
}
```

```python
# shop/access.py
def visible_products(rows, *, user, tenant):
    return rows.filter(company__members=user, is_published=True)

# Application code
hits = search("Pixel", user=request.user, tenant=request.tenant)
```

The tenant may be a model instance or its primary key. The server must establish
tenant membership. Use trusted middleware to set `request.tenant` for HTTP and
admin requests. Query parameters and JSON cannot select an identity. A missing
tenant denies access to models with `tenant_field`. A `queryset_filter` requires
an authenticated user and must return a queryset of the same model. The same
arguments are available on `get_similar`, `semantic_search` and `Searcher(...)`.

These options filter **root objects** against the live database. Restrict
related paths to data every authorized reader of the root may see. Automatic
traversal defaults to off for restricted models. Models without a policy remain
public to callers with endpoint access. Configure API authentication separately.
Restricted, queryset, hybrid and explained searches use deterministic retrieval
and bypass optional LangGraph reranking so raw candidates stay out of LLM calls.
After changing visibility or ownership, update the index to keep ranks current.

## Keeping related documents current

With `AUTO_INDEX=True`, saving a directly related category or tag refreshes
affected documents after commit. Adding, removing and clearing M2M links works
from either side. Use `build_search_index` after bulk updates, direct writes to
through tables or changes beyond the first relation hop. Clearing an index
rotates its delta cache namespace. Old entries expire under the configured TTL.


## REST API

| Endpoint | Method | Description |
|---|---|---|
| `/api/search/?q=...&models=...&limit=...&min_score=...` | `GET` | Semantic search; optional `min_score` (0.0–1.0) drops weaker hits |
| `/api/search/similar/{app}.{Model}/{id}/` | `GET` | Find similar objects |
| `/api/search/conversation/` | `POST` | Session-aware conversational search (optional, see below) |
| `/api/search/conversation/?conversation_id=...` | `DELETE` | Clear a conversation history |
| `/api/search/stream/` | `GET`, `POST` | Streaming search events (optional) |

Each result object includes **`model`**, **`pk`**, **`score`** (0.0–1.0), and **`text`**
(the indexed document string). When `min_score` is used, the response also contains
**`min_score_applied`**.

### Query parameters (`limit`)

The `limit` parameter controls how many results are returned (where supported):

| Where | Parameter |
|---|---|
| `/api/search/` | Query string `limit` |
| `/api/search/` | Query string `min_score` (optional, float 0.0–1.0) |
| `/api/search/similar/.../` | Query string `limit` |
| `/api/search/stream/` | Query string or JSON/form body `limit` |
| `/api/search/conversation/` | JSON/form field `limit` |

Rules:

- Must be a **positive integer** in the range **1–1000**. Values greater than **1000**
  are **clamped to 1000** and a warning is logged.
- Invalid values (non-numeric strings, negative numbers, booleans, etc.) produce
  **HTTP 400** with JSON `{"error": "'limit' must be a positive integer."}`.
- If `min_score` is set on **`/api/search/`**, only results with **`score >= min_score`**
  are returned. The JSON body includes **`min_score_applied`** with the threshold used.
  Invalid values return **HTTP 400**.

### Optional embedding backends (OpenAI / Cohere)

Instead of downloading a **sentence-transformers** model, you can point ``EMBEDDINGS`` at
``django_graph_search.embeddings.OpenAIEmbeddingBackend`` or
``django_graph_search.embeddings.CohereEmbeddingBackend`` (extras ``[openai]`` / ``[cohere]``).
Cohere uses asymmetric ``input_type``: indexing uses document mode and search uses query mode
(``embed_batch(..., is_query=False)`` vs ``embed(..., is_query=True)``).

### Async indexing from signals (optional)

When ``AUTO_INDEX`` is on, saves can block on large graphs. Enable ``ASYNC_INDEXING`` to offload work:

```python
"ASYNC_INDEXING": {
    "ENABLED": True,
    "BACKEND": "celery",  # or "thread" | "django_q"
    "CELERY_QUEUE": "search_indexing",
    "CELERY_TASK_PATH": "django_graph_search.tasks.index_instance_task",
    "CELERY_DELETE_TASK_PATH": "django_graph_search.tasks.delete_instance_task",
},
```

With ``thread``, indexing runs in a bounded daemon thread pool sized by ``THREAD_POOL_SIZE`` (no retries). With ``celery``, install Celery
and register tasks; if Celery is missing, the task module falls back to synchronous execution with a warning.

### Production: zero impact on unrelated requests

``AUTO_INDEX`` hooks **every** ``post_save`` for models listed in ``MODELS``. A login that updates
``auth.User.last_login``, or any frequent save on an indexed model, can load a local
**sentence-transformers** model and block the request thread for seconds.

Recommended for production web workers:

| Setting | Recommendation |
|---------|----------------|
| ``AUTO_INDEX`` | ``False`` if you rebuild with ``build_search_index`` or a Celery beat job |
| ``ASYNC_INDEXING`` | ``ENABLED: True`` with ``thread`` or ``celery`` when ``AUTO_INDEX`` stays on |
| ``MODELS`` | Do **not** index ``auth.User`` (or similar) unless you need user search; login saves are noisy |
| ``EMBEDDINGS`` | Prefer ``OpenAIEmbeddingBackend`` / ``CohereEmbeddingBackend`` in Gunicorn workers to avoid PyTorch in-process |
| ``AUTO_INDEX_SKIP_UPDATE_FIELDS`` | Default ``["last_login"]`` — skips indexing when ``save(update_fields=...)`` touches only those fields |
| ``AUTO_INDEX_NON_BLOCKING`` | Default ``True`` — with local **SentenceTransformer**, signal indexing runs in a **bounded daemon thread pool** so login/API are not blocked (model may still load in background) |
| ``ASYNC_INDEXING.THREAD_POOL_SIZE`` | Default ``4`` — size of the ``thread`` backend **daemon** pool; unbounded per-save threads are no longer created |
| ``MAX_RELATED_ITEMS`` | Default ``100`` — cap on related objects traversed per relation while building searchable text (protects against reverse-relation blowups) |
| ``MAX_TEXT_LENGTH`` | Default ``8000`` — hard cap on indexed text length so embedding models don't silently truncate |

Signal-driven indexing and deletion run via Django's ``transaction.on_commit``: background tasks re-read
objects from the database, so they only run after the transaction commits (no lost indexing on rollback,
no "object not found" races).

Example minimal fix for login latency:

```python
GRAPH_SEARCH = {
    "AUTO_INDEX": False,
    # or keep AUTO_INDEX and offload:
    # "ASYNC_INDEXING": {"ENABLED": True, "BACKEND": "thread"},
    # "AUTO_INDEX_SKIP_UPDATE_FIELDS": ["last_login"],
    "MODELS": [
        # avoid auth.User unless required
        {"model": "shop.Product", "fields": ["name", "description"]},
    ],
}
```

Heavy components (vector store client, embedding backend, graph resolver) are **cached once per
worker process** after the first search or index operation. Restart workers after changing
``GRAPH_SEARCH`` backends or embedding models — or call ``django_graph_search.settings.reload_settings()``
to re-read the configuration at runtime (useful in tests and long-lived shells).

For local **sentence-transformers**, run indexing in a dedicated Celery worker if web workers
must stay lean.

### Securing the REST API (optional)

**Scope:** Settings under `GRAPH_SEARCH["API"]` apply to **all** search endpoints:
**`GET /api/search/`**, **`/api/search/stream/`**, **`POST`** and **`DELETE /api/search/conversation/`**,
and **`/api/search/similar/.../`**.

By default the search endpoints remain **public** (backward compatible). Configure
``GRAPH_SEARCH["API"]`` to add authentication, permissions, and throttling:

```python
GRAPH_SEARCH = {
    # ... existing keys ...
    "API": {
        "REQUIRE_AUTHENTICATION": True,
        "PERMISSION_CLASSES": [
            # "rest_framework.permissions.IsAuthenticated",  # if DRF is installed
            # or a dotted path to a callable(request) -> bool
        ],
        "THROTTLE_CLASSES": [
            "django_graph_search.permissions.SimpleScopedRateThrottle",
        ],
        "THROTTLE_RATES": {
            "search": "60/minute",
            "search_authenticated": "300/minute",
        },
    },
}
```

``SimpleScopedRateThrottle`` applies **in-process** limits (per Gunicorn worker).
For accurate global limits across workers, use DRF cache-backed throttles or a
reverse-proxy rate limit.

## Management Commands

```bash
python manage.py build_search_index                  # Index all configured models
python manage.py build_search_index --model shop.Product  # Index one model
python manage.py clear_search_index                  # Remove all vectors
python manage.py search_index_status                 # Show index statistics
python manage.py purge_search_cache                  # Remove expired file delta cache (CACHE.BACKEND=file)
python manage.py purge_search_cache --dry-run        # Count expired entries without deleting
```

## Admin UI

With `django.contrib.admin` installed, the app adds a **Django Graph Search** section on the admin index (`/admin/`) with **Поиск** and **Статус индексации** entries. The legacy URL `/admin/graph-search/` still works for bookmarks and docs.

Disable the admin section and custom URLs with:

```python
GRAPH_SEARCH = {
    # ...
    "ADMIN_SEARCH_ENABLED": False,
}
```

## Supported Backends

See [SECURITY.md](https://github.com/svalench/django_graph_search/blob/main/SECURITY.md) for current dependency advisories and supported
local ChromaDB usage. Chroma server deployments need a separate security review.

| Backend | Best for | Server required |
|---|---|---|
| ChromaDB | Review the optional dependency notice before installing | No |
| FAISS | High-speed CPU search, offline | No |
| Qdrant | Local development or server deployments | Only for multiple processes |
| **pgvector** (`django_graph_search.backends.PgvectorBackend`) | Same PostgreSQL as Django, no separate vector server | PostgreSQL + `vector` extension |

> **FAISS persistence:** by default the FAISS index lives in process memory and is lost on restart. Pass `VECTOR_STORE.OPTIONS: {"persist_path": "vector_db/faiss.pkl"}` to save it to disk after every mutation and reload it on startup. The file is loaded with `pickle` — use only a **trusted local path** that untrusted users cannot overwrite (a malicious pickle is remote code execution).
>
> **Re-indexing semantics:** all backends use upsert semantics — re-saving an object overwrites its previous document (no duplicates, no `DuplicateIDError`).

Install: `python -m pip install "django-graph-search[local,pgvector]"`. Table is created automatically on first use (see backend docstring for `VECTOR_STORE.OPTIONS`).

## Delta Indexing & Cache

Enable `DELTA_INDEXING: True` to skip objects that haven’t changed since last index run. Choose a cache backend:

| Backend | Config | Use case |
|---|---|---|
| `file` | `OPTIONS.path` | Local dev |
| `redis` | `OPTIONS.alias` | Production |
| `db` | `OPTIONS.alias` | Simple setup |

With **`CACHE.BACKEND: "file"`**, each delta entry stores an **`expires_at`**
timestamp derived from **`CACHE.TTL`**. Expired entries are removed **lazily** when read;
the directory can still grow if keys are never re-read — run
`python manage.py purge_search_cache` periodically (or via cron), or use
`--dry-run` to count stale files without deleting. Redis/db backends use Django’s
cache TTL and do not require this command; `purge_search_cache` only affects the
file backend.

## LangGraph-powered search pipeline (optional)

Starting with this version, `django-graph-search` ships with an **optional**
orchestration layer built on top of [LangGraph](https://langchain-ai.github.io/langgraph/).
It is disabled by default; the public API (`Searcher.search`,
`Searcher.find_similar`, REST endpoints) is fully backwards-compatible.

When enabled, the pipeline runs as a small graph:

```
analyze_query → [expand_query] → vector_search → [rerank] → postprocess
```

Steps in `[brackets]` are toggled via settings, and each one degrades
gracefully: if the LLM backend fails or is not configured, the pipeline keeps
working using the deterministic vector search.

```python
GRAPH_SEARCH = {
    # ... your existing config ...
    "LANGGRAPH": {
        "ENABLED": True,                # Master switch.
        "QUERY_EXPANSION": True,        # Generate semantic reformulations.
        "RERANKING": True,              # Rerank top-K candidates.
        "MAX_EXPANDED_QUERIES": 3,
        "RERANK_TOP_K": 20,
        "TIMEOUT_SECONDS": 15,          # Hard limit per LLM call (expansion/rerank); on timeout the node falls back.
        "MAX_QUERY_LENGTH": 1024,
        "FALLBACK_ON_ERROR": True,      # Fall back to legacy search on graph errors.
        "USE_FOR_SIMILAR": False,       # Route find_similar through the graph.
        "LLM": {
            # Leave BACKEND=None to use the deterministic dummy backend.
            "BACKEND": None,
            "MODEL": None,
            "OPTIONS": {},
        },
    },
}
```

### Bring your own LLM backend

Implement `django_graph_search.llm.BaseLLMBackend` and point
`LANGGRAPH.LLM.BACKEND` at the dotted path. The contract is intentionally
tiny — `expand_query(query, models, max_variants)` and
`rerank(query, candidates, top_k)` — so you can wrap any provider
(OpenAI, Ollama, vLLM, your in-house service) in a few lines.

Your backend receives `LANGGRAPH.TIMEOUT_SECONDS` as `self.timeout` (unless you
pass an explicit `"timeout"` in `LLM.OPTIONS`) — forward it to your HTTP client.
Independently of that, the graph enforces the same limit around every
`expand_query`/`rerank` call: a call that overruns is abandoned and the node falls
back to the original query / vector order, so a slow LLM can never stall a search.

### Why optional?

The library refuses to add hard dependencies on `langgraph` or any LLM SDK.
If `langgraph` is not installed, the pipeline transparently uses an in-tree
sequential runner with the same node structure, so behaviour and tests stay
identical.

## Conversational search (optional)

For session-aware semantic search (follow-ups like "more", "only products",
"similar") enable the conversational endpoint. It is a thin search-first
shell on top of `Searcher` and never invents user intent: ambiguous
follow-ups are surfaced as a structured `clarification_needed` flag instead
of a hallucinated query.

```python
GRAPH_SEARCH = {
    # ... existing config ...
    "CONVERSATIONAL": {
        "ENABLED": True,
        "MEMORY_BACKEND": "redis",
        "MEMORY_OPTIONS": {
            "alias": "default",        # Django CACHES alias
            "key_prefix": "dgs_conv",
            "ttl": 3600,
        },
        "MAX_HISTORY_ITEMS": 10,
        "ALLOW_CLARIFICATIONS": True,
    },
}
```

For local development and tests, ``MEMORY_BACKEND: "inmemory"`` is fine. With
``DEBUG=False`` (typical production), the library emits a ``RuntimeWarning`` if
in-memory mode is left enabled — switch to ``redis`` (Django cache → Redis) so
every Gunicorn worker shares the same conversation state.

Endpoint: `POST /api/search/conversation/`

```json
// Request
{
  "query": "only products",
  "conversation_id": "abc-123",
  "models": ["shop.Product"],
  "limit": 5
}

// Response
{
  "conversation_id": "abc-123",
  "query": "only products",
  "interpreted_query": "red phone",
  "clarification_needed": false,
  "results": [...],
  "total": 5
}
```

Use `DELETE /api/search/conversation/?conversation_id=abc-123` to clear a
conversation. Authenticated history is scoped to the Django user's primary key;
another user cannot read or clear it by reusing the same conversation ID.
Upgrading to 0.3.7 starts new history namespaces. Anonymous conversation IDs
remain bearer identifiers: keep them private and use server-generated random IDs.
Require authentication for private conversations.

Keep `django.middleware.csrf.CsrfViewMiddleware` enabled and send a valid
`X-CSRFToken` header together with the CSRF cookie on POST/DELETE requests.
This applies to all clients when the middleware is enabled, including token or
custom-permission clients; authentication alone does not bypass CSRF checks.
These endpoints no longer bypass Django's CSRF middleware.

Built-in memory backends:

| Alias | Class | Best for |
|---|---|---|
| `inmemory` | `InMemoryBackend` | Tests, single-worker dev |
| `cache` / `redis` | `DjangoCacheBackend` | Production via Django cache (Redis, memcached) |

Bring your own by subclassing `BaseMemoryBackend` and pointing
`MEMORY_BACKEND` at the dotted path.

## Smart indexing (optional)

The classic indexer joins selected fields with whitespace. That works, but the
embedding model loses the *role* of each value: a category name and a body
paragraph become indistinguishable tokens. The optional `SmartIndexer` builds
structured documents with labelled sections so the embedder sees something
closer to:

```
Title: Pixel 8
Description:
Camera-first Android phone with Tensor G3.
Category: Phones
```

Enable it from settings — your existing index, signals, and management command
keep working because the resolver and `get_indexer()` factory pick the new
implementation transparently:

```python
GRAPH_SEARCH = {
    # ... your existing config ...
    "SMART_INDEXING": {
        "ENABLED": True,
        # Optional per-model templates; the indexer falls back to a heuristic
        # template based on your MODELS config when one is missing.
        "TEMPLATES": {
            "shop.Product": {
                "title_field": "name",
                "sections": [
                    {"label": "Description", "field": "description", "multiline": True},
                    {"label": "Category", "field": "category__name"},
                ],
            }
        },
    },
}
```

The original deterministic text is always appended as a safety net so smart
indexing never produces *less* searchable content than the legacy pipeline.
Disable the flag to fall back instantly — no reindex required to switch back.

## Streaming search endpoint (optional)

Long-running pipelines (query expansion, vector search, reranking) can stream
lifecycle events to the client so users see progress instead of staring at a
spinner. Two transports are supported:

- `ndjson` (default): one JSON object per line, ideal for `fetch` +
  `ReadableStream` and CLI tools like `jq`.
- `sse`: Server-Sent Events for `EventSource` clients.

Enable from settings:

```python
GRAPH_SEARCH = {
    # ... your existing config ...
    "STREAMING": {
        "ENABLED": True,
        "FORMAT": "ndjson",  # or "sse"
        "INCLUDE_INTERNAL_EVENTS": True,
    },
}
```

The endpoint is registered at `/<API_URL_PREFIX>/stream/` (default
`/api/search/stream/`) and returns HTTP 404 when disabled, so it is safe to
leave the URL config untouched.

Quick test:

```bash
curl -N "http://localhost:8000/api/search/stream/?q=phone"
```

Example event sequence (NDJSON):

```json
{"type": "query_received", "query": "phone"}
{"type": "vector_search_completed", "candidate_count": 12}
{"type": "completed", "total": 5}
{"type": "results", "results": [...], "total": 5}
{"type": "end"}
```

Under the hood the view subscribes a `queue.Queue` to a per-request
`EventHub`, runs the search in a worker thread, and yields events as soon as
the nodes publish them. The hub also powers structured logging and any
custom subscribers you register from your own apps.

## Comparison

| Feature | django-graph-search | Haystack | django-elasticsearch-dsl |
|---|---|---|---|
| Relation traversal | ✅ Auto | ❌ Manual | ❌ Manual |
| Semantic / vector search | ✅ | ❌ | Partial |
| No external server (local) | ✅ ChromaDB/FAISS | ❌ | ❌ |
| Multilingual out of box | ✅ | ❌ | ❌ |
| Admin UI | ✅ | Partial | ❌ |
| Delta indexing | ✅ | ❌ | ❌ |

## Contributing

Pull requests are welcome! Please open an issue first to discuss significant changes.

Fork and clone the repository, then run these commands from its root in a
virtual environment (activation instructions are in [Installation](#installation)):

```bash
git checkout -b feature/my-feature
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip

# Lightweight core suite: install test requirements, not the ML dependency tree.
python -m pip install "django>=4.2" "pytest>=9.0.0" "pytest-django>=4.0" "numpy>=1.26"
python -m pip install --no-deps -e .
python -m pytest tests/ -q -ra
```

`--no-deps` is intentional **only for this test environment**, not a supported
end-user installation. The suite uses SQLite, dummy embeddings, mocked cloud
clients, and the in-tree LangGraph fallback: no API keys, model downloads, or
external services are needed. NumPy is required by the mocked FAISS tests.
Tests needing real ChromaDB, FAISS, or PostgreSQL skip when unavailable; skipped
tests are not integration coverage.

For a small, model-free check of the relation traversal shown above:

```bash
python -m pytest tests/test_resolver.py::GraphResolverTests::test_build_searchable_text_includes_relations -q
```

To also run the existing local ChromaDB/FAISS integration tests, install
`"chromadb>=0.5.0"` and `"faiss-cpu>=1.7.4"` with `python -m pip install`, then
rerun the suite. This still does not exercise real embedding models or the
PostgreSQL integration test.

Check both distribution formats and their metadata before submitting a PR:

```bash
python -m pip install build twine
python -m build
python -m twine check --strict dist/*
```

CI runs the lightweight Python/Django matrix, a separate ChromaDB/FAISS job
with a normal full-dependency install and `pip check`, and a wheel-install smoke
test for imports, metadata, templates, and static assets. Commit your changes
and open a PR with the test results and any skips.

## License

MIT — see [LICENSE](https://github.com/svalench/django_graph_search/blob/main/LICENSE)

## Author

**Alexander Valenchits** — [GitHub](https://github.com/svalench)

## Links

- 📦 [PyPI Package](https://pypi.org/project/django-graph-search/)
- 🐛 [Issues](https://github.com/svalench/django_graph_search/issues)
- 🤖 [sentence-transformers](https://www.sbert.net)
- 🕷️ [ChromaDB](https://docs.trychroma.com)
