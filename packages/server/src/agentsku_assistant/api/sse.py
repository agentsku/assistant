"""Streaming a turn as Server-Sent Events, with heartbeats through slow tools."""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator

HEARTBEAT = b": ping\n\n"
"""An SSE comment. Clients ignore it; proxies (Cloudflare cuts idle responses after ~100 s) see
bytes flowing while a slow tool such as grounded research runs."""


async def with_heartbeat[T](source: AsyncIterator[T], interval: float) -> AsyncGenerator[T | None]:
    """Items from `source`, with None whenever `interval` seconds pass without one.

    The pending read runs as a task that is awaited, never cancelled, on a heartbeat, so the
    source generator is not interrupted mid-step; it is closed if the consumer stops early.
    """
    iterator = aiter(source)
    pending: asyncio.Task[T] | None = None
    try:
        while True:
            pending = pending or asyncio.ensure_future(anext(iterator))
            done, _ = await asyncio.wait({pending}, timeout=interval)
            if not done:
                yield None
                continue
            try:
                item = pending.result()
            except StopAsyncIteration:
                pending = None
                return
            pending = None
            yield item
    finally:
        if pending is not None:
            pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)
        closer = getattr(iterator, "aclose", None)
        if closer is not None:
            await closer()
