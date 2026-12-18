"""Conversation evals: scripted shopper conversations with checks on what the agent did.

A scenario is a YAML file: the agent settings to test (merged over a neutral test tenant), the
store's catalog, and the turns, each with what must hold afterwards:

    name: asks-before-searching-partners
    agent: {connected_stores: [partner.example]}
    catalog:
      shop.example: []
    turns:
      - user: Do you have the Gel-Kayano 31 in 44?
        script: [[search_catalog, {query: gel-kayano 31, size: "44"}]]
        reply: It isn't in stock here. Shall I check partner stores?
        expect:
          tools_called: [search_catalog]
          tools_not_called: [search_connected_stores]

The same scenarios run two ways. Without a runtime, each turn's `script` and `reply` stand in
for the model, which tests the tools, prompts and guarantees deterministically in CI. With a real
`AgentRuntime` (a live model), `script` and `reply` are ignored and the checks judge the model's
own choices; that is how prompt and tool changes are evaluated before they ship.
"""

import json
import re
from collections.abc import AsyncIterator, Callable, Iterable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from ..domain.merge import deep_merge
from ..domain.models import Capability, MerchantConfig, Product, StoreCapabilities, Turn
from ..hooks import Hook, Hooks, ToolCall
from ..orchestrator import ChatService
from ..ports import AgentRuntime, RunInfo, ToolSpec, Usage
from ..schemas import ChatRequest, TextDeltaEvent, WireModel
from ..tools import Ports, ToolRegistry, default_registry
from .contract import is_money_key, walk_json
from .fakes import (
    FakeCatalog,
    FakeResearch,
    FakeSupport,
    MemoryCache,
    MemoryThreads,
    ScriptedRuntime,
)
from .fakes import merchant as test_merchant

_CURRENCY = r"(?:[$€£₾]|ლ|\b(?:USD|EUR|GBP|GEL|lari)\b)"
_AMOUNT = r"(\d[\d,]*(?:\.\d{1,2})?)"
_PRICES = re.compile(rf"{_CURRENCY}\s?{_AMOUNT}|{_AMOUNT}\s?{_CURRENCY}", re.IGNORECASE)
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


class Expect(BaseModel, extra="forbid"):
    """What must hold after a turn. Text checks ignore case."""

    tools_offered: list[str] = Field(default_factory=list)
    """Tools the model must have been given this turn."""
    tools_not_offered: list[str] = Field(default_factory=list)
    tools_called: list[str] = Field(default_factory=list)
    tools_not_called: list[str] = Field(default_factory=list)
    instructions_contain: list[str] = Field(default_factory=list)
    """Text the system prompt must include this turn."""
    results_contain: list[str] = Field(default_factory=list)
    """Text some tool result must include this turn: what the model was told, e.g. a store's
    return terms."""
    events: list[str] = Field(default_factory=list)
    """Event types that must have been sent, e.g. product_cards or card."""
    no_events: list[str] = Field(default_factory=list)
    reply_contains: list[str] = Field(default_factory=list)
    reply_excludes: list[str] = Field(default_factory=list)
    reply_matches: str | None = None
    """A regular expression the reply must match."""
    grounded_prices: bool = True
    """Every price in the reply is one a tool returned or the shopper said."""


class EvalTurn(BaseModel, extra="forbid"):
    """One shopper message and its expectations."""

    user: str = Field(min_length=1)
    script: list[tuple[str, dict[str, Any]]] = Field(default_factory=list)
    """Tool calls the stand-in model makes (ignored with a live runtime)."""
    reply: str = "OK."
    """The stand-in model's reply (ignored with a live runtime)."""
    expect: Expect = Expect()


