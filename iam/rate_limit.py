from __future__ import annotations

import time
from collections import defaultdict
from fastapi import HTTPException
from iam.config import get_iam_settings

try:
    import redis.asyncio as aioredis
except ImportError:  # pragma: no cover
    aioredis = None


class RateLimiter:
    """Redis-backed distributed rate limiter with in-memory fallback for local/test."""

    def __init__(self) -> None:
        self._local: dict[str, list[float]] = defaultdict(list)
        self._redis = None

    async def _get_redis(self):
        if aioredis is None:
            return None
        if self._redis is None:
            s = get_iam_settings()
            try:
                self._redis = aioredis.from_url(
                    s.redis_url,
                    encoding="utf-8",
                    decode_responses=True,
                    socket_connect_timeout=0.5,
                    socket_timeout=0.5,
                )
            except Exception:
                return None
        return self._redis

    async def check(self, key: str, limit: int, window_seconds: int) -> None:
        s = get_iam_settings()
        r = await self._get_redis()
        if r is not None:
            try:
                pipe = r.pipeline()
                pipe.incr(key)
                pipe.expire(key, window_seconds, nx=True)
                count, _ = await pipe.execute()
                if int(count) > limit:
                    raise HTTPException(
                        status_code=429,
                        detail="Rate limit exceeded. Please retry later.",
                        headers={"Retry-After": str(window_seconds)},
                    )
                return
            except HTTPException:
                raise
            except Exception:
                if s.environment == "production":
                    raise HTTPException(
                        status_code=503,
                        detail="Security rate-limiting service unavailable",
                    ) from None

        # Local in-memory sliding window (non-production or test)
        now = time.monotonic()
        cutoff = now - window_seconds
        bucket = [t for t in self._local[key] if t > cutoff]
        if len(bucket) >= limit:
            self._local[key] = bucket
            raise HTTPException(
                status_code=429,
                detail="Rate limit exceeded. Please retry later.",
                headers={"Retry-After": str(window_seconds)},
            )
        bucket.append(now)
        self._local[key] = bucket

    def reset_local(self) -> None:
        self._local.clear()


rate_limiter = RateLimiter()
