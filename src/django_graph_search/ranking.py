"""Keyword retrieval, weighted reciprocal rank fusion and field diagnostics."""
from __future__ import annotations

import heapq
import math
from collections import Counter

from .adaptive import choose_weights, exact_skus, sku_candidate, tokens
from .backends.base import SearchResult
from .graph_resolver import SENSITIVE_FIELD_NAMES


def keyword_search(store, query, limit, filters):
    if hasattr(store, "keyword_search"):
        return store.keyword_search(query, limit, filters)
    if not hasattr(store, "iter_metadata"):
        raise ValueError("This backend does not support hybrid search.")
    terms = set(tokens(query))
    if not terms:
        return []

    def matches():
        for doc_id, meta in store.iter_metadata():
            if filters and any(meta.get(k) != v for k, v in filters.items()):
                continue
            text = meta.get("text", "")
            words = Counter(tokens(text))
            overlap = terms.intersection(words)
            if overlap:
                coverage = len(overlap) / len(terms)
                phrase = int(query.casefold() in text.casefold())
                frequency = sum(words[t] for t in overlap)
                yield (coverage, phrase, frequency), SearchResult(doc_id, coverage, meta)

    # Bounded result heap for stores without a native full-text index.
    best = heapq.nlargest(limit, matches(), key=lambda row: (row[0], row[1].id))
    return [hit for _, hit in best]


def fuse(semantic, keyword, semantic_weight, keyword_weight):
    """Weighted RRF, scaled so a first-place hit on both lists scores 1."""
    weights = (semantic_weight, keyword_weight)
    if any(not math.isfinite(w) or not 0 <= w <= 1 for w in weights) or not sum(weights):
        raise ValueError("Weights must be in [0, 1] with a positive sum.")
    hits, ranks, scores = {}, {}, {}
    for name, items, weight in zip(("semantic", "keyword"), (semantic, keyword), weights):
        if not weight:
            continue
        for rank, hit in enumerate(items, start=1):
            hits.setdefault(hit.id, hit)
            details = ranks.setdefault(hit.id, {})
            if name in details:
                continue
            details[name] = rank
            scores[hit.id] = scores.get(hit.id, 0.0) + weight * 61 / (60 + rank)
    ordered = sorted(scores, key=lambda key: (-scores[key], key))
    return [
        SearchResult(key, scores[key] / sum(weights), hits[key].metadata)
        for key in ordered
    ], ranks


def _cosine(left, right):
    if len(left) != len(right):
        raise ValueError("Query and field embeddings have different dimensions.")
    norm = math.hypot(*left) * math.hypot(*right)
    if not norm:
        return 0.0
    return max(-1.0, min(1.0, sum(a * b for a, b in zip(left, right)) / norm))


def explain_fields(searcher, query_vector, objects, hits, results, *, ranks):
    """Compare live explicit field values with the query in one embedding batch."""
    pending = []
    for hit, result in zip(hits, results):
        obj = objects[(result["model"], str(result["pk"]))]
        cfg = searcher._find_model_config(result["model"])
        fields = {}
        result["explanation"] = {"ranks": ranks[hit.id], "field_cosine": fields}
        paths = cfg.fields
        if paths == ["__all__"]:
            paths = [f.name for f in obj._meta.concrete_fields]
        for path in paths:
            if SENSITIVE_FIELD_NAMES.intersection(path.split("__")):
                continue
            if cfg.weight_fields.get(path, 1) <= 0:
                continue
            value = searcher.resolver._resolve_path(obj, path)
            text = " ".join(searcher.resolver._normalize_to_texts(value)).strip()
            if text:
                pending.append((fields, path, text[:searcher.config.max_text_length]))
    if pending:
        vectors = searcher.embedding_backend.embed_batch([p[2] for p in pending], is_query=False)
        for (fields, path, _), vector in zip(pending, vectors, strict=True):
            fields[path] = _cosine(query_vector, vector)


def _key(hit):
    return hit.metadata.get("model"), str(hit.metadata.get("pk"))


def _visible(searcher, retrieve, labels, size, exclude):
    """Expand the candidate window if filters removed the nearest neighbours."""
    window = max(16, size)
    while True:
        candidates = retrieve(window)
        eligible = [
            hit for hit in candidates
            if hit.metadata.get("model") in labels and hit.id != exclude
        ]
        objects = searcher._load_objects(eligible, restrict=True)
        visible = [hit for hit in eligible if _key(hit) in objects]
        if len(visible) >= size or len(candidates) < window or window >= 10000:
            return visible[:size], objects
        window = min(10000, window * 2)


def _format_hits(searcher, vector, objects, hits, ranks, *, explain, routing=None):
    results = [searcher._format_result(hit, objects) for hit in hits]
    if routing:
        semantic, keyword, reason = routing
        for result in results:
            result["ranking"] = {
                "semantic_weight": semantic, "keyword_weight": keyword, "reason": reason,
            }
    if explain:
        explain_fields(searcher, vector, objects, hits, results, ranks=ranks)
    return results


def _validate_options(mode, limit, semantic_weight, keyword_weight):
    if mode not in {"semantic", "hybrid", "adaptive"}:
        raise ValueError("mode must be semantic, hybrid or adaptive.")
    if mode == "adaptive" and (semantic_weight is not None or keyword_weight is not None):
        raise ValueError("Use hybrid for manual weights.")
    if limit <= 0:
        raise ValueError("limit must be positive.")


def ranked_search(searcher, query, models, limit, *, mode="semantic", semantic_weight=None,
                  keyword_weight=None, explain=False, exclude=None):
    _validate_options(mode, limit, semantic_weight, keyword_weight)
    labels = {c.model for c in searcher.config.models}
    if models is not None:
        labels.intersection_update(models)
    if not labels:
        return []
    if mode == "adaptive" and (code := sku_candidate(query)):
        exact, objects = exact_skus(searcher, labels, code, limit)
        if exact:
            vector = searcher.embedding_backend.embed(query, is_query=True) if explain else []
            ranks = {hit.id: {"sku": i} for i, hit in enumerate(exact, 1)}
            return _format_hits(
                searcher, vector, objects, exact, ranks,
                explain=explain, routing=(0.0, 1.0, "exact_sku"),
            )

    semantic_weight = 0.7 if semantic_weight is None else semantic_weight
    keyword_weight = 0.3 if keyword_weight is None else keyword_weight
    filters = {"model": next(iter(labels))} if len(labels) == 1 else None
    store = searcher.vector_store
    hybrid = mode != "semantic"
    size = max(limit, min(limit * 4, 200)) if hybrid else limit
    vector = []
    semantic, keyword, objects = [], [], {}
    if not hybrid or semantic_weight or explain:
        vector = searcher.embedding_backend.embed(query, is_query=True)
    if not hybrid or semantic_weight:
        semantic, objects = _visible(
            searcher, lambda n: store.search(vector, limit=n, filters=filters),
            labels, size, exclude,
        )
    routing = None
    if hybrid:
        if keyword_weight:
            keyword, matching = _visible(
                searcher, lambda n: keyword_search(store, query, n, filters),
                labels, size, exclude,
            )
            objects.update(matching)
        if mode == "adaptive":
            routing = choose_weights(set(tokens(query)), keyword, semantic)
            semantic_weight, keyword_weight, _ = routing
        hits, ranks = fuse(semantic, keyword, semantic_weight, keyword_weight)
    else:
        hits = semantic
        ranks = {hit.id: {"semantic": i} for i, hit in enumerate(hits, 1)}
    return _format_hits(
        searcher, vector, objects, hits[:limit], ranks, explain=explain, routing=routing,
    )
