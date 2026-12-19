"""The FastAPI inbound adapter: chat over SSE, checkout handoff, widget config and files,
feedback, health, and this agent's UCP profile.

CORS is per tenant: a preflight can't carry the publishable key, so preflights are answered for
any origin, and every real request is checked against the tenant's Origin allowlist before any
work is done; only allowed origins get CORS headers back.
"""

from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from importlib import metadata

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from ..container import Container
from ..middleware.access import AccessDenied
from . import chat, checkout, feedback, status, widget
from .http import KEY_HEADER, REQUEST_ID_HEADER, container, cors, denied, request_id

type ContainerFactory = Callable[[AsyncExitStack], Awaitable[Container]]


def create_app(factory: ContainerFactory) -> FastAPI:
    """The ASGI app; `factory` builds the container at startup."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        async with AsyncExitStack() as stack:
            app.state.container = await factory(stack)
            yield

    app = FastAPI(
        title="AgentSKU Assistant",
        version=metadata.version("agentsku-assistant"),
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
    )
    app.middleware("http")(correlate)
    app.exception_handler(AccessDenied)(refuse)
    app.options("/v1/{path:path}")(preflight)
    for module in (status, widget, chat, checkout, feedback):
        app.include_router(module.router)
    return app


async def correlate(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Give every request an id, echoed in X-Request-ID and used as the agent run's id."""
    request.state.request_id = request_id(request.headers.get(REQUEST_ID_HEADER))
    response = await call_next(request)
    response.headers[REQUEST_ID_HEADER] = request.state.request_id
    return response


async def refuse(_request: Request, exc: AccessDenied) -> JSONResponse:
    """The JSON refusal for a request the access guard turned away."""
    return denied(exc)


async def preflight(request: Request) -> Response:
    """Answer CORS preflights; the real request enforces the tenant's origins."""
    headers = cors(request)
    if headers:
        headers |= {
            "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
            "Access-Control-Allow-Headers": f"Content-Type, {KEY_HEADER}",
            "Access-Control-Max-Age": str(container(request).settings.cors_max_age),
        }
    return Response(status_code=204, headers=headers)
