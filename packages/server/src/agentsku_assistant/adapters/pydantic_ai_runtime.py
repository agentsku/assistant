"""AgentRuntime on PydanticAI: the only module that knows the agent framework.

Domain `ToolSpec`s become PydanticAI tools whose JSON schema comes from each spec's pydantic
arguments model; arguments are validated by that model before the handler runs, and invalid
arguments go back to the model as a retry. Swapping in ADK or LangGraph means another adapter.

Each turn runs under a deadline and a request, tool-call and token budget; passing one raises
`TurnLimitExceeded`. Runs are tagged with the thread (`conversation_id`), the request (`run_id`)
and the tenant (`metadata`) for tracing, and on Vertex AI with per-tenant billing labels.
"""

import re
from collections.abc import AsyncIterator, Sequence
from typing import Any

from pydantic import ValidationError
from pydantic_ai import Agent, ModelRetry, Tool
from pydantic_ai.exceptions import RunTimedOut, UsageLimitExceeded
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
from pydantic_ai.models.google import GoogleModelSettings
from pydantic_ai.models.instrumented import InstrumentationSettings
from pydantic_ai.run import AgentRunResultEvent
from pydantic_ai.toolsets import FunctionToolset
from pydantic_ai.usage import UsageLimits

from ..domain.models import Turn
from ..ports import RunInfo, ToolSpec, TurnLimitExceeded, Usage

_LABEL = re.compile(r"[^a-z0-9_-]+")
AGENT_NAME = "shopping_assistant"
"""The agent's name, labelling its run spans in traces."""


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


def billing_labels(run: RunInfo) -> dict[str, str]:
    """GCP labels for a turn: lowercase letters, digits, `_` and `-`, at most 63 characters."""

    def label(value: str) -> str:
        return _LABEL.sub("-", value.lower())[:63]

    return {"asku_tenant": label(run.tenant), "asku_store": label(run.store)}


class PydanticAIRuntime:
    """Runs turns with a PydanticAI agent on any PydanticAI model."""

    def __init__(
        self,
        model: Model | str,
        *,
        max_requests: int = 8,
        max_tool_calls: int = 12,
        max_total_tokens: int = 200_000,
        timeout_seconds: float = 60.0,
        instrumentation: InstrumentationSettings | None = None,
        billing_labels: bool = False,
    ) -> None:
        """Use `model` within the per-turn limits. `instrumentation` enables OpenTelemetry spans;
        `billing_labels` adds per-tenant GCP labels (Vertex AI only)."""
        self._agent: Agent[None, str] = Agent(model, output_type=str, name=AGENT_NAME)
        if instrumentation is not None:
            self._agent.instrument = instrumentation
        self._limits = UsageLimits(
            request_limit=max_requests,
            tool_calls_limit=max_tool_calls,
            total_tokens_limit=max_total_tokens,
        )
        self._timeout = timeout_seconds
        self._labels = billing_labels

    async def stream(
        self,
        *,
        instructions: str,
        history: Sequence[Turn],
        message: str,
        tools: Sequence[ToolSpec],
        usage: Usage,
        run: RunInfo,
    ) -> AsyncIterator[str]:
        """Run one turn and yield reply text as it streams."""
        toolset = FunctionToolset([to_tool(spec) for spec in tools])
        settings = GoogleModelSettings(google_labels=billing_labels(run)) if self._labels else None
        try:
            async with self._agent.run_stream_events(
                message,
                instructions=instructions,
                message_history=to_history(history),
                toolsets=[toolset],
                usage_limits=self._limits,
                timeout=self._timeout,
                model_settings=settings,
                conversation_id=run.thread_id,
                run_id=run.request_id,
                metadata={"tenant": run.tenant, "store": run.store},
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
        except RunTimedOut as exc:
            raise TurnLimitExceeded(f"turn passed its {self._timeout:g}s deadline") from exc
        except UsageLimitExceeded as exc:
            raise TurnLimitExceeded(f"turn budget exceeded: {exc}", retryable=False) from exc