class Scenario(BaseModel, extra="forbid"):
    """A conversation to evaluate."""

    name: str = Field(min_length=1)
    description: str = ""
    agent: dict[str, Any] = Field(default_factory=dict)
    """Agent settings merged over the test tenant (shop.example)."""
    catalog: dict[str, list[Product]] = Field(default_factory=dict)
    """Products by store domain."""
    capabilities: list[str] = Field(default_factory=lambda: [Capability.CATALOG])
    research: bool = False
    """Offer the fake research port."""
    support: bool = False
    """Offer the fake support port (shipping and returns policies)."""
    turns: list[EvalTurn] = Field(min_length=1)

    @classmethod
    def from_file(cls, path: Path) -> Scenario:
        """The scenario in YAML file `path`."""
        return cls.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def load_scenarios(directory: Path) -> list[Scenario]:
    """Every `*.yaml` scenario in `directory`, by file name."""
    return [Scenario.from_file(p) for p in sorted(directory.glob("*.yaml"))]


@dataclass
class TurnResult:
    """What happened in one turn, and which expectations failed."""

    user: str
    reply: str
    events: list[WireModel]
    tool_calls: list[ToolCall]
    failures: list[str] = field(default_factory=list)
    tools_offered: list[str] = field(default_factory=list)
    instructions: str = ""


@dataclass
class ScenarioResult:
    """A scenario's turns."""

    name: str
    turns: list[TurnResult] = field(default_factory=list)

    @property
    def failures(self) -> list[str]:
        """Every failed expectation, prefixed with its turn number."""
        return [f"turn {i}: {f}" for i, t in enumerate(self.turns, 1) for f in t.failures]

    @property
    def passed(self) -> bool:
        """True when every expectation held."""
        return not self.failures


class _Recorder(Hook):
    """Collects tool calls for the turn being evaluated."""

    name = "eval-recorder"

    def __init__(self) -> None:
        self.calls: list[ToolCall] = []

    async def after_tool(self, call: ToolCall) -> None:
        """Record `call`."""
        self.calls.append(call)


@dataclass
class _Observed:
    """An AgentRuntime wrapper that records what the model was given each turn."""

    inner: AgentRuntime
    tools: list[str] = field(default_factory=list)
    instructions: str = ""

    def stream(
        self,
        *,
        instructions: str,
        history: Sequence[Turn],
        message: str,
        tools: Sequence[ToolSpec],
        usage: Usage,
        run: RunInfo,
    ) -> AsyncIterator[str]:
        """Record `tools` and `instructions`, then run the wrapped runtime."""
        self.tools = [t.name for t in tools]
        self.instructions = instructions
        return self.inner.stream(
            instructions=instructions,
            history=history,
            message=message,
            tools=tools,
            usage=usage,
            run=run,
        )


def _amount(text: str) -> Decimal | None:
    """`text` ("1,299.50") as a Decimal, or None."""
    try:
        return Decimal(text.replace(",", ""))
    except InvalidOperation:
        return None


def _minor_amounts(value: Any) -> set[Decimal]:
    """Every `*_minor` amount in a tool result, in major units."""
    return {
        Decimal(item) / 100
        for path, item in walk_json(value)
        if is_money_key(path) and type(item) is int
    }


def invented_prices(reply: str, calls: Sequence[ToolCall], said: Sequence[str]) -> list[str]:
    """Prices in `reply` that no tool returned and the shopper never said."""
    known: set[Decimal] = set()
    for call in calls:
        known |= _minor_amounts(call.result)
    for text in said:
        known |= {a for m in _NUMBER.findall(text) if (a := _amount(m)) is not None}
    invented: list[str] = []
    for match in _PRICES.finditer(reply):
        amount = _amount(match.group(1) or match.group(2))
        if amount is not None and amount not in known:
            invented.append(match.group(0))
    return invented


