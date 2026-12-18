"""Redis 8 adapters: the JSON cache, conversation threads and the sliding-window rate limiter.

Redis is the only stateful store in v1, so API containers stay stateless and scale out freely.
"""

import json
import logging
import secrets
import time
from datetime import timedelta
from typing import Any

from pydantic import ValidationError
from redis.asyncio import Redis
from redis.exceptions import RedisError, WatchError

from ..domain import keys
from ..domain.models import Feedback, Thread
from ..ports import FeedbackSummary

log = logging.getLogger(__name__)


class RedisCache:
    """CachePort on Redis strings holding JSON. Redis errors are cache misses and skipped
    writes: a cache outage makes turns slower, never failed."""

    def __init__(self, redis: Redis) -> None:
        """Use `redis`."""
        self._redis = redis

    async def get(self, key: str) -> Any | None:
        """The JSON value at `key`, or None when missing, unreadable or Redis is down."""
        try:
            raw = await self._redis.get(key)
        except RedisError:
            log.warning("cache read failed for %s", key, exc_info=True)
            return None
        if raw is None:
            return None
        try:
            return json.loads(raw)
        except ValueError:
            return None

    async def set(self, key: str, value: Any, ttl: timedelta) -> None:
        """Store `value` as JSON for `ttl`; skipped when Redis is down."""
        try:
            await self._redis.set(key, json.dumps(value, separators=(",", ":")), px=_ms(ttl))
        except RedisError:
            log.warning("cache write failed for %s", key, exc_info=True)


class RedisThreadStore:
    """ThreadStore on Redis: one JSON document per thread, expiring after inactivity."""

    def __init__(self, redis: Redis) -> None:
        """Use `redis`."""
        self._redis = redis

    async def load(self, tenant: str, thread_id: str) -> Thread | None:
        """The thread, or None when unknown, expired or corrupt."""
        raw = await self._redis.get(keys.thread(tenant, thread_id))
        if raw is None:
            return None
        try:
            return Thread.model_validate_json(raw)
        except ValidationError:
            return None

    async def save(self, thread: Thread, ttl: timedelta) -> None:
        """Store `thread`, resetting its expiry."""
        await self._redis.set(
            keys.thread(thread.tenant, thread.id), thread.model_dump_json(), px=_ms(ttl)
        )

    async def claim(self, tenant: str, thread_id: str, ttl: timedelta) -> str | None:
        """Hold the thread with SET NX, so one replica's turn excludes every other's."""
        token = secrets.token_hex(16)
        held = await self._redis.set(
            keys.thread_lock(tenant, thread_id), token, nx=True, px=_ms(ttl)
        )
        return token if held else None

    async def release(self, tenant: str, thread_id: str, token: str) -> None:
        """Delete the hold only while `token` owns it, in a WATCH transaction: a hold that lapsed
        and was taken by another turn stays with that turn."""
        key = keys.thread_lock(tenant, thread_id)
        async with self._redis.pipeline(transaction=True) as pipe:
            try:
                await pipe.watch(key)
                if await pipe.get(key) != token:
                    return
                pipe.multi()
                pipe.delete(key)
                await pipe.execute()
            except WatchError:
                return


class RedisFeedbackStore:
    """FeedbackStore on Redis: one hash per tenant from "thread:turn" to the rating as JSON, kept
    for FEEDBACK_TTL after the tenant's latest rating. Only ids and ratings are stored."""

    def __init__(self, redis: Redis) -> None:
        """Use `redis`."""
        self._redis = redis

    async def record(self, tenant: str, feedback: Feedback) -> None:
        """Keep `feedback`, replacing an earlier rating of the same reply."""
        key = keys.feedback(tenant)
        async with self._redis.pipeline(transaction=True) as pipe:
            pipe.hset(key, f"{feedback.thread_id}:{feedback.turn_id}", feedback.model_dump_json())
            pipe.pexpire(key, _ms(keys.FEEDBACK_TTL))
            await pipe.execute()

    async def summary(self, tenant: str, limit: int = 100) -> FeedbackSummary:
        """The counts of up and down ratings and the latest `limit`, newest first."""
        raw = await self._redis.hgetall(keys.feedback(tenant))
        entries: list[Feedback] = []
        for value in raw.values():
            try:
                entries.append(Feedback.model_validate_json(value))
            except ValidationError:
                continue
        entries.sort(key=lambda f: f.at, reverse=True)
        up = sum(1 for f in entries if f.rating == "up")
        return FeedbackSummary(up=up, down=len(entries) - up, recent=entries[:limit])


class RedisRateLimiter:
    """A sliding-window limiter on a sorted set of hit timestamps, one set per key.

    The trim, add, count and expiry run in one MULTI transaction, so concurrent replicas count
    every hit; a request over the limit still counts, which keeps hammering clients locked out.
    """

    def __init__(self, redis: Redis) -> None:
        """Use `redis`."""
        self._redis = redis

    async def allow(self, key: str, limit: int, window: timedelta) -> bool:
        """Record a hit; False when more than `limit` hits fall within `window`."""
        now = time.time()
        member = f"{now:.6f}:{secrets.token_hex(4)}"
        async with self._redis.pipeline(transaction=True) as pipe:
            pipe.zremrangebyscore(key, 0, now - window.total_seconds())
            pipe.zadd(key, {member: now})
            pipe.zcard(key)
            pipe.pexpire(key, _ms(window))
            _, _, count, _ = await pipe.execute()
        return int(count) <= limit


def _ms(ttl: timedelta) -> int:
    """`ttl` in whole milliseconds, at least 1."""
    return max(1, int(ttl.total_seconds() * 1000))
