"""The tool execution chain: composable layers wrapped around every tool handler, built-in or
plugin, so the guarantees here hold whichever tool runs.

Order, outermost first: hooks → telemetry → status emission → error normalization → result
checks → timeout. A failing tool never breaks the stream; the model receives a short error it can
explain to the shopper. `guard_emit` wraps the turn's event sink so tools can only send card and
status events, never reply text or stream control events.
"""

import asyncio
import json
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import Any

from pydantic import BaseModel

from ..domain.models import MerchantConfig
from ..hooks import Hooks, ToolCall
from ..ports import PortError, ToolHandler, ToolSpec, Usage
from ..schemas import TOOL_EVENT_TYPES, StatusEvent, WireModel

MAX_RESULT_CHARS = 32_000
"""The largest tool result, as JSON, handed to the model."""


class EventNotAllowed(TypeError):
    """A tool emitted something other than a status or card event."""


def guard_emit(emit: Callable[[WireModel], None]) -> Callable[[WireModel], None]:
    """`emit` restricted to `TOOL_EVENT_TYPES`: status and the card events the widget renders.
    Reply text, errors and `done` belong to the orchestrator, and any other type would be
    dropped by the widget, so both are rejected.
    """

    def guarded(event: WireModel) -> None:
        kind = getattr(event, "type", None)
        if not isinstance(event, WireModel) or kind not in TOOL_EVENT_TYPES:
            raise EventNotAllowed(
                f"tools may emit only {sorted(TOOL_EVENT_TYPES)} events, not {kind or event!r}"
            )
        emit(event)

    return guarded


def to_json(result: Any) -> tuple[Any, int]:
    """`result` as plain JSON data (pydantic models dumped) and its size in JSON characters.
    Raises TypeError or ValueError when it isn't JSON-serializable.
    """
    if isinstance(result, BaseModel):
        result = result.model_dump(mode="json")
    return result, len(json.dumps(result))


log = logging.getLogger(__name__)

type ToolLayer = Callable[[ToolSpec, ToolHandler], ToolHandler]


def timeout_layer(spec: ToolSpec, call: ToolHandler) -> ToolHandler:
    """Cancel the tool after `spec.timeout_seconds`."""

    async def run(args: BaseModel) -> Any:
        async with asyncio.timeout(spec.timeout_seconds):
            return await call(args)

    return run


def error_layer(spec: ToolSpec, call: ToolHandler) -> ToolHandler:
    """Turn failures into a short error result for the model instead of an exception."""

    async def run(args: BaseModel) -> Any:
        try:
            return await call(args)
        except TimeoutError:
            log.warning("tool %s timed out", spec.name)
            return {"error": "This took too long. Tell the shopper and offer to try again."}
        except PortError as exc:
            log.warning("tool %s failed: %s", spec.name, exc)
            hint = "Offer to try again." if exc.retryable else "Do not retry."
            return {"error": f"The service is unavailable right now. {hint}"}
        except Exception:
            log.exception("tool %s crashed", spec.name)
            return {"error": "Something went wrong with this lookup."}

    return run


def result_layer(spec: ToolSpec, call: ToolHandler) -> ToolHandler:
    """Hand the model plain JSON: pydantic models are dumped, anything unserializable or larger
    than `MAX_RESULT_CHARS` becomes an error result.
    """

    async def run(args: BaseModel) -> Any:
        raw = await call(args)
        try:
            result, size = to_json(raw)
        except TypeError, ValueError:
            log.exception("tool %s returned a result that isn't JSON", spec.name)
            return {"error": "This lookup returned unreadable data."}
        if size > MAX_RESULT_CHARS:
            log.error("tool %s returned %d characters", spec.name, size)
            return {"error": "This lookup returned too much data; ask a narrower question."}
        return result

    return run


def hook_layer(hooks: Hooks, merchant: MerchantConfig, thread_id: str) -> ToolLayer:
    """Report each finished call to `hooks.after_tool`."""

    def layer(spec: ToolSpec, call: ToolHandler) -> ToolHandler:
        if not len(hooks):
            return call

        async def run(args: BaseModel) -> Any:
            started = time.perf_counter()
            result = await call(args)
            await hooks.after_tool(
                ToolCall(
                    merchant=merchant,
                    thread_id=thread_id,
                    name=spec.name,
                    args=args.model_dump(mode="json"),
                    result=result,
                    elapsed_ms=(time.perf_counter() - started) * 1000,
                )
            )
            return result

        return run

    return layer


def status_layer(emit: Callable[[WireModel], None]) -> ToolLayer:
    """Emit the tool's status label before it runs."""

    def layer(spec: ToolSpec, call: ToolHandler) -> ToolHandler:
        if not spec.status_label:
            return call
        label = spec.status_label

        async def run(args: BaseModel) -> Any:
            emit(StatusEvent(label=label))
            return await call(args)

        return run

    return layer


def telemetry_layer(usage: Usage) -> ToolLayer:
    """Count tool calls and log each one's duration."""

    def layer(spec: ToolSpec, call: ToolHandler) -> ToolHandler:
        async def run(args: BaseModel) -> Any:
            usage.tool_calls += 1
            started = time.perf_counter()
            try:
                return await call(args)
            finally:
                elapsed = (time.perf_counter() - started) * 1000
                log.info("tool %s took %.0f ms", spec.name, elapsed)
                timings = usage.extra.setdefault("tool_ms", {})
                timings[spec.name] = round(timings.get(spec.name, 0) + elapsed)

        return run

    return layer


def tool_layers(
    emit: Callable[[WireModel], None], usage: Usage, *, outer: Sequence[ToolLayer] = ()
) -> list[ToolLayer]:
    """The chain every tool runs in, outermost first: `outer` (hooks, in the orchestrator), then
    telemetry, status, error normalization, result checks and the timeout. The orchestrator and
    the test kit's harness both use it, so tools are tested under the production chain.
    """
    return [
        *outer,
        telemetry_layer(usage),
        status_layer(emit),
        error_layer,
        result_layer,
        timeout_layer,
    ]


def wrap(specs: Sequence[ToolSpec], layers: Sequence[ToolLayer]) -> list[ToolSpec]:
    """`specs` with handlers wrapped in `layers`; the first layer is outermost."""
    wrapped: list[ToolSpec] = []
    for spec in specs:
        handler = spec.handler
        for layer in reversed(layers):
            handler = layer(spec, handler)
        wrapped.append(replace(spec, handler=handler))
    return wrapped
