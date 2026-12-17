"""The chat use case: one shopper message in, one ordered stream of typed events out.

Tools emit UI events (status, cards, advice) while the agent runtime yields reply text; both feed
one queue so the widget receives them in the order they happen. Hooks run before the turn (and
may answer it themselves), after each tool call, and after the turn once `done` has been sent; a
client that disconnects before reading `done` skips `after_turn`.
"""

import asyncio
import logging
import secrets
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

from .domain import keys
from .domain.models import MerchantConfig, StoreCapabilities, Thread, Turn
from .domain.policies import detect_locale
from .domain.prompts import instructions
from .hooks import Hooks, TurnEnd, TurnStart
from .middleware.tool_chain import guard_emit, hook_layer, tool_layers, wrap
from .ports import AgentRuntime, RunInfo, ThreadStore, TurnLimitExceeded, Usage
from .schemas import ChatRequest, DoneEvent, ErrorEvent, TextDeltaEvent, WireModel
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

    async def stream(
        self, merchant: MerchantConfig, request: ChatRequest, request_id: str | None = None
    ) -> AsyncIterator[WireModel]:
        """Answer `request` for `merchant`, yielding events until `done`. `request_id`
        correlates the turn's logs and traces (a fresh one when omitted)."""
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
        ctx = TurnContext(
            merchant=merchant,
            capabilities=capabilities,
            thread=thread,
            locale=locale,
            ports=self.ports,
            emit=guard_emit(queue.put_nowait),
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
                        merchant, locale, {t.name: t.instructions for t in tools}, start.context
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
                yield failed[0]
            else:
                thread.turns.append(Turn(role="user", content=request.message))
                thread.turns.append(Turn(role="assistant", content="".join(reply)))
            thread.turns = thread.window(self.max_history_turns)
            await self._save(thread)
            yield DoneEvent(
                thread_id=thread.id,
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
