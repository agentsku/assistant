"""Traces and error reports: OpenTelemetry for the API, Redis, UCP and the agent; Sentry for errors.

Both are off unless configured. Tracing (`ASKU_TRACING`) exports OTLP over HTTP to the endpoint in
the standard `OTEL_EXPORTER_OTLP_*` variables, so Logfire, Grafana Tempo, Jaeger, Honeycomb or any
collector works. Shopper text stays out of traces unless `ASKU_TRACE_CONTENT` is set, and out of
Sentry always: request bodies, prompts, replies and stack variables are never collected.
"""

import logging
from typing import TYPE_CHECKING

import sentry_sdk
from fastapi import FastAPI
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.redis import RedisInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter
from pydantic_ai.models.instrumented import InstrumentationSettings

from ..settings import Settings

if TYPE_CHECKING:
    from sentry_sdk._types import DataCollectionUserOptions

log = logging.getLogger(__name__)

SERVICE_NAME = "agentsku-assistant"


def agent_instrumentation(settings: Settings) -> InstrumentationSettings | None:
    """PydanticAI span settings: agent runs, model requests and tool calls, with prompts,
    replies and tool payloads only when `trace_content` is on."""
    if not settings.tracing:
        return None
    return InstrumentationSettings(
        include_content=settings.trace_content,
        include_binary_content=False,
        include_message_history=settings.trace_content,
    )


def configure_tracing(
    settings: Settings, app: FastAPI | None = None, exporter: SpanExporter | None = None
) -> TracerProvider | None:
    """Install the global tracer provider and instrument FastAPI (when `app` is given) and Redis.
    `exporter` defaults to OTLP over HTTP. None when tracing is off."""
    if not settings.tracing:
        return None
    provider = TracerProvider(
        resource=Resource.create(
            {"service.name": SERVICE_NAME, "deployment.environment.name": settings.environment}
        )
    )
    provider.add_span_processor(BatchSpanProcessor(exporter or OTLPSpanExporter()))
    trace.set_tracer_provider(provider)
    RedisInstrumentor().instrument(tracer_provider=provider)
    if app is not None:
        FastAPIInstrumentor.instrument_app(
            app, tracer_provider=provider, excluded_urls="/v1/health,/v1/ready,/widget/.*"
        )
    log.info("tracing enabled for %s", settings.environment)
    return provider


SENTRY_DATA_COLLECTION: DataCollectionUserOptions = {
    "user_info": False,
    "cookies": {"mode": "off"},
    "http_bodies": [],
    "gen_ai": {"inputs": False, "outputs": False},
    "mcp": {"inputs": False, "outputs": False},
    "stack_frame_variables": False,
}
"""What Sentry may collect. Its defaults include prompts and replies (gen_ai), HTTP bodies, user
info and stack-frame variables, any of which can hold shopper messages; all are off. Headers and
query strings keep Sentry's denylist of sensitive names."""


def configure_errors(settings: Settings) -> bool:
    """Start Sentry when a DSN is set; True when it was started."""
    if settings.sentry_dsn is None:
        return False
    sentry_sdk.init(
        dsn=settings.sentry_dsn.get_secret_value(),
        environment=settings.environment,
        data_collection=SENTRY_DATA_COLLECTION,
        max_request_body_size="never",
        traces_sample_rate=0,
    )
    return True
