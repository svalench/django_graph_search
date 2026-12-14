"""Query routing for adaptive hybrid search. No catalog-specific patterns or labels."""

from __future__ import annotations

import re

from django.db import models

from .backends.base import SearchResult
from .graph_resolver import SENSITIVE_FIELD_NAMES
from .indexer import make_doc_id, serialize_pk
from .relations import prepare_queryset


_CODE = re.compile(r"[^\W_]+(?:[._/-][^\W_]+)*")
_PREFIX = re.compile(r"^(?:(?:sku|арт\.?|артикул)(?:\s*[:#№]\s*|\s+)|#\s*)", re.I)


def sku_candidate(query):
    """Only route a whole identifier. 'case for PX42' may mean an accessory."""
    code = _PREFIX.sub("", query.strip(), count=1)
    if not 2 <= len(code) <= 64 or not _CODE.fullmatch(code):
        return None
    if not any(char.isdigit() for char in code):
        return None
    return code


def exact_skus(searcher, labels, code, limit):
    """Require both current ORM visibility and membership in the search index."""
    hits, objects = [], {}
    for cfg in searcher.config.models:
        field = cfg.sku_field
        if cfg.model not in labels or not field or field in SENSITIVE_FIELD_NAMES:
            continue
        if cfg.weight_fields.get(field, 1) <= 0:
            continue
        model = searcher._get_model_class(cfg.model)
        if not any(
            f.name == field and isinstance(f, (models.CharField, models.TextField))
            for f in model._meta.concrete_fields
        ):
            continue
        rows = searcher.visibility.restrict(model._default_manager.all(), cfg)
        matches = rows.filter(**{f"{field}__iexact": code}).order_by("pk")
        for obj in prepare_queryset(matches, cfg).iterator(chunk_size=min(100, limit)):
            metadata = {"model": cfg.model, "pk": serialize_pk(obj.pk)}
            if not searcher.vector_store.count_documents(metadata):
                continue
            metadata["text"] = searcher.resolver.build_searchable_text(obj, cfg)
            hits.append(SearchResult(make_doc_id(cfg.model, obj.pk), 1.0, metadata))
            objects[cfg.model, str(obj.pk)] = obj
            if len(hits) == limit:
                return hits, objects
    return hits, objects


def choose_weights(terms, keyword, semantic):
    """Use lexical evidence from visible candidates, independent of backend score scale."""
    if not keyword:
        return 1.0, 0.0, "no_keyword_hits"
    if not semantic:
        return 0.0, 1.0, "no_semantic_hits"
    if terms and any(terms.issubset(tokens(hit.metadata.get("text", ""))) for hit in keyword):
        return 0.4, 0.6, "all_terms"
    return 0.8, 0.2, "partial_terms"


def tokens(text):
    return re.findall(r"\w+", text.casefold())
