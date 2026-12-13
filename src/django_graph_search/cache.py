from __future__ import annotations

import json
import os
import time
import uuid
from abc import ABC, abstractmethod
from hashlib import sha256
from typing import Optional

from django.core.cache import caches

from .settings import CacheConfig, GraphSearchConfig


class BaseDeltaCache(ABC):
    @abstractmethod
    def get(self, key: str) -> Optional[str]:
        raise NotImplementedError

    @abstractmethod
    def set(self, key: str, value: str, ttl: int) -> None:
        raise NotImplementedError

    @abstractmethod
    def delete(self, key: str) -> None:
        raise NotImplementedError

    def purge_expired(self, dry_run: bool = False) -> int:
        """
        Удалить просроченные записи кэша (если бэкенд это поддерживает).

        Args:
            dry_run: Если True, только подсчитать кандидатов на удаление.

        Returns:
            Количество удалённых (или подлежащих удалению при dry_run) записей.
        """
        return 0


class FileDeltaCache(BaseDeltaCache):
    def __init__(self, directory: str, namespace: str = "") -> None:
        self.namespace = namespace
        self.directory = directory
        os.makedirs(self.directory, exist_ok=True)
        # Каталог растёт бесконечно без purge — чистим просроченное при старте.
        try:
            self.purge_expired()
        except Exception:  # noqa: BLE001 - очистка не должна ломать инициализацию
            pass

    def get(self, key: str) -> Optional[str]:
        path = self._key_to_path(key)
        if not os.path.exists(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as handle:
                payload = json.load(handle)
            expires_at = payload.get("expires_at")
            if expires_at is not None and time.time() > expires_at:
                try:
                    os.remove(path)
                except OSError:
                    pass
                return None
            return payload.get("value")
        except Exception:
            return None

    def set(self, key: str, value: str, ttl: int) -> None:
        path = self._key_to_path(key)
        payload = {
            "value": value,
            "expires_at": time.time() + ttl if ttl and ttl > 0 else None,
        }
        # Атомарная запись через tmp+rename: конкурентный читатель никогда
        # не увидит обрезанный на середине файл.
        tmp_path = f"{path}.{os.getpid()}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle)
        os.replace(tmp_path, path)

    def delete(self, key: str) -> None:
        path = self._key_to_path(key)
        if os.path.exists(path):
            os.remove(path)

    def purge_expired(self, dry_run: bool = False) -> int:
        """
        Пройти каталог и удалить json-файлы с истёкшим ``expires_at``.

        Args:
            dry_run: Только подсчёт без удаления.

        Returns:
            Число удалённых или кандидатов на удаление.
        """
        deleted = 0
        now = time.time()
        try:
            names = os.listdir(self.directory)
        except OSError:
            return 0
        for filename in names:
            if not filename.endswith(".json"):
                continue
            path = os.path.join(self.directory, filename)
            try:
                with open(path, "r", encoding="utf-8") as f:
                    payload = json.load(f)
                expires_at = payload.get("expires_at")
                if expires_at is not None and now > expires_at:
                    deleted += 1
                    if not dry_run:
                        os.remove(path)
            except Exception:
                pass
        return deleted

    def _key_to_path(self, key: str) -> str:
        digest = sha256((self.namespace + key).encode("utf-8")).hexdigest()
        return os.path.join(self.directory, f"{digest}.json")


class DjangoCacheDeltaCache(BaseDeltaCache):
    def __init__(self, alias: str, key_prefix: str) -> None:
        self.cache = caches[alias]
        self.key_prefix = key_prefix

    def get(self, key: str) -> Optional[str]:
        return self.cache.get(self._build_key(key))

    def set(self, key: str, value: str, ttl: int) -> None:
        self.cache.set(self._build_key(key), value, timeout=ttl)

    def delete(self, key: str) -> None:
        self.cache.delete(self._build_key(key))

    def _build_key(self, key: str) -> str:
        return f"{self.key_prefix}:{key}"


def build_delta_cache(config: GraphSearchConfig, *, invalidate: bool = False) -> BaseDeltaCache:
    """Rotate only this store's generation on clear. Old entries age out by TTL."""
    identity = json.dumps(
        [config.vector_store.backend, config.vector_store.options, config.cache.key_prefix],
        sort_keys=True, default=str,
    )
    scope = sha256(identity.encode()).hexdigest()
    marker = f"generation:{scope}"
    cache_cfg: CacheConfig = config.cache
    backend = cache_cfg.backend.lower()
    if backend == "file":
        directory = cache_cfg.options.get("path") or cache_cfg.options.get("directory")
        if not directory:
            directory = ".graph_search_cache"
        cache = FileDeltaCache(directory)
        if invalidate:
            cache.set(marker, uuid.uuid4().hex, ttl=0)
        epoch = cache.get(marker) or "initial"
        cache.namespace = f"{scope}:{epoch}:"
        return cache
    if backend in {"redis", "db"}:
        alias = cache_cfg.options.get("alias", "default")
        shared = caches[alias]
        key = f"{cache_cfg.key_prefix}:{marker}"
        if invalidate:
            shared.set(key, uuid.uuid4().hex, timeout=None)
        epoch = shared.get_or_set(key, lambda: uuid.uuid4().hex, timeout=None)
        prefix = f"{cache_cfg.key_prefix}:{scope}:{epoch}"
        return DjangoCacheDeltaCache(alias=alias, key_prefix=prefix)
    raise ValueError(f"Unsupported cache backend: {cache_cfg.backend}")

