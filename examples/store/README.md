# Shelf · Django Graph Search demo

[Open the browser replay](https://svalench.github.io/django_graph_search/store.html)
to browse all 100,000 products, compare 100 recorded searches and switch vector
stores or hybrid weights. The replay shows first-round results with the median
time of five runs per query. It works offline when saved as an HTML file.

The Django shop accepts arbitrary queries and shows live timings. The bag
stays in browser memory. All products, brands and prices are synthetic.

## Run locally

From the repository root, with Python 3.13 and a fresh virtual environment, run

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[local,faiss]"
cd examples/store
python manage.py migrate --run-syncdb
python manage.py seed_store --cache-vectors
python manage.py runserver 127.0.0.1:8765 --noreload --nothreading
```

Open [the shop](http://127.0.0.1:8765/). The first index build downloads
the model. The first live search loads it into memory. For examples try
`VX45925`, `Plum noise cancelling Headphones`, `коврик для йоги` or
`charge my mobile without a wall socket`. Compare **Adaptive**, **70 / 30** and **50 / 50** on the SKU.
The hybrid column shows the selected semantic / keyword percentages or
**Exact SKU** for a verified direct lookup.

The default uses SQLite and an exact FAISS flat L2 index. The generated database
and index live under ignored `.data/100k/`. Only use a local index you created
yourself. FAISS persistence loads a pickle file. Run the server locally
and stop it before rebuilding with `python manage.py seed_store --index-only`.
The seed command refuses to overwrite an existing catalog. Its index rebuild
clears the demo vector collection. Use a dedicated demo database.

The 100k demo keeps its own files and database. Existing 10k catalogs can stay
in place. Seeding processes 5,000 products at a time. The optional
`--cache-vectors` flag saves float32 batches under `.data/100k/` keyed by
model, revision and ordered document texts. Seed the second store from the
same directory to reuse those embeddings. Omit the flag to encode each store
independently. The cache is never consulted during searches.

## PostgreSQL and pgvector

Use a PostgreSQL server with the vector extension installed. From
`examples/store`, set the standard connection variables to your test instance.

```bash
python -m pip install -e "../..[local,pgvector]" "psycopg[binary]"
export STORE_DB=postgres
export PGHOST=localhost PGPORT=5432 PGUSER=postgres
createdb dgs_catalog_demo_100k
psql -d dgs_catalog_demo_100k -c 'CREATE EXTENSION IF NOT EXISTS vector'
python manage.py migrate --run-syncdb
python manage.py seed_store --cache-vectors
python manage.py runserver 127.0.0.1:8765 --noreload --nothreading
```

Use a local password file or `PGPASSWORD` if required. The PostgreSQL configuration
uses a dedicated `demo_vectors` table with HNSW cosine similarity and a GIN
full-text index. Unset `STORE_DB` to return to SQLite.

## Benchmark method

Stop the server and run these commands once per configuration. The benchmark
writes new reports under `.data/100k/` by default. The recorded data bundled with the
demo stays unchanged.

```bash
python manage.py benchmark --rounds 5
python manage.py benchmark --balanced --rounds 5
python manage.py test catalog
python manage.py snapshot .data/store.html
```

Use `--output path/to/results.json.gz` for a compressed report. To update the
browser replay, replace the matching [report files](reports/) with all four new
runs, run the tests and then regenerate `python manage.py snapshot ../../docs/store.html`.
The **Benchmarks** tab always shows recorded data. **Compare** uses the actual
backend when running Django and the recordings when opened as a static file.

### Catalog and labels

[The fixed generator](catalog/inventory.py) creates 50 product types in ten
departments, 50 brands, five editions and eight colors. Each edition has a
feature tag. A deterministic shuffle assigns unique SKUs. The Django baseline
searches the same resolved text used for embedding, including department (FK)
and feature tag (M2M). This text is materialized during seeding, so the baseline
does not pay for joins. The demo catalog is read-only.

[The 100 labels](catalog/queries.py) are independent of the rankers. Each group
has equal weight. Relevance is binary.

The first 10,000 products retain the original names, SKUs and prices. The
additional 45 brands use the same product types, features and colors. SKU and
name queries are sampled from the original block, so all 100 query strings
match the [10k run](https://github.com/svalench/django_graph_search/tree/v0.3.9/examples/store/reports).
Labels for attributes and product types include all matching new SKUs. This
tests competition from similar variants. It does not measure a tenfold
increase in the diversity of product types.

| Group | Queries | Relevant set per query |
|---|---:|---|
| SKU | 20 | One exact product |
| Full name | 20 | One exact product |
| Attribute combination | 20 | All 50 brands with the requested type, feature and color |
| English use case | 20 | All 2,000 variants of the designated type |
| Russian query | 20 | All 2,000 variants of the designated type |

Use-case and Russian labels test product type only. They do not grade secondary
preferences within a type. English intents and Russian queries cover different
types, so the difference between those groups is not a controlled language test.
Repeated timings reuse the same 100 questions. Equal weighting of the five groups
is an experimental choice, not a measured distribution of store traffic.

### Retrieval and scoring

- **Django** applies case-insensitive substring filters for every whitespace token.
  It ranks exact SKU, exact name and name prefix first, then breaks ties by SKU.
- **Semantic** calls the public `search` API with a limit of 10.
- **Hybrid** retrieves up to 40 candidates per channel. Weighted reciprocal rank
  fusion uses a constant of 60. The main comparison uses the library defaults
  of 0.7 semantic and 0.3 keyword. The separate 0.5/0.5 check used the same
  workload. Validate tuning on held-out traffic before choosing weights for
  another application.
- **Adaptive hybrid** verifies a standalone SKU against visible indexed rows,
  then returns only exact matches. Other queries use the same candidate windows
  and fusion rule as hybrid. [The weight policy](../../README.md#adaptive-hybrid-search)
  depends on token coverage among visible candidates. Neither the labels nor
  the query group are available to the policy.

At 70/30, a keyword-only rank-one item scores 0.3, while even a semantic-only
rank-ten item scores about 0.61. Exact SKU matches can therefore disappear from
the top ten. Equal weights help, but ties can still move a match away from first
place. Adaptive lookup avoids that tie for a unique exact code.

Both engines use the same documents. FAISS uses exact L2 distance and a Python
keyword scan. PostgreSQL uses approximate cosine search and full-text ranking
with the simple configuration. These differences affect both timing and quality.
The experiment compares complete configurations. It does not isolate database
performance.

[The runner](catalog/management/commands/benchmark.py) warms each method with
three excluded queries and shuffles query/method pairs with a fixed seed in each
of five sequential rounds. Each method has 500 samples. The separate equal-weight
check adds another 500 samples per database. Wall time starts before the query
and ends after product retrieval. The public search API also formats hits before
the demo resolves them to product objects. There is no query-result cache.
Initialization, rendering, network transport and scoring are outside the timer.

- Hit@1 is the fraction with a relevant first result.
- Hit@10 is the fraction of searches with any relevant product in the first ten.
- MRR@10 averages reciprocal ranks of the first relevant item, with zero for misses.
- nDCG@10 discounts binary matches by log2(rank + 1) and divides by the ideal
  score given the number of relevant products. Missing ranks contribute zero.
- p50 is the median and p95 is the nearest-rank 95th percentile of all 500 times.

### Exact SKU performance

There are 20 unique codes per method and five rounds per code. These results
use the same 100,000 products as the [overall comparison](../../README.md#100000-product-search-benchmark).

| Storage | Search | SKU Hit@1 | SKU Hit@10 | SKU p50 ms |
|---|---|---:|---:|---:|
| PostgreSQL + pgvector | Django `icontains` | 100% | 100% | 46.139 |
|  | Semantic | 0% | 0% | 15.030 |
|  | Hybrid 70/30 | 0% | 0% | 18.424 |
|  | Hybrid 50/50 | 45% | 100% | 18.601 |
|  | Adaptive hybrid | 100% | 100% | 85.127 |
| SQLite + FAISS | Django `icontains` | 100% | 100% | 32.030 |
|  | Semantic | 0% | 0% | 19.360 |
|  | Hybrid 70/30 | 0% | 0% | 527.532 |
|  | Hybrid 50/50 | 30% | 100% | 509.149 |
|  | Adaptive hybrid | 100% | 100% | 39.050 |

## Reference run

December 14, 2026 on macOS 27.0.1 arm64, Python 3.13.7, Django 6.1.1,
django-graph-search 0.3.9 from PyPI,
PyTorch 2.14.0, Sentence Transformers 6.1.0.
The model is `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`
at revision `e8f8c211226b894fcb81acc59f3b34ba3efd5f42` with 384 dimensions.
SQLite 3.50.4 used FAISS 1.15.1. PostgreSQL 16.2 used pgvector 0.6.2.
Index construction used four CPU threads. Both timed searches used one PyTorch
thread (`OMP_NUM_THREADS=1`) to avoid a local OpenMP runtime conflict.
The demo sets one thread by default. To reproduce the indexing setting, prefix
only the seed command with `OMP_NUM_THREADS=4`.

Each compressed JSON file contains the package versions, catalog fingerprint,
summary metrics by query group and all trials with query text, product IDs,
round, latency, adaptive routing decisions and individual scores. The test suite
checks all 5,000 trials against the labels and recomputes every aggregate.
