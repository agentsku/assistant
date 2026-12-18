"""The chat use case: hold the thread, prepare the turn, stream it, save it.

Hooks run before the turn (and may answer it themselves), after each tool call, and after the
turn once `done` has been sent; a client that disconnects before reading `done` skips
`after_turn`. A second message on a held thread gets a retryable `thread_busy` error.
"""

import logging
import secrets
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import aclosing
from dataclasses import dataclass, field
from datetime import timedelta

from ..domain import keys
from ..domain.models import MerchantConfig, StoreCapabilities, Thread, Turn
from ..domain.policies import detect_locale
from ..domain.prompts import instructions, shown_products, viewing
from ..domain.suggestions import suggestions
from ..hooks import Hooks, TurnEnd, TurnStart
from ..middleware.tool_chain import guard_emit, hook_layer, tool_layers, wrap
from ..ports import AgentRuntime, RunInfo, ThreadStore, ToolSpec, Usage
from ..schemas import ChatRequest, DoneEvent, ErrorEvent, WireModel
from ..tools.context import Ports, TurnContext
from ..tools.registry import ToolRegistry
from .stream import TurnStream
from .threads import ThreadKeeper

log = logging.getLogger(__name__)

THREAD_BUSY = ErrorEvent(
    code="thread_busy",
    message="Your previous message is still being answered. Try again in a moment.",
    retryable=True,
)


@dataclass(slots=True)
class _Turn:
    """What one turn works with, prepared before it runs."""

    merchant: MerchantConfig
    request: ChatRequest
    thread: Thread
    run: RunInfo
    start: TurnStart
    ctx: TurnContext
    tools: list[ToolSpec]
    usage: Usage
    stream: TurnStream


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

    @property
    def _keeper(self) -> ThreadKeeper:
        return ThreadKeeper(self.threads, self.thread_hold)

    async def stream(
        self, merchant: MerchantConfig, request: ChatRequest, request_id: str | None = None
    ) -> AsyncGenerator[WireModel]:
        """Answer `request` for `merchant`, yielding events until `done`. `request_id`
        correlates the turn's logs and traces (a fresh one when omitted)."""
        keeper = self._keeper
        tenant, thread_id = merchant.publishable_key, request.thread_id
        busy, token = await keeper.claim(tenant, thread_id)
        if busy and thread_id is not None:
            yield THREAD_BUSY
            yield DoneEvent(thread_id=thread_id)
            return
        try:
            turn = await self._prepare(merchant, request, request_id or secrets.token_hex(8))
            async with aclosing(self._run(turn)) as events:
                async for event in events:
                    yield event
        finally:
            if thread_id is not None and token is not None:
                await keeper.release(tenant, thread_id, token)

    async def _prepare(
        self, merchant: MerchantConfig, request: ChatRequest, request_id: str
    ) -> _Turn:
        """Load the thread, run `before_turn` hooks and bind the tools the turn may use."""
        thread = await self._keeper.load(merchant.publishable_key, request.thread_id)
        run = RunInfo(
            tenant=merchant.publishable_key,
            store=merchant.store_domain,
            thread_id=thread.id,
            request_id=request_id,
        )
        locale = detect_locale(request.message, request.locale, merchant.default_locale)
        capabilities = await self._capabilities(merchant.store_domain)
        start = TurnStart(
            merchant=merchant,
            thread=thread,
            message=request.message,
            locale=locale,
            capabilities=capabilities,
        )
        await self.hooks.before_turn(start)
        stream = TurnStream(thread, f"{run.request_id} (tenant {run.tenant})")
        ctx = TurnContext(
            merchant=merchant,
            capabilities=capabilities,
            thread=thread,
            locale=locale,
            ports=self.ports,
            emit=guard_emit(stream.send),
            consent_query=thread.pending_connected_search,
        )
        thread.pending_connected_search = None
        usage = Usage()
        specs = self.registry.bind(ctx) if start.reply is None else []
        outer = [hook_layer(self.hooks, merchant, thread.id)]
        tools = wrap(specs, tool_layers(ctx.emit, usage, outer=outer))
        return _Turn(merchant, request, thread, run, start, ctx, tools, usage, stream)

    async def _run(self, turn: _Turn) -> AsyncGenerator[WireModel]:
        """Stream the turn, then save it, send `done`, and run `after_turn` hooks."""
        async with turn.stream as stream:
            async for event in stream.run(lambda: self._reply(turn)):
                yield event
        if stream.error is not None:
            yield stream.error
        self._record(turn)
        await self._keeper.save(turn.thread)
        yield self._done(turn)
        await self.hooks.after_turn(
            TurnEnd(
                merchant=turn.merchant,
                thread_id=turn.thread.id,
                message=turn.request.message,
                reply=stream.reply,
                failed=stream.error is not None,
                usage=turn.usage,
            )
        )

    async def _reply(self, turn: _Turn) -> AsyncIterator[str]:
        """The turn's reply text: a `before_turn` hook's answer, else the agent's."""
        if turn.start.reply is not None:
            yield turn.start.reply
            return
        memory = [
            line
            for line in (
                viewing(turn.request.page, turn.merchant),
                shown_products(turn.thread.shown, turn.merchant.store_domain),
            )
            if line
        ]
        async for delta in self.runtime.stream(
            instructions=instructions(
                turn.merchant,
                turn.ctx.locale,
                {t.name: t.instructions for t in turn.tools},
                [*memory, *turn.start.context],
            ),
            history=turn.thread.window(self.max_history_turns),
            message=turn.request.message,
            tools=turn.tools,
            usage=turn.usage,
            run=turn.run,
        ):
            yield delta

    def _record(self, turn: _Turn) -> None:
        """Add an answered turn to the thread's history. The shopper never saw a failed turn's
        answer, so an open consent question stays open and nothing is added."""
        thread = turn.thread
        if turn.stream.error is not None:
            if thread.pending_connected_search is None:
                thread.pending_connected_search = turn.ctx.consent_query
        else:
            thread.turns.append(Turn(role="user", content=turn.request.message))
            thread.turns.append(Turn(role="assistant", content=turn.stream.reply))
        thread.turns = thread.window(self.max_history_turns)

    def _done(self, turn: _Turn) -> DoneEvent:
        """The turn's final event: ids, follow-up suggestions and token usage."""
        usage = turn.usage
        return DoneEvent(
            thread_id=turn.thread.id,
            turn_id=turn.run.request_id,
            suggestions=suggestions(
                showed_products=turn.stream.showed_products,
                more_results=turn.thread.more is not None,
                tools={t.name for t in turn.tools},
                failed=turn.stream.error is not None,
            ),
            usage={
                "inputTokens": usage.input_tokens,
                "outputTokens": usage.output_tokens,
                "requests": usage.requests,
                "toolCalls": usage.tool_calls,
            },
        )

    async def _capabilities(self, store: str) -> StoreCapabilities:
        """The store's capabilities; none when discovery fails, so support still works."""
        try:
            return await self.ports.catalog.capabilities(store)
        except Exception:
            log.exception("UCP discovery failed for %s", store)
            return StoreCapabilities()
