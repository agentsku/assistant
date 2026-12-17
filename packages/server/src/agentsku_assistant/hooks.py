"""Lifecycle hooks: extension points around a turn, each tool call, and checkout.

Hooks are for cross-cutting behavior that isn't a tool: analytics, CRM logging, adding per-turn
context (a loyalty tier), or answering a message without the model (a blocked topic). They see
the tenant and decide for themselves whether to act for it.

A hook never breaks a turn: each call is bounded by a timeout, and an exception or timeout is
logged and skipped. `before_turn` hooks run one after another in registration order, since each
may add context or answer; the observing hooks (`after_tool`, `after_turn`, `on_checkout`) run
concurrently, so the slowest one, not their sum, bounds the wait. `after_turn` runs once the
`done` event has been sent, so it never delays the shopper.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any

from .domain.models import MerchantConfig, StoreCapabilities, Thread
from .ports import CheckoutTarget, Usage

log = logging.getLogger(__name__)


@dataclass(slots=True)
class TurnStart:
    """A turn about to run. Hooks may add lines to the system prompt with `add_context`, or
    answer the shopper themselves with `answer`, in which case the model isn't called.
    """

    merchant: MerchantConfig
    thread: Thread
    message: str
    locale: str
    capabilities: StoreCapabilities
    context: list[str] = field(default_factory=list)
    reply: str | None = None

    def add_context(self, line: str) -> None:
        """Add `line` to this turn's system prompt, after the tool rules."""
        self.context.append(line)

    def answer(self, text: str) -> None:
        """Reply with `text` and skip the model for this turn."""
        self.reply = text


@dataclass(frozen=True, slots=True)
class ToolCall:
    """One finished tool call, as the model will see its result."""

    merchant: MerchantConfig
    thread_id: str
    name: str
    args: dict[str, Any]
    result: Any
    elapsed_ms: float

    @property
    def failed(self) -> bool:
        """True when the tool chain turned the call into an error result."""
        return isinstance(self.result, dict) and "error" in self.result


@dataclass(frozen=True, slots=True)
class TurnEnd:
    """A finished turn."""

    merchant: MerchantConfig
    thread_id: str
    message: str
    reply: str
    failed: bool
    usage: Usage


@dataclass(frozen=True, slots=True)
class CheckoutDone:
    """A checkout handoff, successful (`url` set) or not."""

    merchant: MerchantConfig
    target: CheckoutTarget
    strategy: str | None
    url: str | None

    @property
    def failed(self) -> bool:
        """True when no strategy produced a checkout URL."""
        return self.url is None


class Hook:
    """Base class for hooks: every method is a no-op, so a hook overrides only what it needs."""

    name: str = "hook"

    async def before_turn(self, turn: TurnStart) -> None:
        """Called before tools are bound and the model runs."""

    async def after_tool(self, call: ToolCall) -> None:
        """Called after each tool call, with the result the model receives."""

    async def after_turn(self, turn: TurnEnd) -> None:
        """Called after the reply is complete and the thread is saved."""

    async def on_checkout(self, checkout: CheckoutDone) -> None:
        """Called after each checkout handoff attempt."""


class Hooks:
    """The registered hooks, dispatched in order with failures isolated."""

    def __init__(self, hooks: Iterable[Hook] = (), *, timeout_seconds: float = 2.0) -> None:
        """Dispatch to `hooks`, giving each call at most `timeout_seconds`."""
        self._hooks: list[Hook] = list(hooks)
        self._timeout = timeout_seconds

    def add(self, hook: Hook) -> None:
        """Register `hook` after the others."""
        self._hooks.append(hook)

    def __len__(self) -> int:
        """The number of registered hooks."""
        return len(self._hooks)

    def __iter__(self) -> Iterator[Hook]:
        """The registered hooks, in order."""
        return iter(self._hooks)

    async def before_turn(self, turn: TurnStart) -> None:
        """Run every hook's `before_turn`, in order."""
        for hook in self._hooks:
            await self._run(hook, "before_turn", hook.before_turn(turn))

    async def after_tool(self, call: ToolCall) -> None:
        """Run every hook's `after_tool`, concurrently."""
        await self._all("after_tool", lambda h: h.after_tool(call))

    async def after_turn(self, turn: TurnEnd) -> None:
        """Run every hook's `after_turn`, concurrently."""
        await self._all("after_turn", lambda h: h.after_turn(turn))

    async def on_checkout(self, checkout: CheckoutDone) -> None:
        """Run every hook's `on_checkout`, concurrently."""
        await self._all("on_checkout", lambda h: h.on_checkout(checkout))

    async def _all(self, event: str, call: Callable[[Hook], Awaitable[None]]) -> None:
        """`call` for every hook at once."""
        if self._hooks:
            await asyncio.gather(*(self._run(h, event, call(h)) for h in self._hooks))

    async def _run(self, hook: Hook, event: str, call: Awaitable[None]) -> None:
        """Await `call`, logging and swallowing a failure or a timeout."""
        try:
            async with asyncio.timeout(self._timeout):
                await call
        except TimeoutError:
            log.warning("hook %s %s timed out", hook.name, event)
        except Exception:
            log.exception("hook %s %s failed", hook.name, event)
