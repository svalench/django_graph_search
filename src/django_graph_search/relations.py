"""Shared relation selection for indexing and signal dependencies."""
from __future__ import annotations

from django.db import models

from .settings import ModelConfig


def indexed_relations(model, config: ModelConfig):
    """Yield the direct ORM edges whose values contribute to a document."""
    automatic = config.follow_relations and config.relation_depth > 1
    explicit = {path.split("__", 1)[0] for path in config.fields}
    for field in model._meta.get_fields():
        if not field.is_relation or field.related_model is None:
            continue
        reverse = field.auto_created and not field.concrete
        name = field.get_accessor_name() if reverse else field.name
        if name and (automatic or name in explicit or ("__all__" in explicit and field.concrete)):
            yield field, name


def prepare_queryset(queryset: models.QuerySet, config: ModelConfig) -> models.QuerySet:
    """Load direct edges in batches, including explicit paths with traversal off."""
    select, prefetch = [], []
    for field, name in indexed_relations(queryset.model, config):
        if field.many_to_many or field.one_to_many or not field.concrete:
            prefetch.append(name)
        elif field.many_to_one or field.one_to_one:
            select.append(name)
    if select:
        queryset = queryset.select_related(*select)
    if prefetch:
        queryset = queryset.prefetch_related(*prefetch)
    return queryset
