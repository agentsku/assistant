"""The PydanticAI adapter against a local FunctionModel: real agent loop, no network."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import pytest
from pydantic import BaseModel
from pydantic_ai.messages import ModelMessage, ModelRequest, ModelResponse, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel

from agentsku_assistant.adapters.pydantic_ai_runtime import (
    PydanticAIRuntime,
    billing_labels,
    to_history,
)
from agentsku_assistant.domain.models import Turn
from agentsku_assistant.ports import RunInfo, ToolSpec, TurnLimitExceeded, Usage

RUN = RunInfo(tenant="pk_live_Acme", store="shop.example", thread_id="thread-1", request_id="req-1")


class EchoArgs(BaseModel):
    word: str


def tool_returns(messages: list[ModelMessage]) -> list[ToolReturnPart]:
    return [
        part
        for m in messages
        if isinstance(m, ModelRequest)
        for part in m.parts
        if isinstance(part, ToolReturnPart)
    ]


async def test_runtime_calls_tools_and_streams_text() -> None:
    seen_args: list[BaseModel] = []
    seen: dict[str, Any] = {}

    async def handler(args: BaseModel) -> dict[str, str]:
        seen_args.append(args)
        return {"echo": "pong"}

    async def model(
        messages: list[ModelMessage], info: AgentInfo
    ) -> AsyncIterator[str | DeltaToolCalls]:
        seen["tools"] = [t.name for t in info.function_tools]
        seen["schema"] = info.function_tools[0].parameters_json_schema
        seen["history"] = len(messages)
        returns = tool_returns(messages)
        if not returns:
            yield {0: DeltaToolCall(name="echo", json_args=json.dumps({"word": "ping"}))}
            return
        yield "Result: "
        content = returns[-1].content
        assert isinstance(content, dict)
        yield str(content["echo"])

    runtime = PydanticAIRuntime(FunctionModel(stream_function=model))
    usage = Usage()
    spec = ToolSpec("echo", "Echo a word.", EchoArgs, handler)
    out = [
        delta
        async for delta in runtime.stream(
            instructions="be brief",
            history=[Turn(role="user", content="hi"), Turn(role="assistant", content="hello")],
            message="ping",
            tools=[spec],
            usage=usage,
            run=RUN,
        )
    ]
    assert "".join(out) == "Result: pong"
    assert isinstance(seen_args[0], EchoArgs)
    assert seen_args[0].word == "ping"
    assert seen["tools"] == ["echo"]
    assert seen["schema"]["required"] == ["word"]
    assert usage.requests == 2


async def test_invalid_args_are_sent_back_for_retry() -> None:
    calls: list[str] = []

    async def handler(args: BaseModel) -> str:
        calls.append("called")
        return "ok"

    async def model(
        messages: list[ModelMessage], info: AgentInfo
    ) -> AsyncIterator[str | DeltaToolCalls]:
        attempts = sum(
            1
            for m in messages
            if isinstance(m, ModelResponse)
            for p in m.parts
            if getattr(p, "tool_name", None) == "echo"
        )
        if attempts == 0:
            yield {0: DeltaToolCall(name="echo", json_args=json.dumps({"word": 5}))}
        elif attempts == 1:
            yield {0: DeltaToolCall(name="echo", json_args=json.dumps({"word": "five"}))}
        else:
            yield "done"

    runtime = PydanticAIRuntime(FunctionModel(stream_function=model))
    spec = ToolSpec("echo", "Echo a word.", EchoArgs, handler)
    out = [
        d
        async for d in runtime.stream(
            instructions="", history=[], message="x", tools=[spec], usage=Usage(), run=RUN
        )
    ]
    assert "".join(out) == "done"
    assert calls == ["called"]


def test_history_skips_empty_assistant_turns() -> None:
    messages = to_history(
        [
            Turn(role="user", content="a"),
            Turn(role="assistant", content=""),
            Turn(role="user", content="b"),
        ]
    )
    assert len(messages) == 2


async def collect(runtime: PydanticAIRuntime, message: str = "x") -> str:
    out = [
        d
        async for d in runtime.stream(
            instructions="", history=[], message=message, tools=[], usage=Usage(), run=RUN
        )
    ]
    return "".join(out)


async def test_turn_deadline_raises_turn_limit_exceeded() -> None:
    async def slow(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        await asyncio.sleep(1)
        yield "late"

    runtime = PydanticAIRuntime(FunctionModel(stream_function=slow), timeout_seconds=0.05)
    with pytest.raises(TurnLimitExceeded, match="deadline") as caught:
        await collect(runtime)
    assert caught.value.retryable


async def test_token_budget_raises_turn_limit_exceeded() -> None:
    async def echo_forever(
        messages: list[ModelMessage], info: AgentInfo
    ) -> AsyncIterator[str | DeltaToolCalls]:
        yield {0: DeltaToolCall(name="echo", json_args=json.dumps({"word": "w" * 400}))}

    async def handler(args: BaseModel) -> dict[str, str]:
        return {"echo": "x" * 4000}

    runtime = PydanticAIRuntime(FunctionModel(stream_function=echo_forever), max_total_tokens=50)
    spec = ToolSpec("echo", "Echo a word.", EchoArgs, handler)
    with pytest.raises(TurnLimitExceeded, match="budget") as caught:
        async for _ in runtime.stream(
            instructions="", history=[], message="x", tools=[spec], usage=Usage(), run=RUN
        ):
            pass
    assert not caught.value.retryable


def test_billing_labels_follow_gcp_rules() -> None:
    labels = billing_labels(RUN)
    assert labels == {"asku_tenant": "pk_live_acme", "asku_store": "shop-example"}
    long = billing_labels(
        RunInfo(tenant="pk_" + "x" * 99, store="s", thread_id="t", request_id="r")
    )
    assert len(long["asku_tenant"]) == 63


async def test_traces_tag_the_turn_and_keep_shopper_text_out() -> None:
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
    from pydantic_ai.models.instrumented import InstrumentationSettings

    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))

    async def model(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        yield "Your size is 43."

    runtime = PydanticAIRuntime(
        FunctionModel(stream_function=model),
        instrumentation=InstrumentationSettings(tracer_provider=provider, include_content=False),
    )
    assert await collect(runtime, "my secret address is 12 Main St") == "Your size is 43."
    spans = exporter.get_finished_spans()
    assert spans
    dump = json.dumps([dict(span.attributes or {}) for span in spans], default=str)
    assert "thread-1" in dump
    assert "pk_live_Acme" in dump
    assert "12 Main St" not in dump
    assert "Your size is 43" not in dump
