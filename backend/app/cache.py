import hashlib
import json
import threading
import time
from collections import deque
from typing import Any

try:
    import redis
except ImportError:  # pragma: no cover - optional fallback safety
    redis = None  # type: ignore[assignment]


class CacheService:
    """Redis-backed cache, sliding-window rate limiter, and idempotency store.

    Automatically falls back to an in-process thread-safe store when REDIS_URL
    is unset or unreachable so local dev and CI run with zero extra services.
    """

    def __init__(self, redis_url: str = "") -> None:
        self._lock = threading.Lock()
        self._kv: dict[str, tuple[float, str]] = {}
        self._windows: dict[str, deque[float]] = {}
        self._redis: Any | None = None
        self.backend_name = "memory"

        cleaned = (redis_url or "").strip()
        if cleaned and redis is not None:
            try:
                client = redis.from_url(
                    cleaned,
                    decode_responses=True,
                    socket_connect_timeout=2,
                    socket_timeout=2,
                )
                client.ping()
                self._redis = client
                self.backend_name = "redis"
            except Exception:
                self._redis = None
                self.backend_name = "memory"

    @staticmethod
    def hash_key(prefix: str, raw: str) -> str:
        digest = hashlib.sha256(raw.strip().lower().encode("utf-8")).hexdigest()[:24]
        return f"kairos:{prefix}:{digest}"

    def ping_status(self) -> str:
        if self._redis is None:
            return "memory"
        try:
            self._redis.ping()
            return "redis"
        except Exception:
            return "memory (redis unreachable)"

    def get_json(self, key: str) -> Any | None:
        if self._redis is not None:
            try:
                raw = self._redis.get(key)
                return json.loads(raw) if raw is not None else None
            except Exception:
                pass

        now = time.monotonic()
        with self._lock:
            entry = self._kv.get(key)
            if entry is None:
                return None
            expires_at, raw = entry
            if now >= expires_at:
                self._kv.pop(key, None)
                return None
            return json.loads(raw)

    def set_json(self, key: str, value: Any, ttl_seconds: int) -> None:
        serialized = json.dumps(value)
        if self._redis is not None:
            try:
                self._redis.setex(key, ttl_seconds, serialized)
                return
            except Exception:
                pass

        with self._lock:
            # Keep memory store bounded on long-lived free instances.
            if len(self._kv) > 500:
                now = time.monotonic()
                expired = [k for k, (exp, _) in self._kv.items() if now >= exp]
                for k in expired:
                    self._kv.pop(k, None)
            self._kv[key] = (time.monotonic() + ttl_seconds, serialized)

    def check_rate_limit(self, bucket: str, limit: int, window_seconds: int = 60) -> tuple[bool, int]:
        """Sliding-window rate limiter. Returns (allowed, retry_after_seconds)."""
        if limit <= 0:
            return True, 0

        now_wall = time.time()
        key = f"kairos:rl:{bucket}"

        if self._redis is not None:
            try:
                pipe = self._redis.pipeline()
                cutoff = now_wall - window_seconds
                member = f"{now_wall:.6f}"
                pipe.zremrangebyscore(key, 0, cutoff)
                pipe.zcard(key)
                _, current_count = pipe.execute()
                if current_count >= limit:
                    oldest = self._redis.zrange(key, 0, 0, withscores=True)
                    retry_after = (
                        max(1, int(window_seconds - (now_wall - oldest[0][1])))
                        if oldest
                        else window_seconds
                    )
                    return False, retry_after
                pipe2 = self._redis.pipeline()
                pipe2.zadd(key, {member: now_wall})
                pipe2.expire(key, window_seconds + 5)
                pipe2.execute()
                return True, 0
            except Exception:
                pass

        now_mono = time.monotonic()
        with self._lock:
            q = self._windows.setdefault(key, deque())
            cutoff = now_mono - window_seconds
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= limit:
                retry_after = max(1, int(window_seconds - (now_mono - q[0])))
                return False, retry_after
            q.append(now_mono)
            return True, 0

    def reset_memory(self) -> None:
        with self._lock:
            self._kv.clear()
            self._windows.clear()


_cache_instance: CacheService | None = None


def get_cache() -> CacheService:
    global _cache_instance
    if _cache_instance is None:
        from app.config import get_settings

        settings = get_settings()
        _cache_instance = CacheService(settings.redis_url)
    return _cache_instance
