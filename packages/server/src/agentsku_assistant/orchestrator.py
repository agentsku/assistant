"""The chat use case: one shopper message in, one ordered stream of typed events out.

Tools emit UI events (status, cards, advice) while the agent runtime yields reply text; both feed
one queue so the widget receives them in the order they happen. Hooks run before the turn (and
may answer it themselves), after each tool call, and after the turn once `done` has been sent; a
client that disconnects before reading `done` skips `after_turn`.

A turn on an existing thread holds it while it runs, so a second message on the same thread (another
tab, a retry racing the first answer) can't interleave with it and overwrite its history: the second
gets a retryable `thread_busy` error instead.
"""

import asyncio
import logging
import secrets
from collections.abc import AsyncGenerator
from contextlib import aclosing
from dataclasses import dataclass, field
from datetime import timedelta

from .domain import keys
from .domain.models import MerchantConfig, ShownProduct, StoreCapabilities, Thread, Turn
from .domain.policies import detect_locale
from .domain.prompts import instructions, shown_products, viewing
from .domain.suggestions import suggestions
from .hooks import Hooks, TurnEnd, TurnStart
from .middleware.tool_chain import guard_emit, hook_layer, tool_layers, wrap
from .ports import AgentRuntime, RunInfo, ThreadStore, TurnLimitExceeded, Usage
from .schemas import (
    ChatRequest,
    DoneEvent,
    ErrorEvent,
    ProductCardsEvent,
    TextDeltaEvent,
    WireModel,
)
from .tools.context import Ports, TurnContext
from .tools.registry import ToolRegistry

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ChatService:
    """Runs conversation turns for any tenant."""

    runtime: AgentRuntime
    registry: ToolRegistry
    ports: Ports
    threads: ThreadStore
    hooks: Hooks = field(default_factory=Hooks)
    max_history_turns: int = 20
    thread_hold: timedelta = keys.THREAD_LOCK_TTL
    """The longest a turn holds its thread; past it, a stuck turn no longer blocks the thread."""

    async def stream(
        self, merchant: MerchantConfig, request: ChatRequest, request_id: str | None = None
    ) -> AsyncGenerator[WireModel]:
        """Answer `request` for `merchant`, yielding events until `done`. `request_id`
        correlates the turn's logs and traces (a fresh one when omitted)."""
        tenant, thread_id = merchant.publishable_key, request.thread_id
        busy, token = await self._claim(tenant, thread_id)
        if busy:
            assert thread_id is not None  # noqa: S101
            yield ErrorEvent(
                code="thread_busy",
                message="Your previous message is still being answered. Try again in a moment.",
                retryable=True,
            )
            yield DoneEvent(thread_id=thread_id)
            return
        try:
            async with aclosing(self._turn(merchant, request, request_id)) as events:
                async for event in events:
                    yield event
        finally:
            if thread_id is not None and token is not None:
                await self._release(tenant, thread_id, token)

    async def _turn(
        self, merchant: MerchantConfig, request: ChatRequest, request_id: str | None
    ) -> AsyncGenerator[WireModel]:
        """One turn, with its thread already held."""
        thread = await self._thread(merchant, request.thread_id)
        run = RunInfo(
            tenant=merchant.publishable_key,
            store=merchant.store_domain,
            thread_id=thread.id,
            request_id=request_id or secrets.token_hex(8),
        )
        locale = detect_locale(request.message, request.locale, merchant.default_locale)
        queue: asyncio.Queue[WireModel | None] = asyncio.Queue()
        usage = Usage()
        capabilities = await self._capabilities(merchant.store_domain)
        start = TurnStart(
            merchant=merchant,
            thread=thread,
            message=request.message,
            locale=locale,
            capabilities=capabilities,
        )
        await self.hooks.before_turn(start)
        memory = [
            line
            for line in (
                viewing(request.page, merchant),
                shown_products(thread.shown, merchant.store_domain),
            )
            if line
        ]

        showed_products = False

        def send(event: WireModel) -> None:
            """Queue a tool's event, remembering the products it shows for later turns."""
            nonlocal showed_products
            if isinstance(event, ProductCardsEvent):
                showed_products = showed_products or bool(event.items)
                thread.remember(
                    ShownProduct(id=p.id, store=p.store_domain, title=p.title) for p in event.items
                )
            queue.put_nowait(event)

        ctx = TurnContext(
            merchant=merchant,
            capabilities=capabilities,
            thread=thread,
            locale=locale,
            ports=self.ports,
            emit=guard_emit(send),
            consent_query=thread.pending_connected_search,
        )
        thread.pending_connected_search = None
        specs = self.registry.bind(ctx) if start.reply is None else []
        tools = wrap(
            specs,
            tool_layers(ctx.emit, usage, outer=[hook_layer(self.hooks, merchant, thread.id)]),
        )
        reply: list[str] = []
        failed: list[ErrorEvent] = []

        async def produce() -> None:
            try:
                if start.reply is not None:
                    reply.append(start.reply)
                    queue.put_nowait(TextDeltaEvent(delta=start.reply))
                    return
                async for delta in self.runtime.stream(
                    instructions=instructions(
                        merchant,
                        locale,
                        {t.name: t.instructions for t in tools},
                        [*memory, *start.context],
                    ),
                    history=thread.window(self.max_history_turns),
                    message=request.message,
                    tools=tools,
                    usage=usage,
                    run=run,
                ):
                    reply.append(delta)
                    queue.put_nowait(TextDeltaEvent(delta=delta))
            except TurnLimitExceeded as exc:
                log.warning("turn %s for tenant %s stopped: %s", run.request_id, run.tenant, exc)
                failed.append(
                    ErrorEvent(
                        code="turn_limit",
                        message="That took too long to answer. Try a shorter or simpler question.",
                        retryable=exc.retryable,
                    )
                )
            except Exception:
                log.exception("agent run failed for tenant %s", merchant.publishable_key)
                failed.append(
                    ErrorEvent(
                        code="agent_failed",
                        message="The assistant couldn't answer just now.",
                        retryable=True,
                    )
                )
            finally:
                queue.put_nowait(None)

        task = asyncio.create_task(produce())
        try:
            while (item := await queue.get()) is not None:
                yield item
            await task
            if failed:
                # The shopper never saw this turn's answer, so an open consent question stays open.
                if thread.pending_connected_search is None:
                    thread.pending_connected_search = ctx.consent_query
                yield failed[0]
            else:
                thread.turns.append(Turn(role="user", content=request.message))
                thread.turns.append(Turn(role="assistant", content="".join(reply)))
            thread.turns = thread.window(self.max_history_turns)
            await self._save(thread)
            yield DoneEvent(
                thread_id=thread.id,
                turn_id=run.request_id,
                suggestions=suggestions(
                    showed_products=showed_products,
                    more_results=thread.more is not None,
                    tools={t.name for t in tools},
                    failed=bool(failed),
                ),
                usage={
                    "inputTokens": usage.input_tokens,
                    "outputTokens": usage.output_tokens,
                    "requests": usage.requests,
                    "toolCalls": usage.tool_calls,
                },
            )
            await self.hooks.after_turn(
                TurnEnd(
                    merchant=merchant,
                    thread_id=thread.id,
                    message=request.message,
                    reply="".join(reply),
                    failed=bool(failed),
                    usage=usage,
                )
            )
        finally:
            if not task.done():
                task.cancel()

    async def _claim(self, tenant: str, thread_id: str | None) -> tuple[bool, str | None]:
        """Whether another turn holds `thread_id`, and this turn's token when it now holds it.
        A new thread needs no hold (nobody else knows its id), and a failing thread store
        degrades to an unheld turn rather than refusing the shopper."""
        if thread_id is None:
            return False, None
        try:
            token = await self.threads.claim(tenant, thread_id, self.thread_hold)
        except Exception:
            log.exception("thread store unavailable; answering without holding the thread")
            return False, None
        return token is None, token

    async def _release(self, tenant: str, thread_id: str, token: str) -> None:
        """Let go of the thread; on failure, the hold lapses after `thread_hold`."""
        try:
            await self.threads.release(tenant, thread_id, token)
        except Exception:
            log.exception(
                "thread store unavailable; thread %s stays held until it lapses", thread_id
            )

    async def _thread(self, merchant: MerchantConfig, thread_id: str | None) -> Thread:
        """The tenant's thread `thread_id`, or a fresh one when absent, expired, foreign or
        unreadable (the thread store is down: the turn runs without history)."""
        if thread_id:
            try:
                found = await self.threads.load(merchant.publishable_key, thread_id)
            except Exception:
                log.exception("thread store unavailable; answering without history")
                found = None
            if found is not None and found.tenant == merchant.publishable_key:
                return found
        return Thread(id=thread_id or secrets.token_urlsafe(16), tenant=merchant.publishable_key)

    async def _save(self, thread: Thread) -> None:
        """Persist `thread`; a failing store loses the history, never the reply already sent."""
        try:
            await self.threads.save(thread, keys.THREAD_TTL)
        except Exception:
            log.exception("thread store unavailable; thread %s not saved", thread.id)

    async def _capabilities(self, store: str) -> StoreCapabilities:
        """The store's capabilities; none when discovery fails, so support still works."""
        try:
            return await self.ports.catalog.capabilities(store)
        except Exception:
            log.exception("UCP discovery failed for %s", store)
            return StoreCapabilities()
