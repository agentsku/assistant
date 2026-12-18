"""One turn's event stream: tool events and reply text, in the order they happen.

Tools emit UI events (status, cards, advice) while the agent runtime yields reply text; both feed
one queue, so the widget receives them in order. The stream also records what the turn produced:
its reply, whether it showed products, and the error the shopper sees when it failed.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from typing import Self

from ..domain.models import ShownProduct, Thread
from ..ports import TurnLimitExceeded
from ..schemas import ErrorEvent, ProductCardsEvent, TextDeltaEvent, WireModel

log = logging.getLogger(__name__)

type Producer = Callable[[], AsyncIterator[str]]
"""Starts the turn's reply text, delta by delta."""


class TurnStream:
    """Merges one turn's tool events and reply text; use with `async with` so the producer is
    cancelled if the consumer stops early."""

    def __init__(self, thread: Thread, label: str) -> None:
        """A stream for a turn on `thread`; `label` identifies it in logs (never shopper text)."""
        self._thread = thread
        self._label = label
        self._queue: asyncio.Queue[WireModel | None] = asyncio.Queue()
        self._task: asyncio.Task[None] | None = None
        self._reply: list[str] = []
        self.showed_products = False
        self.error: ErrorEvent | None = None

    @property
    def reply(self) -> str:
        """The reply text so far."""
        return "".join(self._reply)

    def send(self, event: WireModel) -> None:
        """Queue a tool's event, remembering the products it shows for later turns."""
        if isinstance(event, ProductCardsEvent):
            self.showed_products = self.showed_products or bool(event.items)
            self._thread.remember(
                ShownProduct(id=p.id, store=p.store_domain, title=p.title) for p in event.items
            )
        self._queue.put_nowait(event)

    def say(self, text: str) -> None:
        """Add reply text."""
        self._reply.append(text)
        self._queue.put_nowait(TextDeltaEvent(delta=text))

    async def run(self, producer: Producer) -> AsyncIterator[WireModel]:
        """Run `producer` in the background, yielding every event until it ends."""
        self._task = asyncio.create_task(self._produce(producer))
        while (item := await self._queue.get()) is not None:
            yield item
        await self._task

    async def _produce(self, producer: Producer) -> None:
        """Feed the producer's text into the stream; a failure becomes `error`."""
        try:
            async for delta in producer():
                self.say(delta)
        except TurnLimitExceeded as exc:
            log.warning("turn %s stopped: %s", self._label, exc)
            self.error = ErrorEvent(
                code="turn_limit",
                message="That took too long to answer. Try a shorter or simpler question.",
                retryable=exc.retryable,
            )
        except Exception:
            log.exception("agent run failed for turn %s", self._label)
            self.error = ErrorEvent(
                code="agent_failed",
                message="The assistant couldn't answer just now.",
                retryable=True,
            )
        finally:
            self._queue.put_nowait(None)

    async def __aenter__(self) -> Self:
        """Enter the stream."""
        return self

    async def __aexit__(self, *_exc: object) -> None:
        """Cancel the producer if it is still running."""
        if self._task is not None and not self._task.done():
            self._task.cancel()
