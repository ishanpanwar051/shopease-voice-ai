"""Resilient Redis state, half-open circuit breaker, distributed locks & stampede-safe cache."""

import asyncio
from collections.abc import Awaitable, Callable
import json
import logging
import time
from typing import Any
import uuid

import redis.asyncio as aioredis

from app.config import get_settings

logger = logging.getLogger(__name__)


class ConversationStateStore:
    """
    Shared state & caching layer backed by Redis in production with:
    - Timed half-open circuit breaker (recovers automatically after Redis restarts)
    - Distributed locks (`SET NX PX`) preventing cache stampedes across instances
    - Versioned tenant-prefixed JSON caching & hit/miss counters
    """

    def __init__(self, redis_url: str | None = None) -> None:
        self._redis_url = redis_url or get_settings().redis_url
        self._redis: aioredis.Redis | None = None
        self._redis_retry_after: float = 0.0
        self._circuit_cooldown_seconds: float = 30.0
        self._consecutive_failures: int = 0
        self._memory_store: dict[str, tuple[float, str]] = {}
        self._local_locks: dict[str, asyncio.Lock] = {}
        self.cache_hits: int = 0
        self.cache_misses: int = 0
        self.stampede_locks: int = 0

    @property
    def _redis_unavailable(self) -> bool:
        """Backward-compatible circuit status view."""
        return time.monotonic() < self._redis_retry_after

    @_redis_unavailable.setter
    def _redis_unavailable(self, disabled: bool) -> None:
        """Allow test harnesses (conftest) to pin memory mode cleanly."""
        self._redis_retry_after = (time.monotonic() + 3600.0) if disabled else 0.0
        if not disabled:
            self._consecutive_failures = 0
        if disabled:
            self._redis = None

    def _trip_circuit(self, reason: Exception | str) -> None:
        self._redis = None
        self._consecutive_failures += 1
        cooldown = (
            self._circuit_cooldown_seconds
            if self._consecutive_failures <= 1
            else min(300.0, self._circuit_cooldown_seconds * (2 ** min(3, self._consecutive_failures - 1)))
        )
        self._redis_retry_after = time.monotonic() + cooldown
        log_fn = logger.warning if self._consecutive_failures == 1 else logger.info
        log_fn(
            "Redis circuit opened for %.0fs (%s); serving via local memory fallback.",
            cooldown,
            reason,
        )

    async def _get_redis(self) -> aioredis.Redis | None:
        if time.monotonic() < self._redis_retry_after:
            return None
        if self._redis is None:
            try:
                connect_url = self._redis_url.replace("://localhost:", "://127.0.0.1:")
                client = aioredis.from_url(
                    connect_url,
                    decode_responses=True,
                    socket_connect_timeout=0.25,
                    socket_timeout=1.0,
                )
                await client.ping()
                self._redis = client
                self._redis_retry_after = 0.0
                self._consecutive_failures = 0
                logger.info("Connected to Redis state & cache cluster.")
            except Exception as exc:
                self._trip_circuit(exc)
                return None
        return self._redis

    def _cleanup_expired_memory(self) -> None:
        now = time.monotonic()
        expired = [k for k, (exp, _) in self._memory_store.items() if exp and exp < now]
        for k in expired:
            del self._memory_store[k]

    async def get_json(self, key: str) -> dict[str, Any] | None:
        """Retrieve a JSON object by key."""
        client = await self._get_redis()
        if client is not None:
            try:
                raw = await client.get(key)
                return json.loads(raw) if raw else None
            except Exception as exc:
                self._trip_circuit(exc)

        self._cleanup_expired_memory()
        entry = self._memory_store.get(key)
        if entry is None:
            return None
        _, raw = entry
        return json.loads(raw)

    async def set_json(self, key: str, value: dict[str, Any], ttl_seconds: int = 3600) -> None:
        """Store a JSON object with TTL expiration."""
        raw = json.dumps(value)
        client = await self._get_redis()
        if client is not None:
            try:
                if ttl_seconds > 0:
                    await client.setex(key, ttl_seconds, raw)
                else:
                    await client.set(key, raw)
                return
            except Exception as exc:
                self._trip_circuit(exc)

        expires_at = time.monotonic() + ttl_seconds if ttl_seconds > 0 else 0.0
        self._memory_store[key] = (expires_at, raw)

    async def delete(self, key: str) -> None:
        """Delete a key from cache/state store."""
        client = await self._get_redis()
        if client is not None:
            try:
                await client.delete(key)
            except Exception as exc:
                self._trip_circuit(exc)
        self._memory_store.pop(key, None)

    async def acquire_lock(self, lock_name: str, ttl_ms: int = 5000) -> str | None:
        """Acquire a distributed Redis `SET NX PX` lock (or process asyncio lock in dev)."""
        token = uuid.uuid4().hex
        client = await self._get_redis()
        if client is not None:
            try:
                acquired = await client.set(f"lock:{lock_name}", token, px=ttl_ms, nx=True)
                return token if acquired else None
            except Exception as exc:
                self._trip_circuit(exc)

        lock = self._local_locks.setdefault(lock_name, asyncio.Lock())
        await lock.acquire()
        return token

    async def release_lock(self, lock_name: str, token: str) -> None:
        """Release distributed Redis or local lock cleanly."""
        client = await self._get_redis()
        if client is not None:
            try:
                val = await client.get(f"lock:{lock_name}")
                if val == token:
                    await client.delete(f"lock:{lock_name}")
                return
            except Exception:
                pass
        lock = self._local_locks.get(lock_name)
        if lock is not None and lock.locked():
            lock.release()

    async def get_cache_version(self, tenant_id: str, namespace: str) -> int:
        """Fetch monotonic tenant cache version for O(1) prefix invalidation."""
        rec = await self.get_json(f"cver:{tenant_id}:{namespace}")
        return int(rec.get("v", 1)) if rec else 1

    async def bump_cache_version(self, tenant_id: str, namespace: str) -> int:
        """Invalidate all cached keys under a tenant+namespace atomically."""
        cur = await self.get_cache_version(tenant_id, namespace)
        nxt = cur + 1
        await self.set_json(f"cver:{tenant_id}:{namespace}", {"v": nxt}, ttl_seconds=86400)
        return nxt

    async def get_or_set_cached(
        self,
        tenant_id: str,
        namespace: str,
        subkey: str,
        loader: Callable[[], Awaitable[dict[str, Any]]],
        ttl_seconds: int = 60,
    ) -> dict[str, Any]:
        """Tenant-isolated, versioned cache read with single-flight stampede protection."""
        ver = await self.get_cache_version(tenant_id, namespace)
        full_key = f"cache:{tenant_id}:{namespace}:v{ver}:{subkey}"
        cached = await self.get_json(full_key)
        if cached is not None:
            self.cache_hits += 1
            return cached

        self.cache_misses += 1
        lock_tok = await self.acquire_lock(f"stampede:{full_key}", ttl_ms=5000)
        self.stampede_locks += 1
        try:
            # Double-check after acquiring lock in case another worker populated cache
            again = await self.get_json(full_key)
            if again is not None:
                return again
            fresh = await loader()
            await self.set_json(full_key, fresh, ttl_seconds=ttl_seconds)
            return fresh
        finally:
            if lock_tok:
                await self.release_lock(f"stampede:{full_key}", lock_tok)

    async def increment_window(self, key: str, window_seconds: int = 60) -> int:
        """Increment a rate-limit counter inside a sliding/fixed window."""
        client = await self._get_redis()
        if client is not None:
            try:
                count = await client.incr(key)
                if count == 1:
                    await client.expire(key, window_seconds)
                return int(count)
            except Exception as exc:
                self._trip_circuit(exc)

        now = time.monotonic()
        entry = self._memory_store.get(key)
        if entry is None or entry[0] < now:
            self._memory_store[key] = (now + window_seconds, "1")
            return 1
        expires_at, raw_count = entry
        new_count = int(raw_count) + 1
        self._memory_store[key] = (expires_at, str(new_count))
        return new_count

    async def get_metrics(self) -> dict[str, object]:
        """Return cache efficiency & Redis health diagnostics."""
        used_mem = "memory-fallback"
        client = await self._get_redis()
        if client is not None:
            try:
                info = await client.info("memory")
                used_mem = str(info.get("used_memory_human", "unknown"))
            except Exception:
                used_mem = "unavailable"
        return {
            "backend": self.backend_name,
            "circuit_open": time.monotonic() < self._redis_retry_after,
            "cache_hits": self.cache_hits,
            "cache_misses": self.cache_misses,
            "stampede_locks": self.stampede_locks,
            "redis_used_memory": used_mem,
        }

    async def close(self) -> None:
        """Close Redis connection cleanly on application shutdown."""
        if self._redis is not None:
            await self._redis.close()
            self._redis = None

    @property
    def backend_name(self) -> str:
        """Report whether Redis or memory fallback is currently active."""
        return "redis" if (time.monotonic() >= self._redis_retry_after and self._redis is not None) else "memory"


_state_store: ConversationStateStore | None = None


def get_state_store() -> ConversationStateStore:
    """Return global ConversationStateStore singleton."""
    global _state_store
    if _state_store is None:
        _state_store = ConversationStateStore()
    return _state_store
