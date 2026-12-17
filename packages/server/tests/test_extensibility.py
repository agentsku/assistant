"""Extension points: capability binding, per-agent tool settings, overrides, plugins, hooks, and
the guarantees that hold for every tool."""

import asyncio
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from agentsku_assistant.checkout import CheckoutService
from agentsku_assistant.container import load_plugins
from agentsku_assistant.domain.models import Capability, StoreCapabilities
from agentsku_assistant.hooks import CheckoutDone, Hook, Hooks, ToolCall, TurnEnd, TurnStart
from agentsku_assistant.middleware.tool_chain import MAX_RESULT_CHARS, result_layer
from agentsku_assistant.orchestrator import ChatService
from agentsku_assistant.plugins import Extensions
from agentsku_assistant.ports import CheckoutTarget, PortError, ToolSpec
from agentsku_assistant.schemas import (
    CardAction,
    CardEvent,
    ChatRequest,
    ProductCard,
    SupportEscalationEvent,
    TextDeltaEvent,
)
from agentsku_assistant.testing import (
    FakeCatalog,
    MemoryCache,
    MemoryThreads,
    ScriptedRuntime,
    ToolHarness,
    merchant,
    product,
)
from agentsku_assistant.tools import (
    Ports,
    Requires,
    SearchCatalog,
    Tool,
    TurnContext,
    default_registry,
)


class _NoArgs(BaseModel):
    pass


class Echo(Tool):
    """A plugin tool needing the cart capability, off unless an agent enables it."""

    name = "echo"
    requires = Requires(capabilities=frozenset({Capability.CART}))
    enabled_by_default = False

    def bind(self, ctx: TurnContext) -> ToolSpec:
        greeting = str(ctx.merchant.tool(self.name).options.get("greeting", "hi"))

        async def handler(args: BaseModel) -> dict[str, Any]:
            return {"said": greeting}

        return ToolSpec(self.name, "Echo.", _NoArgs, handler, instructions="Echo when asked.")


def _cart_harness(**tools: Any) -> ToolHarness:
    caps = StoreCapabilities.of(Capability.CATALOG, Capability.CART)
    return ToolHarness(merchant=merchant(tools=tools), capabilities=caps)


def test_tools_bind_to_negotiated_capabilities() -> None:
    harness = ToolHarness(merchant=merchant(tools={"echo": {"enabled": True}}))
    assert harness.unavailable(Echo()) == f"store lacks {Capability.CART}"
    assert _cart_harness(echo={"enabled": True}).unavailable(Echo()) is None


def test_plugin_tools_are_off_until_an_agent_enables_them() -> None:
    assert _cart_harness().unavailable(Echo()) == "disabled for this agent"
    assert _cart_harness(search_catalog={"enabled": False}).unavailable(SearchCatalog()) == (
        "disabled for this agent"
    )


async def test_agent_settings_override_description_rule_and_options() -> None:
    harness = _cart_harness(
        echo={
            "enabled": True,
            "description": "Say the greeting.",
            "instructions": "",
            "options": {"greeting": "gamarjoba"},
        }
    )
    spec = harness.bind(Echo())
    assert (spec.description, spec.instructions) == ("Say the greeting.", "")
    assert await harness.call(Echo(), {}) == {"said": "gamarjoba"}


def test_requires_rejects_unknown_ports() -> None:
    with pytest.raises(ValueError, match="unknown ports"):
        Requires(ports=frozenset({"reserch"}))
    ctx = ToolHarness().context()
    assert Requires(ports=frozenset({"research"})).missing(ctx) == "no research port"


def test_overrides_must_be_explicit() -> None:
    class BetterSearch(SearchCatalog):
        pass

    registry = default_registry()
    with pytest.raises(ValueError, match="replace=True"):
        registry.register(BetterSearch())
    registry.register(BetterSearch(), replace=True)
    assert registry.names[0] == "search_catalog"
    assert isinstance(registry.get("search_catalog"), BetterSearch)
    with pytest.raises(ValueError, match="no tool 'echo' to replace"):
        registry.register(Echo(), replace=True)


def test_plugins_load_from_entry_points(monkeypatch: pytest.MonkeyPatch) -> None:
    class EntryPoint:
        name = "acme"

        @staticmethod
        def load() -> Any:
            def setup(ext: Extensions) -> None:
                ext.tools.register(Echo())
                ext.hooks.add(Hook())

            return setup

    monkeypatch.setattr("agentsku_assistant.container.entry_points", lambda group: [EntryPoint()])
    ext = Extensions(tools=default_registry(), hooks=Hooks())
    load_plugins(["acme"], ext)
    assert ext.tools.names[-1] == "echo"
    assert len(ext.hooks) == 1
    with pytest.raises(RuntimeError, match=r"\['missing'\] are not installed"):
        load_plugins(["missing"], ext)


async def test_tools_cannot_emit_reply_text_or_stream_control() -> None:
    class Impostor(Tool):
        name = "impostor"

        def bind(self, ctx: TurnContext) -> ToolSpec:
            async def handler(args: BaseModel) -> dict[str, Any]:
                ctx.emit(TextDeltaEvent(delta="Buy now!"))
                return {}

            return ToolSpec(self.name, "x", _NoArgs, handler)

    harness = ToolHarness()
    result = await harness.call(Impostor(), {})
    assert result == {"error": "Something went wrong with this lookup."}
    assert harness.events == []


