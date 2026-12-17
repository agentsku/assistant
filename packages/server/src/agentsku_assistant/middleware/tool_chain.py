"""The tool execution chain: composable layers wrapped around every tool handler.

Order, outermost first: telemetry → status emission → error normalization → timeout. A failing
tool never breaks the stream; the model receives a short error it can explain to the shopper.
"""

import asyncio
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import Any

from pydantic import BaseModel

from ..ports import PortError, ToolHandler, ToolSpec, Usage
from ..schemas import StatusEvent, WireModel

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


def wrap(specs: Sequence[ToolSpec], layers: Sequence[ToolLayer]) -> list[ToolSpec]:
    """`specs` with handlers wrapped in `layers`; the first layer is outermost."""
    wrapped: list[ToolSpec] = []
    for spec in specs:
        handler = spec.handler
        for layer in reversed(layers):
            handler = layer(spec, handler)
        wrapped.append(replace(spec, handler=handler))
    return wrapped