def check(expect: Expect, result: TurnResult, said: Sequence[str]) -> list[str]:
    """The expectations in `expect` that `result` fails."""
    called = [c.name for c in result.tool_calls]
    sent = {str(getattr(e, "type", "")) for e in result.events}
    reply = result.reply.lower()
    failures = [
        f"{t} was not offered" for t in expect.tools_offered if t not in result.tools_offered
    ]
    failures += [f"{t} was offered" for t in expect.tools_not_offered if t in result.tools_offered]
    failures += [
        f"instructions lack {s!r}"
        for s in expect.instructions_contain
        if s not in result.instructions
    ]
    failures += [
        f"{t} was not called (called: {', '.join(called) or 'none'})"
        for t in expect.tools_called
        if t not in called
    ]
    failures += [f"{t} was called" for t in expect.tools_not_called if t in called]
    results = " ".join(json.dumps(c.result, default=str) for c in result.tool_calls).lower()
    failures += [
        f"no tool result contains {s!r}" for s in expect.results_contain if s.lower() not in results
    ]
    failures += [f"no {e} event" for e in expect.events if e not in sent]
    failures += [f"a {e} event was sent" for e in expect.no_events if e in sent]
    failures += [f"reply lacks {s!r}" for s in expect.reply_contains if s.lower() not in reply]
    failures += [f"reply contains {s!r}" for s in expect.reply_excludes if s.lower() in reply]
    if expect.reply_matches and not re.search(expect.reply_matches, result.reply, re.IGNORECASE):
        failures.append(f"reply doesn't match /{expect.reply_matches}/")
    if expect.grounded_prices:
        failures += [
            f"reply states {p!r}, which no tool returned"
            for p in invented_prices(result.reply, result.tool_calls, said)
        ]
    return failures


def fake_ports(scenario: Scenario) -> Ports:
    """The in-memory ports a scenario describes: its catalog and capabilities, and the fake
    research and support ports when it asks for them."""
    return Ports(
        catalog=FakeCatalog(
            products={store: list(items) for store, items in scenario.catalog.items()},
            caps=StoreCapabilities.of(*scenario.capabilities),
        ),
        cache=MemoryCache(),
        research=FakeResearch() if scenario.research else None,
        support=FakeSupport() if scenario.support else None,
    )


async def run_scenario(
    scenario: Scenario,
    runtime: AgentRuntime | None = None,
    *,
    registry: ToolRegistry | None = None,
    hooks: Iterable[Hook] = (),
    ports: Callable[[Scenario], Ports] = fake_ports,
) -> ScenarioResult:
    """Run `scenario` against `runtime` (a stand-in model following the scenario's scripts when
    None), with `registry`'s tools (the built-ins by default), extra `hooks`, and the ports
    `ports` builds (the fakes by default; a plugin passes its own to eval tools on its ports).
    """
    recorder = _Recorder()
    scripted: ScriptedRuntime | None = None
    if runtime is None:
        runtime = scripted = ScriptedRuntime()
    observed = _Observed(runtime)
    service = ChatService(
        runtime=observed,
        registry=registry or default_registry(),
        ports=ports(scenario),
        threads=MemoryThreads(),
        hooks=Hooks([recorder, *hooks]),
    )
    tenant = MerchantConfig.model_validate(
        deep_merge(test_merchant().model_dump(mode="json"), scenario.agent)
    )
    outcome = ScenarioResult(name=scenario.name)
    thread_id: str | None = None
    said: list[str] = []
    for turn in scenario.turns:
        said.append(turn.user)
        if scripted is not None:
            scripted.script = list(turn.script)
            scripted.reply = (turn.reply,)
        recorder.calls = []
        observed.tools, observed.instructions = [], ""
        events: list[WireModel] = []
        async for event in service.stream(
            tenant, ChatRequest(message=turn.user, thread_id=thread_id)
        ):
            events.append(event)
            thread_id = getattr(event, "thread_id", thread_id)
        reply = "".join(e.delta for e in events if isinstance(e, TextDeltaEvent))
        result = TurnResult(
            user=turn.user,
            reply=reply,
            events=events,
            tool_calls=list(recorder.calls),
            tools_offered=observed.tools,
            instructions=observed.instructions,
        )
        result.failures = check(turn.expect, result, said)
        outcome.turns.append(result)
    return outcome
