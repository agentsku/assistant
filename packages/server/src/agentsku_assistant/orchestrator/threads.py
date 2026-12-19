"""Thread persistence for turns: holds, loads and saves that degrade instead of failing.

A turn on an existing thread holds it while it runs, so a second message on the same thread
(another tab, a retry racing the first answer) can't interleave with it and overwrite its
history. A failing thread store never refuses the shopper: the turn runs unheld, without history,
or unsaved.
"""

import logging
import secrets
from dataclasses import dataclass
from datetime import timedelta

from ..domain import keys
from ..domain.models import Thread
from ..ports import ThreadStore

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ThreadKeeper:
    """A tenant-scoped view of the thread store for running turns."""

    threads: ThreadStore
    hold: timedelta = keys.THREAD_LOCK_TTL
    """The longest a turn holds its thread; past it, a stuck turn no longer blocks the thread."""

    async def claim(self, tenant: str, thread_id: str | None) -> tuple[bool, str | None]:
        """Whether another turn holds `thread_id`, and this turn's token when it now holds it.
        A new thread needs no hold (nobody else knows its id)."""
        if thread_id is None:
            return False, None
        try:
            token = await self.threads.claim(tenant, thread_id, self.hold)
        except Exception:
            log.exception("thread store unavailable; answering without holding the thread")
            return False, None
        return token is None, token

    async def release(self, tenant: str, thread_id: str, token: str) -> None:
        """Let go of the thread; on failure, the hold lapses after `hold`."""
        try:
            await self.threads.release(tenant, thread_id, token)
        except Exception:
            log.exception(
                "thread store unavailable; thread %s stays held until it lapses", thread_id
            )

    async def load(self, tenant: str, thread_id: str | None) -> Thread:
        """The tenant's thread `thread_id`, or a fresh one when absent, expired, foreign or
        unreadable."""
        if thread_id:
            try:
                found = await self.threads.load(tenant, thread_id)
            except Exception:
                log.exception("thread store unavailable; answering without history")
                found = None
            if found is not None and found.tenant == tenant:
                return found
        return Thread(id=thread_id or secrets.token_urlsafe(16), tenant=tenant)

    async def save(self, thread: Thread) -> None:
        """Persist `thread`; a failing store loses the history, never the reply already sent."""
        try:
            await self.threads.save(thread, keys.THREAD_TTL)
        except Exception:
            log.exception("thread store unavailable; thread %s not saved", thread.id)
