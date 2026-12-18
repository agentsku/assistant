"""Every built-in tool passes the tool contract plugins are held to; a bad tool is caught."""

from typing import Any, Literal

import pytest
from pydantic import BaseModel

from agentsku_assistant.domain.models import (
    Capability,
    CatalogQuery,
    MoreResults,
    StoreCapabilities,
    Thread,
)
from agentsku_assistant.ports import ToolSpec
from agentsku_assistant.schemas import CardEvent, TextDeltaEvent, WireModel
from agentsku_assistant.testing import (
    ContractViolation,
    FakeAsk,
    FakeCarts,
    FakeCatalog,
    FakeResearch,
    FakeSupport,
    ToolHarness,
    assert_tool_contract,
    check_tool,
    merchant,
    product,
)
from agentsku_assistant.tools import Tool, TurnContext, default_registry

CATALOG = {"shop.example": [product()], "partner.example": [product("x1", "partner.example")]}

CASES: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {
    "search_catalog": ({}, {"query": "runner"}),
    "lookup_product": ({}, {"product_id": "p1"}),
    "research_reviews": ({"research": FakeResearch()}, {"brand": "New Balance", "model": "530"}),
    "research_model_sizing": (
        {"research": FakeResearch()},
        {"brand": "New Balance", "model": "530"},
    ),
    "search_connected_stores": (
        {
            "consent_query": "runner",
            "merchant": merchant(connected_stores=("partner.example",)),
        },
        {"shopper_confirmed": True},
    ),
    "get_support_answer": ({"support": FakeSupport()}, {"question": "shipping to Georgia"}),
    "request_human": ({}, {}),
    "manage_cart": (
        {
            "cart": FakeCarts(),
            "capabilities": StoreCapabilities.of(Capability.CATALOG, Capability.CART),
        },
        {"action": "add", "variant_id": "p1-43"},
    ),
    "ask_store": (
        {
            "ask": FakeAsk(),
            "capabilities": StoreCapabilities.of(Capability.CATALOG, Capability.ASK),
        },
        {"question": "Do you ship to Georgia?"},
    ),
    "show_more": (
        {
            "thread": Thread(
                id="harness-thread",
                tenant="pk_test",
                more=MoreResults(
                    store="shop.example", query=CatalogQuery(query="runner"), cursor="0"
                ),
            )
        },
        {},
    ),
}


def test_every_built_in_tool_has_a_contract_case() -> None:
    assert set(CASES) == set(default_registry().names)


@pytest.mark.parametrize("name", list(CASES))
async def test_built_in_tool_passes_the_contract(name: str) -> None:
    harness_args, args = CASES[name]
    harness = ToolHarness(catalog=FakeCatalog(dict(CATALOG)), **harness_args)
    plugin = default_registry().get(name)
    assert plugin is not None
    await assert_tool_contract(plugin, harness, args)


class _NoArgs(BaseModel):
    pass


class _CustomEvent(WireModel):
    type: Literal["fancy"] = "fancy"


class _Sloppy(Tool):
    """Breaks most rules at once."""

    name = "Sloppy-Tool"

    def __init__(self, emit: WireModel | None = None) -> None:
        self._emit = emit

    def bind(self, ctx: TurnContext) -> ToolSpec:
        async def handler(args: BaseModel) -> dict[str, Any]:
            if self._emit is not None:
                ctx.emit(self._emit)
            return {"link": "https://shop.example/p/1", "price_minor": 12.5}

        return ToolSpec(self.name, "", _NoArgs, handler, timeout_seconds=120)


async def test_contract_reports_each_problem() -> None:
    problems = await check_tool(_Sloppy(), ToolHarness(), {})
    assert problems == [
        "name 'Sloppy-Tool' must be lowercase snake_case, at most 64 chars",
        "has no description",
        "timeout 120s must be within (0, 60]",
        "result.link contains a URL; send links in a card, not to the model",
        "result.price_minor must be an integer amount in minor units",
    ]


async def test_contract_catches_reserved_events_and_unavailable_tools() -> None:
    for event in (TextDeltaEvent(delta="hi"), _CustomEvent()):
        problems = await check_tool(_Sloppy(event), ToolHarness(), {})
        assert problems[-1].startswith("emitted an event the widget can't render")

    class Off(Tool):
        name = "off"
        enabled_by_default = False

        def bind(self, ctx: TurnContext) -> ToolSpec:
            raise AssertionError("not bound")

    with pytest.raises(ContractViolation, match="disabled for this agent"):
        await assert_tool_contract(Off(), ToolHarness(), {})


async def test_generic_cards_pass_the_contract() -> None:
    class Fitting(Tool):
        name = "book_fitting"

        def bind(self, ctx: TurnContext) -> ToolSpec:
            async def handler(args: BaseModel) -> dict[str, Any]:
                ctx.emit(
                    CardEvent(
                        title="In-store fitting",
                        fields=[{"label": "Next slot", "value": "Saturday 11:00"}],
                        actions=[{"kind": "host", "label": "Book", "name": "book_fitting"}],
                    )
                )
                return {"next_slot": "Saturday 11:00"}

            return ToolSpec(self.name, "Find the next in-store fitting slot.", _NoArgs, handler)

    harness = ToolHarness()
    await assert_tool_contract(Fitting(), harness, {})
    assert harness.event_types == ["card"]
