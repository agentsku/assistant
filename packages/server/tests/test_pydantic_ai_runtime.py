"""The PydanticAI adapter against a local FunctionModel: real agent loop, no network."""

import json
from collections.abc import AsyncIterator
from typing import Any

from pydantic import BaseModel
from pydantic_ai.messages import ModelMessage, ModelRequest, ModelResponse, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel

from agentsku_assistant.adapters.pydantic_ai_runtime import PydanticAIRuntime, to_history
from agentsku_assistant.domain.models import Turn
from agentsku_assistant.ports import ToolSpec, Usage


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
            instructions="", history=[], message="x", tools=[spec], usage=Usage()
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
