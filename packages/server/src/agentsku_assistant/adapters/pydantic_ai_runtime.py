"""AgentRuntime on PydanticAI: the only module that knows the agent framework.

Domain `ToolSpec`s become PydanticAI tools whose JSON schema comes from each spec's pydantic
arguments model; arguments are validated by that model before the handler runs, and invalid
arguments go back to the model as a retry. Swapping in ADK or LangGraph means another adapter.
"""

from collections.abc import AsyncIterator, Sequence
from typing import Any

from pydantic import ValidationError
from pydantic_ai import Agent, ModelRetry, Tool
from pydantic_ai.messages import (
    AgentStreamEvent,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    PartDeltaEvent,
    PartStartEvent,
    TextPart,
    TextPartDelta,
    UserPromptPart,
)
from pydantic_ai.models import Model
from pydantic_ai.run import AgentRunResultEvent
from pydantic_ai.toolsets import FunctionToolset
from pydantic_ai.usage import UsageLimits

from ..domain.models import Turn
from ..ports import ToolSpec, Usage


def to_history(turns: Sequence[Turn]) -> list[ModelMessage]:
    """Conversation turns as PydanticAI messages."""
    messages: list[ModelMessage] = []
    for turn in turns:
        if turn.role == "user":
            messages.append(ModelRequest(parts=[UserPromptPart(content=turn.content)]))
        elif turn.content:
            messages.append(ModelResponse(parts=[TextPart(content=turn.content)]))
    return messages


def to_tool(spec: ToolSpec) -> Tool[Any]:
    """A PydanticAI tool that validates arguments with the spec's model, then calls it."""

    async def call(**kwargs: Any) -> Any:
        try:
            args = spec.args_model.model_validate(kwargs)
        except ValidationError as exc:
            raise ModelRetry(f"Invalid arguments: {exc.errors(include_url=False)}") from exc
        return await spec.handler(args)

    return Tool.from_schema(
        call,
        name=spec.name,
        description=spec.description,
        json_schema=spec.args_model.model_json_schema(),
    )


def text_delta(event: object) -> str | None:
    """The reply text an agent stream event adds, if any."""
    if isinstance(event, PartStartEvent) and isinstance(event.part, TextPart):
        return event.part.content or None
    if isinstance(event, PartDeltaEvent) and isinstance(event.delta, TextPartDelta):
        return event.delta.content_delta or None
    return None


class PydanticAIRuntime:
    """Runs turns with a PydanticAI agent on any PydanticAI model."""

    def __init__(self, model: Model | str, *, max_requests: int = 8) -> None:
        """Use `model`; a turn makes at most `max_requests` model requests."""
        self._agent: Agent[None, str] = Agent(model, output_type=str)
        self._limits = UsageLimits(request_limit=max_requests)

    async def stream(
        self,
        *,
        instructions: str,
        history: Sequence[Turn],
        message: str,
        tools: Sequence[ToolSpec],
        usage: Usage,
    ) -> AsyncIterator[str]:
        """Run one turn and yield reply text as it streams."""
        toolset = FunctionToolset([to_tool(spec) for spec in tools])
        async with self._agent.run_stream_events(
            message,
            instructions=instructions,
            message_history=to_history(history),
            toolsets=[toolset],
            usage_limits=self._limits,
        ) as events:
            event: AgentStreamEvent | AgentRunResultEvent[str]
            async for event in events:
                if isinstance(event, AgentRunResultEvent):
                    run_usage = event.result.usage
                    usage.input_tokens += run_usage.input_tokens
                    usage.output_tokens += run_usage.output_tokens
                    usage.requests += run_usage.requests
                elif (delta := text_delta(event)) is not None:
                    yield delta