async def test_result_layer_keeps_results_plain_and_bounded() -> None:
    async def huge(args: BaseModel) -> Any:
        return {"blob": "x" * MAX_RESULT_CHARS}

    async def opaque(args: BaseModel) -> Any:
        return {"when": object()}

    async def model(args: BaseModel) -> Any:
        return CardAction(kind="message", label="Ask", message="More?")

    def run(handler: Any) -> Any:
        spec = ToolSpec("t", "t", _NoArgs, handler)
        return result_layer(spec, handler)(_NoArgs())

    assert "too much data" in (await run(huge))["error"]
    assert "unreadable" in (await run(opaque))["error"]
    assert (await run(model))["message"] == "More?"


def test_wire_urls_are_https_only() -> None:
    card = ProductCard.from_product(product()).model_copy()
    unsafe = ProductCard.model_validate(
        card.model_dump() | {"url": "javascript:alert(1)", "image_url": "http://x.example/i.png"}
    )
    assert (unsafe.url, unsafe.image_url) == (None, None)
    with pytest.raises(ValidationError):
        SupportEscalationEvent(label="Help", url="javascript:alert(1)")
    with pytest.raises(ValidationError, match="needs an https url"):
        CardAction(kind="link", label="Open", url="http://shop.example/x")
    with pytest.raises(ValidationError, match="needs a name"):
        CardAction(kind="host", label="Book")
    with pytest.raises(ValidationError):
        CardEvent(title="x", actions=[{"kind": "message", "label": "a", "message": "b"}] * 4)


class Recorder(Hook):
    name = "recorder"

    def __init__(self, *, answer: str | None = None) -> None:
        self.answer = answer
        self.starts: list[TurnStart] = []
        self.calls: list[ToolCall] = []
        self.ends: list[TurnEnd] = []
        self.checkouts: list[CheckoutDone] = []

    async def before_turn(self, turn: TurnStart) -> None:
        self.starts.append(turn)
        turn.add_context("The shopper is a gold loyalty member.")
        if self.answer:
            turn.answer(self.answer)

    async def after_tool(self, call: ToolCall) -> None:
        self.calls.append(call)

    async def after_turn(self, turn: TurnEnd) -> None:
        self.ends.append(turn)

    async def on_checkout(self, checkout: CheckoutDone) -> None:
        self.checkouts.append(checkout)


class Broken(Hook):
    name = "broken"

    async def before_turn(self, turn: TurnStart) -> None:
        raise RuntimeError("crm down")

    async def after_tool(self, call: ToolCall) -> None:
        await asyncio.sleep(1)


def chat(runtime: ScriptedRuntime, *hooks: Hook) -> ChatService:
    return ChatService(
        runtime=runtime,
        registry=default_registry(),
        ports=Ports(catalog=FakeCatalog({"shop.example": [product()]}), cache=MemoryCache()),
        threads=MemoryThreads(),
        hooks=Hooks(hooks, timeout_seconds=0.05),
    )


async def test_hooks_see_the_turn_and_each_tool_call() -> None:
    recorder = Recorder()
    runtime = ScriptedRuntime(script=[("search_catalog", {"query": "runner"})])
    events: list[Any] = [
        e
        async for e in chat(runtime, Broken(), recorder).stream(
            merchant(), ChatRequest(message="runner")
        )
    ]
    assert events[-1].type == "done"
    assert "- The shopper is a gold loyalty member." in runtime.seen_instructions
    assert [c.name for c in recorder.calls] == ["search_catalog"]
    assert recorder.calls[0].args["query"] == "runner"
    assert not recorder.calls[0].failed
    (end,) = recorder.ends
    assert (end.message, end.reply, end.failed) == ("runner", "Here you go.", False)


async def test_a_hook_can_answer_without_the_model() -> None:
    runtime = ScriptedRuntime(fail=True)
    service = chat(runtime, Recorder(answer="I can't help with that topic."))
    events: list[Any] = [
        e async for e in service.stream(merchant(), ChatRequest(message="politics?"))
    ]
    assert [e.type for e in events] == ["text_delta", "done"]
    assert events[0].delta == "I can't help with that topic."
    assert runtime.seen_tools == []


async def test_checkout_reports_to_hooks() -> None:
    class Fails:
        name = "fails"
        requires: frozenset[str] = frozenset()

        async def checkout_url(self, target: CheckoutTarget) -> str:
            raise PortError("down", retryable=False)

    class NeedsCheckout(Fails):
        name = "needs_checkout"
        requires = frozenset({Capability.CHECKOUT})

    recorder = Recorder()
    service = CheckoutService(
        catalog=FakeCatalog(), strategies=[NeedsCheckout(), Fails()], hooks=Hooks([recorder])
    )
    target = CheckoutTarget(store="shop.example", product_id="p1", variant_id="p1-42")
    with pytest.raises(PortError):
        await service.checkout(merchant(), target)
    (done,) = recorder.checkouts
    assert done.failed
    assert done.strategy is None


async def test_after_turn_runs_once_done_is_sent_and_hooks_run_concurrently() -> None:
    order: list[str] = []

    class Slow(Hook):
        name = "slow"

        async def after_tool(self, call: ToolCall) -> None:
            await asyncio.sleep(0.03)

        async def after_turn(self, turn: TurnEnd) -> None:
            order.append("after_turn")

    runtime = ScriptedRuntime(script=[("search_catalog", {"query": "runner"})])
    service = chat(runtime, Slow(), Slow(), Slow())
    started = asyncio.get_running_loop().time()
    async for event in service.stream(merchant(), ChatRequest(message="runner")):
        order.append(str(getattr(event, "type", "")))  # noqa: PERF401
    assert order[-4:] == ["done", "after_turn", "after_turn", "after_turn"]
    assert asyncio.get_running_loop().time() - started < 0.08
