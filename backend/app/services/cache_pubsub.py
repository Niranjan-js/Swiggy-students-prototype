"""Distributed-ready Redis cache, quota tracker, rate limiter, and pub/sub service with in-memory fallback."""

from __future__ import annotations

import json
import time
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import Any

from backend.app.config import get_settings


class CacheAndRateStore:
    """
    Provides sliding-window rate limiting, daily AI quotas, and TTL/JSON caching.
    Uses Redis when `redis` package + reachable server are configured, and
    seamlessly falls back to thread-safe in-memory structures locally.
    """

    def __init__(self, redis_url: str | None = None) -> None:
        self.redis_url = (redis_url or "").strip()
        self._redis = None
        self._connect_redis()

        self._lock = Lock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._kv: dict[str, tuple[float, Any]] = {}
        self._daily_counts: dict[str, int] = {}

    def _connect_redis(self) -> None:
        if not self.redis_url:
            self._redis = None
            return
        try:
            import redis  # type: ignore

            client = redis.from_url(self.redis_url, decode_responses=True, socket_connect_timeout=0.4)
            client.ping()
            self._redis = client
        except Exception:
            self._redis = None

    @property
    def backend_name(self) -> str:
        return "redis" if self._redis is not None else "in_memory"

    def ping(self) -> bool:
        """Check whether live Redis is currently responsive."""
        if self._redis is None:
            return False
        try:
            return bool(self._redis.ping())
        except Exception:
            self._redis = None
            return False

    def allow_rate(self, key: str, max_requests: int, window_seconds: int) -> bool:
        if self._redis is not None:
            try:
                pipe = self._redis.pipeline()
                rkey = f"rl:{key}"
                pipe.incr(rkey)
                pipe.expire(rkey, window_seconds)
                count, _ = pipe.execute()
                return int(count) <= max_requests
            except Exception:
                pass

        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            q = self._hits[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= max_requests:
                return False
            q.append(now)
            return True

    def consume_daily_quota(self, namespace: str, user_id: str, limit: int) -> tuple[bool, int]:
        """Atomically increment per-user daily counter and return (allowed, current_count)."""
        if limit <= 0:
            return False, 0
        now = datetime.now(UTC)
        day_key = now.strftime("%Y%m%d")
        full_key = f"quota:{namespace}:{user_id}:{day_key}"

        tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        ttl = max(60, int((tomorrow - now).total_seconds()))

        if self._redis is not None:
            try:
                pipe = self._redis.pipeline()
                pipe.incr(full_key)
                pipe.expire(full_key, ttl)
                count, _ = pipe.execute()
                cnt = int(count)
                return cnt <= limit, cnt
            except Exception:
                pass

        with self._lock:
            cnt = self._daily_counts.get(full_key, 0) + 1
            self._daily_counts[full_key] = cnt
            return cnt <= limit, cnt

    def set_ttl(self, key: str, value: Any, ttl_seconds: int) -> None:
        if self._redis is not None:
            try:
                self._redis.setex(f"kv:{key}", ttl_seconds, str(value))
                return
            except Exception:
                pass
        with self._lock:
            self._kv[key] = (time.monotonic() + ttl_seconds, value)

    def get_ttl(self, key: str) -> Any | None:
        if self._redis is not None:
            try:
                return self._redis.get(f"kv:{key}")
            except Exception:
                pass
        with self._lock:
            item = self._kv.get(key)
            if item is None:
                return None
            exp, val = item
            if time.monotonic() > exp:
                del self._kv[key]
                return None
            return val

    def set_json(self, key: str, value: Any, ttl_seconds: int) -> None:
        serialized = json.dumps(value, ensure_ascii=False)
        self.set_ttl(key, serialized, ttl_seconds)

    def get_json(self, key: str) -> Any | None:
        raw = self.get_ttl(key)
        if raw is None:
            return None
        if isinstance(raw, (dict, list)):
            return raw
        try:
            return json.loads(str(raw))
        except Exception:
            return None

    def publish_sync(self, channel: str, payload: dict[str, Any]) -> bool:
        """Publish JSON message over Redis Pub/Sub when Redis is connected."""
        if self._redis is None:
            return False
        try:
            self._redis.publish(channel, json.dumps(payload, ensure_ascii=False))
            return True
        except Exception:
            return False

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()
            self._kv.clear()
            self._daily_counts.clear()


shared_cache_store = CacheAndRateStore(get_settings().redis_url)
