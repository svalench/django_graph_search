"""Resolve visibility using the current database, independently of vector metadata."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from django.db.models import QuerySet
from django.utils.module_loading import import_string

from .exceptions import ConfigurationError


def has_policies(config):
    return any(cfg.tenant_field or cfg.queryset_filter for cfg in config.models)


def request_context(request):
    # Only middleware/application attributes are trusted. Never accept these
    # identities from a query parameter or client-supplied JSON.
    return {"user": getattr(request, "user", None), "tenant": getattr(request, "tenant", None)}


@dataclass(frozen=True)
class Visibility:
    user: Any = None
    tenant: Any = None
    queryset: Any = None

    def restrict(self, rows, cfg):
        if cfg is None:
            return rows.none()
        if self.queryset is not None:
            if self.queryset.model is not rows.model:
                return rows.none()
            rows = rows.using(self.queryset.db).filter(pk__in=self.queryset.values("pk"))
        if cfg.tenant_field:
            tenant_id = getattr(self.tenant, "pk", self.tenant)
            if tenant_id is None:
                return rows.none()
            rows = rows.filter(**{cfg.tenant_field: tenant_id})
        if cfg.queryset_filter:
            if not getattr(self.user, "is_authenticated", False):
                return rows.none()
            policy = import_string(cfg.queryset_filter)
            allowed = policy(rows, user=self.user, tenant=self.tenant)
            if not isinstance(allowed, QuerySet) or allowed.model is not rows.model:
                raise ConfigurationError("queryset_filter must return a matching QuerySet.")
            # Even an accidentally broad callback cannot escape the tenant.
            rows = rows.filter(pk__in=allowed.values("pk"))
        return rows
