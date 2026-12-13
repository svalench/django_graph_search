"""Opt-in Django ORM integration."""
from __future__ import annotations

from django.db import models

from .searcher import Searcher


class SemanticQuerySet(models.QuerySet):
    def semantic_search(self, query, *, limit=None, user=None, tenant=None, **options):
        """Rank the filtered queryset now and return a chainable ordered queryset."""
        if self.query.is_sliced:
            raise TypeError("Slice the QuerySet after semantic_search().")
        searcher = Searcher(user=user, tenant=tenant, queryset=self)
        hits = searcher.search(
            query, models=[self.model._meta.label], limit=limit, **options
        )
        if not hits:
            return self.none()
        order = models.Case(
            *(models.When(pk=hit["pk"], then=models.Value(i)) for i, hit in enumerate(hits)),
            output_field=models.IntegerField(),
        )
        cfg = searcher._find_model_config(self.model._meta.label)
        rows = searcher.visibility.restrict(self, cfg)
        return rows.filter(pk__in=[hit["pk"] for hit in hits]).order_by(order)


class SemanticManager(models.Manager.from_queryset(SemanticQuerySet)):  # type: ignore[misc]
    """Drop-in manager for models without custom querysets."""
