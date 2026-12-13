from __future__ import annotations

# pylint: disable=duplicate-code

from typing import Iterable, List, Optional

from django.apps import apps
from django.db import models
from .backends.base import Document
from .cache import BaseDeltaCache, build_delta_cache
from .exceptions import ConfigurationError
from .components import ComponentMixin
from .graph_resolver import GraphResolver
from .settings import GraphSearchConfig, ModelConfig
from .relations import prepare_queryset
from .utils import hash_text


def make_doc_id(model_label: str, pk: object) -> str:
    return f"{model_label}:{pk}"


def serialize_pk(pk: object) -> object:
    """
    Привести pk к типу, который принимают metadata всех бэкендов
    (Chroma — только str/int/float/bool, pgvector — JSON). UUID и прочие
    объекты становятся строкой; int/str остаются как есть.
    """
    if isinstance(pk, bool):
        return str(pk)
    if isinstance(pk, (int, str)):
        return pk
    return str(pk)


def get_indexer(
    config: Optional[GraphSearchConfig] = None,
    **kwargs,
):
    """Return the configured indexer instance.

    By default returns :class:`Indexer`. When
    ``GRAPH_SEARCH["SMART_INDEXING"]["ENABLED"]`` is ``True`` the dotted-path
    in ``SMART_INDEXING.INDEXER`` is loaded instead — typically
    :class:`~django_graph_search.langgraph_indexer.SmartIndexer`.

    The factory keeps the public surface stable: callers do not need to know
    which implementation they are using because both expose the same methods
    (``index_queryset``, ``index_instance``, ``delete_instance``,
    ``rebuild_all``).
    """
    from .settings import get_settings
    from django.utils.module_loading import import_string

    cfg = config or get_settings()
    if not cfg.smart_indexing.enabled:
        return Indexer(config=cfg, **kwargs)
    indexer_cls = import_string(cfg.smart_indexing.indexer)
    return indexer_cls(config=cfg, **kwargs)


class Indexer(ComponentMixin):
    def __init__(
        self,
        config: Optional[GraphSearchConfig] = None,
        *,
        vector_store=None,
        embedding_backend=None,
        resolver: Optional[GraphResolver] = None,
        embedding_profile: Optional[str] = None,
        delta_cache: Optional[BaseDeltaCache] = None,
    ) -> None:
        self._init_components(
            config=config,
            vector_store=vector_store,
            embedding_backend=embedding_backend,
            resolver=resolver,
            embedding_profile=embedding_profile,
        )
        self.delta_cache = delta_cache
        if self.delta_cache is None and self.config.delta_indexing:
            self.delta_cache = build_delta_cache(self.config)

    def index_queryset(
        self,
        queryset: models.QuerySet,
        config: ModelConfig,
        batch_size: int = 100,
    ) -> int:
        total = 0
        batch: List[models.Model] = []
        # chunk_size=batch_size: иначе iterator() игнорирует prefetch_related.
        for instance in prepare_queryset(queryset, config).iterator(chunk_size=batch_size):
            batch.append(instance)
            if len(batch) >= batch_size:
                total += self._index_batch(batch, config)
                batch = []
        if batch:
            total += self._index_batch(batch, config)
        return total

    def index_instance(self, instance: models.Model, config: ModelConfig) -> None:
        self._index_batch([instance], config)

    def delete_instance(self, model_name: str, pk: object) -> None:
        doc_id = make_doc_id(model_name, pk)
        self.vector_store.delete([doc_id])
        if self.delta_cache is not None:
            self.delta_cache.delete(doc_id)

    def rebuild_all(self) -> dict:
        result = {}
        for model_cfg in self.config.models:
            model_cls = self._get_model_class(model_cfg.model)
            count = self.index_queryset(model_cls._default_manager.all(), model_cfg)
            result[model_cfg.model] = count
        return result

    def _index_batch(self, batch: Iterable[models.Model], config: ModelConfig) -> int:
        prepared = []
        for instance in batch:
            text = self.resolver.build_searchable_text(instance, config)
            text_hash = hash_text(text)
            doc_id = make_doc_id(instance._meta.label, instance.pk)
            if self.delta_cache is not None:
                cached_hash = self.delta_cache.get(doc_id)
                if cached_hash == text_hash:
                    continue
            prepared.append((instance, text, text_hash))

        if not prepared:
            return 0

        texts = [item[1] for item in prepared]
        embeddings = self.embedding_backend.embed_batch(texts, is_query=False)
        documents: List[Document] = []
        for (instance, text, text_hash), embedding in zip(prepared, embeddings):
            model_label = instance._meta.label
            doc_id = make_doc_id(model_label, instance.pk)
            documents.append(
                Document(
                    id=doc_id,
                    embedding=embedding,
                    metadata={
                        "model": model_label,
                        "pk": serialize_pk(instance.pk),
                        "text": text,
                    },
                    text=text,
                )
            )
        self.vector_store.add_documents(documents)
        if self.delta_cache is not None:
            ttl = self.config.cache.ttl
            for instance, _text, text_hash in prepared:
                doc_id = make_doc_id(instance._meta.label, instance.pk)
                self.delta_cache.set(doc_id, text_hash, ttl=ttl)
        return len(documents)

    def _get_model_class(self, model_path: str):
        if "." not in model_path:
            raise ConfigurationError("Model path must be in 'app.Model' format.")
        app_label, model_name = model_path.split(".", 1)
        try:
            return apps.get_model(app_label, model_name)
        except LookupError as exc:
            raise ConfigurationError(f"Model '{model_path}' not found.") from exc

