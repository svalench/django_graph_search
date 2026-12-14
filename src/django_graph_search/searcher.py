from __future__ import annotations

# pylint: disable=duplicate-code

import logging
from typing import Any, Dict, Iterable, List, Optional, Tuple, cast

from django.apps import apps
from django.core.exceptions import ValidationError
from django.urls import reverse

from .access import Visibility, has_policies
from .components import ComponentMixin
from .ranking import ranked_search
from .relations import prepare_queryset
from .events import EventHub
from .graph_resolver import GraphResolver, SENSITIVE_FIELD_NAMES
from .langgraph_agent import sort_vector_hits
from .llm import BaseLLMBackend, build_llm_backend
from .settings import GraphSearchConfig, ModelConfig

log = logging.getLogger(__name__)


class Searcher(ComponentMixin):
    """High-level search facade.

    The public API (:meth:`search`, :meth:`find_similar`) is unchanged. When
    ``GRAPH_SEARCH["LANGGRAPH"]["ENABLED"]`` is true the call is routed
    through the LangGraph orchestrator defined in
    :mod:`django_graph_search.langgraph_agent`; otherwise it follows the
    original linear path. Either way the returned shape is identical so
    callers do not need to know which path executed.
    """

    def __init__(
        self,
        config: Optional[GraphSearchConfig] = None,
        *,
        vector_store=None,
        embedding_backend=None,
        resolver: Optional[GraphResolver] = None,
        embedding_profile: Optional[str] = None,
        llm_backend: Optional[BaseLLMBackend] = None,
        event_hub: Optional[EventHub] = None,
        user=None,
        tenant=None,
        queryset=None,
    ) -> None:
        self._init_components(
            config=config,
            vector_store=vector_store,
            embedding_backend=embedding_backend,
            resolver=resolver,
            embedding_profile=embedding_profile,
        )
        self.visibility = Visibility(user, tenant, queryset)
        self.restricted = has_policies(self.config) or queryset is not None
        self._llm_backend = llm_backend
        self._event_hub = event_hub
        self._compiled_graph = None  # Lazy.

    # ------------------------------------------------------------------ public

    def search(
        self,
        query: str,
        models: Optional[Iterable[str]] = None,
        limit: Optional[int] = None,
        *,
        mode: str = "semantic",
        semantic_weight: Optional[float] = None,
        keyword_weight: Optional[float] = None,
        explain: bool = False,
    ) -> List[dict]:
        limit = self.config.default_results_limit if limit is None else limit
        model_list = list(models) if models else None
        if self.restricted or mode != "semantic" or explain:
            # Raw candidates must never reach an LLM or event stream before ACL checks.
            return ranked_search(
                self, query, model_list, limit, mode=mode, semantic_weight=semantic_weight,
                keyword_weight=keyword_weight, explain=explain,
            )
        if self.config.langgraph.enabled:
            try:
                return self._search_via_graph(query, models=model_list, limit=limit)
            except Exception as exc:  # noqa: BLE001
                if not self.config.langgraph.fallback_on_error:
                    raise
                log.warning("LangGraph search failed, falling back to linear path: %s", exc)
        return self._search_linear(query, models=model_list, limit=limit)

    def find_similar(
        self,
        instance,
        limit: Optional[int] = None,
    ) -> List[dict]:
        limit = limit or self.config.default_results_limit
        model_cfg = self._find_model_config(instance._meta.label)
        if self.restricted:
            from .indexer import make_doc_id

            rows = type(instance)._default_manager.filter(pk=instance.pk)
            instance = self.visibility.restrict(rows, model_cfg).first()
            if instance is None or model_cfg not in self.config.models:
                return []
            return ranked_search(
                self, self.resolver.build_searchable_text(instance, model_cfg),
                [model_cfg.model], limit, exclude=make_doc_id(model_cfg.model, instance.pk),
            )
        text = self.resolver.build_searchable_text(instance, model_cfg)
        # Reuse the same graph if requested; otherwise stay on the linear path
        # because instance-level similarity has historically been simpler.
        if self.config.langgraph.enabled and self.config.langgraph.use_for_similar:
            try:
                return self._search_via_graph(
                    text,
                    models=[instance._meta.label],
                    limit=limit,
                )
            except Exception as exc:  # noqa: BLE001
                if not self.config.langgraph.fallback_on_error:
                    raise
                log.warning("LangGraph find_similar failed, falling back: %s", exc)

        query_vector = self.embedding_backend.embed(text, is_query=True)
        from .indexer import make_doc_id

        own_doc_id = make_doc_id(instance._meta.label, instance.pk)
        # Запас: self + возможные дубликаты из старых индексов до upsert-фикса.
        fetch_limit = max(limit + 1, min(limit * 3, 100))
        results = self.vector_store.search(
            query_vector,
            limit=fetch_limit,
            filters={"model": instance._meta.label},
        )
        results = [item for item in results if item.id != own_doc_id][:limit]
        if len(results) < limit and fetch_limit < 1000:
            # Редкий кейс: self/дубликаты съели выдачу — второй проход шире.
            results = self.vector_store.search(
                query_vector,
                limit=min(max(limit * 10, fetch_limit), 1000),
                filters={"model": instance._meta.label},
            )
            results = [item for item in results if item.id != own_doc_id][:limit]
        results = sort_vector_hits(results)
        return self._format_results(results)

    # ----------------------------------------------------------- legacy path

    def _search_linear(
        self,
        query: str,
        *,
        models: Optional[List[str]],
        limit: int,
    ) -> List[dict]:
        """Original deterministic search path. Kept for backwards compatibility."""
        query_vector = self.embedding_backend.embed(query, is_query=True)
        filters = None
        fetch_limit = limit
        if models:
            if len(models) == 1:
                # Одна модель — фильтр на стороне vector store (иначе после
                # пост-фильтрации возвращалось бы меньше limit результатов).
                filters = {"model": models[0]}
            else:
                # Несколько моделей: over-fetch и пост-фильтр по metadata.
                fetch_limit = min(max(limit * 10, limit), 5000)
        results = self.vector_store.search(query_vector, limit=fetch_limit, filters=filters)
        if models and filters is None:
            allowed = set(models)
            results = [item for item in results if item.metadata.get("model") in allowed][
                :limit
            ]
        results = sort_vector_hits(results)
        return self._format_results(results)

    # ---------------------------------------------------------- LangGraph path

    def _search_via_graph(
        self,
        query: str,
        *,
        models: Optional[List[str]],
        limit: int,
    ) -> List[dict]:
        graph = self._get_or_build_graph()
        state = {
            "query": query,
            "models": models,
            "limit": limit,
            "rerank_top_k": self.config.langgraph.rerank_top_k,
        }
        out = graph.invoke(state)
        # LangGraph + StateGraph(dict): invoke() может не вернуть ключ final_results,
        # хотя узел postprocess отработал (см. stream). Добираем тем же постпроцессом.
        if "final_results" not in out:
            from .langgraph_agent import SearchState, postprocess_results_node

            out = postprocess_results_node(cast(SearchState, dict(out)))
        results = out.get("final_results") or []
        return self._format_results(results)

    def _get_or_build_graph(self):
        if self._compiled_graph is not None:
            return self._compiled_graph
        from .langgraph_agent import resolve_graph_factory

        factory = resolve_graph_factory(self.config.langgraph.search_graph)
        llm = self._llm_backend or build_llm_backend(
            self.config.langgraph.llm,
            timeout=self.config.langgraph.timeout_seconds,
        )
        # Forward ``event_hub`` only when the factory accepts it so custom
        # graphs without that parameter keep working.
        kwargs = {
            "embedding_backend": self.embedding_backend,
            "vector_store": self.vector_store,
            "llm": llm,
        }
        if self._event_hub is not None:
            try:
                self._compiled_graph = factory(
                    self.config, event_hub=self._event_hub, **kwargs
                )
                return self._compiled_graph
            except TypeError:
                log.debug("Search graph factory does not accept event_hub; skipping.")
        self._compiled_graph = factory(self.config, **kwargs)
        return self._compiled_graph

    # --------------------------------------------------------------- helpers

    def _format_results(self, items: List[Any]) -> List[dict]:
        """Сформировать ответ API; ORM-объекты грузятся одним запросом на модель (без N+1)."""
        objects = self._load_objects(items)
        return [self._format_result(item, objects) for item in items]

    def _load_objects(self, items: List[Any], *, restrict=False) -> Dict[Tuple[str, str], Any]:
        """Загрузить объекты по (model, str(pk)) батчами: один запрос на каждую модель."""
        pks_by_model: Dict[str, List[Any]] = {}
        for item in items:
            model_label = item.metadata.get("model")
            pk = item.metadata.get("pk")
            if model_label and pk is not None:
                pks_by_model.setdefault(model_label, []).append(pk)

        loaded: Dict[Tuple[str, str], Any] = {}
        for model_label, pks in pks_by_model.items():
            # Индекс может содержать «хвосты» удалённых из проекта моделей —
            # такие хиты отдаём без data/admin_url вместо 500.
            try:
                model_cls = self._get_model_class(model_label)
            except LookupError:
                log.warning("Skip stale index entries: model %r is not installed", model_label)
                continue
            try:
                found = model_cls._default_manager.filter(pk__in=pks)
                if restrict:
                    cfg = self._find_model_config(model_label)
                    found = prepare_queryset(self.visibility.restrict(found, cfg), cfg)
                for obj in found:
                    loaded[(model_label, str(obj.pk))] = obj
            except (ValueError, TypeError, ValidationError) as exc:
                log.warning("Cannot load %r objects for pks=%r: %s", model_label, pks, exc)
        return loaded

    def _format_result(self, item, objects: Optional[Dict[Tuple[str, str], Any]] = None) -> dict:
        model_label = item.metadata.get("model")
        pk = item.metadata.get("pk")
        raw_score = item.score
        score = float(raw_score) if raw_score is not None else 0.0
        score = max(0.0, min(1.0, score))
        text = item.metadata.get("text") or ""
        preview = f"{text[:200]}…" if len(text) > 200 else (text or None)
        data = {
            "model": model_label,
            "pk": pk,
            "score": score,
            "text": text,
            "text_preview": preview,
        }
        if model_label and pk is not None:
            if objects is None:
                objects = self._load_objects([item])
            obj = objects.get((model_label, str(pk)))
            if obj is not None:
                model_cfg = next(
                    (c for c in self.config.models if c.model == model_label), None
                )
                if model_cfg and (model_cfg.tenant_field or model_cfg.queryset_filter):
                    # An indexed snapshot can predate an ownership transfer or redaction.
                    current = self.resolver.build_searchable_text(obj, model_cfg)
                    data["text"] = current
                    data["text_preview"] = f"{current[:200]}…" if len(current) > 200 else current
                data["data"] = self._model_to_dict(obj, model_cfg)
                data["admin_url"] = self._admin_url(obj)
        return data

    def _model_to_dict(self, instance, model_cfg: Optional[ModelConfig]) -> dict:
        # Отдаём в API только поля, явно перечисленные в конфиге модели:
        # иначе сюда попадали служебные поля (password hash, токены и т.п.).
        allowed: Optional[set] = None
        if model_cfg is None:
            allowed = set()
        elif model_cfg.fields != ["__all__"]:
            allowed = {f.split("__", 1)[0] for f in model_cfg.fields}
        data = {}
        for field in instance._meta.concrete_fields:
            if field.name in SENSITIVE_FIELD_NAMES:
                continue
            if allowed is not None and field.name not in allowed:
                continue
            value = getattr(instance, field.name, None)
            if value is None:
                continue
            data[field.name] = str(value)
        return data

    def _admin_url(self, instance) -> str:
        app_label = instance._meta.app_label
        model_name = instance._meta.model_name
        try:
            return reverse(f"admin:{app_label}_{model_name}_change", args=[instance.pk])
        except Exception:
            return ""

    def _find_model_config(self, model_label: str) -> ModelConfig:
        for cfg in self.config.models:
            if cfg.model == model_label:
                return cfg
        return ModelConfig(model=model_label, fields=[], follow_relations=True)

    def _get_model_class(self, model_label: str):
        if "." not in model_label:
            return apps.get_model(model_label)
        app_label, model_name = model_label.split(".", 1)
        return apps.get_model(app_label, model_name)
