from __future__ import annotations

from .apps import DjangoGraphSearchConfig
from .indexer import Indexer, get_indexer
from .searcher import Searcher
from .query import SemanticManager, SemanticQuerySet
from .settings import get_settings

default_app_config = "django_graph_search.apps.DjangoGraphSearchConfig"


def search(query: str, models=None, limit: int | None = None, *, user=None, tenant=None,
           mode="semantic", semantic_weight=None, keyword_weight=None, explain=False):
    return Searcher(user=user, tenant=tenant).search(
        query, models=models, limit=limit, mode=mode, semantic_weight=semantic_weight,
        keyword_weight=keyword_weight, explain=explain,
    )


def index(instance) -> None:
    config = get_settings()
    model_cfg = next((cfg for cfg in config.models if cfg.model == instance._meta.label), None)
    if model_cfg is None:
        return
    get_indexer(config=config).index_instance(instance, model_cfg)


def get_similar(instance, limit: int | None = None, *, user=None, tenant=None):
    return Searcher(user=user, tenant=tenant).find_similar(instance, limit=limit)


__all__ = [
    "DjangoGraphSearchConfig",
    "Indexer",
    "get_indexer",
    "Searcher",
    "SemanticManager",
    "SemanticQuerySet",
    "search",
    "index",
    "get_similar",
]

