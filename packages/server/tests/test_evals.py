"""Conversation evals: every scenario in `evals/` runs with its scripted stand-in model in CI.

With ASKU_EVAL_LIVE=1 and Gemini configured (ASKU_GCP_PROJECT or ASKU_GEMINI_API_KEY), the same
scenarios run against the real agent model instead, judging its own tool choices and replies:

    ASKU_EVAL_LIVE=1 uv run pytest tests/test_evals.py
"""

import os
from collections.abc import AsyncIterator
from pathlib import Path

import httpx2
import pytest

from agentsku_assistant.domain.models import Capability
from agentsku_assistant.ports import AgentRuntime
from agentsku_assistant.settings import Settings
from agentsku_assistant.testing import (
    Expect,
    Scenario,
    TurnResult,
    invented_prices,
    load_scenarios,
    run_scenario,
)
from agentsku_assistant.testing.evals import check

SCENARIOS = load_scenarios(Path(__file__).parents[1] / "evals")
LIVE = os.environ.get("ASKU_EVAL_LIVE") == "1"


@pytest.fixture
async def runtime() -> AsyncIterator[AgentRuntime | None]:
    """None (the scripted stand-in) unless live evals are requested."""
    if not LIVE:
        yield None
        return
    from pydantic_ai.models.google import GoogleModel
    from pydantic_ai.providers.google import GoogleProvider

    from agentsku_assistant.adapters.gemini_adapter import gemini_client
    from agentsku_assistant.adapters.pydantic_ai_runtime import PydanticAIRuntime

    settings = Settings()
    if not settings.gemini_configured:
        pytest.skip("live evals need ASKU_GCP_PROJECT or ASKU_GEMINI_API_KEY")
    async with httpx2.AsyncClient(follow_redirects=False) as http:
        client = gemini_client(
            http=http,
            api_key=settings.gemini_api_key.get_secret_value() if settings.gemini_api_key else None,
            project=settings.gcp_project,
            location=settings.gcp_location,
        )
        model = GoogleModel(settings.agent_model, provider=GoogleProvider(client=client))
        yield PydanticAIRuntime(model, max_requests=settings.agent_max_requests)


def test_there_are_scenarios() -> None:
    assert len(SCENARIOS) >= 4


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s.name)
async def test_scenario(scenario: Scenario, runtime: AgentRuntime | None) -> None:
    result = await run_scenario(scenario, runtime)
    assert result.passed, "\n".join(result.failures)


async def test_failed_expectations_are_reported() -> None:
    scenario = Scenario.model_validate(
        {
            "name": "wrong",
            "turns": [
                {
                    "user": "hi",
                    "reply": "It costs $99.",
                    "expect": {
                        "tools_called": ["search_catalog"],
                        "tools_offered": ["research_reviews"],
                        "events": ["product_cards"],
                        "reply_contains": ["hello"],
                    },
                }
            ],
        }
    )
    result = await run_scenario(scenario)
    assert not result.passed
    assert result.failures == [
        "turn 1: research_reviews was not offered",
        "turn 1: search_catalog was not called (called: none)",
        "turn 1: no product_cards event",
        "turn 1: reply lacks 'hello'",
        "turn 1: reply states '$99', which no tool returned",
    ]


def test_invented_prices_allow_tool_and_shopper_amounts() -> None:
    from agentsku_assistant.hooks import ToolCall
    from agentsku_assistant.testing import merchant

    call = ToolCall(
        merchant(), "t", "search_catalog", {}, {"products": [{"price_minor": 12050}]}, 1
    )
    reply = "It's $120.50 (under your 300 GEL), or 89 € elsewhere and ₾ 45."
    assert invented_prices(reply, [call], ["under 300 GEL"]) == ["89 €", "₾ 45"]


def test_check_ignores_prices_when_not_grounded() -> None:
    result = TurnResult("hi", "Only $5!", [], [], [])
    assert check(Expect(grounded_prices=False), result, []) == []
    assert Capability.CATALOG in Scenario(name="x", turns=[{"user": "hi"}]).capabilities


def test_check_looks_for_text_in_tool_results() -> None:
    from agentsku_assistant.hooks import ToolCall
    from agentsku_assistant.testing import merchant

    call = ToolCall(merchant(), "t", "search_catalog", {}, {"terms": "Orders can't be returned"}, 1)
    result = TurnResult("hi", "OK", [], [call], [])
    expect = Expect(results_contain=["can't BE returned", "warranty"], grounded_prices=False)
    assert check(expect, result, []) == ["no tool result contains 'warranty'"]
