"""The test kit for the assistant and its plugins: in-memory fakes for every port, a harness that
runs one tool through the real registry and tool chain, the tool contract every tool must pass,
and conversation evals. It needs no network, Redis or model.
"""

from .contract import ContractViolation, assert_tool_contract, check_tool
from .evals import (
    EvalTurn,
    Expect,
    Scenario,
    ScenarioResult,
    TurnResult,
    fake_ports,
    invented_prices,
    load_scenarios,
    run_scenario,
)
from .fakes import (
    CountingLimiter,
    FakeAsk,
    FakeCarts,
    FakeCatalog,
    FakeResearch,
    FakeSupport,
    MemoryCache,
    MemoryFeedback,
    MemoryThreads,
    ScriptedRuntime,
    merchant,
    product,
)
from .harness import ToolHarness

__all__ = [
    "ContractViolation",
    "CountingLimiter",
    "EvalTurn",
    "Expect",
    "FakeAsk",
    "FakeCarts",
    "FakeCatalog",
    "FakeResearch",
    "FakeSupport",
    "MemoryCache",
    "MemoryFeedback",
    "MemoryThreads",
    "Scenario",
    "ScenarioResult",
    "ScriptedRuntime",
    "ToolHarness",
    "TurnResult",
    "assert_tool_contract",
    "check_tool",
    "fake_ports",
    "invented_prices",
    "load_scenarios",
    "merchant",
    "product",
    "run_scenario",
]
