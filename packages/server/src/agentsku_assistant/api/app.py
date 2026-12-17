"""The FastAPI inbound adapter: chat over SSE, checkout handoff, widget config, health, and this
agent's UCP profile.

CORS is per tenant: a preflight can't carry the publishable key, so preflights are answered for
any origin, and every real request is checked against the tenant's Origin allowlist before any
work is done; only allowed origins get CORS headers back.
"""

from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from ..container import Container
from ..domain.models import MerchantConfig
from ..domain.policies import safe_https_url
from ..middleware.access import AccessDenied, normalize_origin
from ..ports import CheckoutTarget, PortError
from ..schemas import (
    ChatRequest,
    CheckoutRequest,
    CheckoutResponse,
    ErrorEvent,
    PublicConfig,
    SourceLink,
    encode_sse,
)

type ContainerFactory = Callable[[AsyncExitStack], Awaitable[Container]]

KEY_HEADER = "X-AgentSKU-Key"


def client_ip(request: Request, trusted_hops: int) -> str:
    """The client address, read from X-Forwarded-For past `trusted_hops` reverse proxies."""
    peer = request.client.host if request.client else "unknown"
    if trusted_hops <= 0:
        return peer
    chain = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
    return chain[-trusted_hops] if len(chain) >= trusted_hops else peer


def _cors(origin: str | None) -> dict[str, str]:
    """CORS headers allowing `origin`."""
    allowed = normalize_origin(origin)
    if allowed is None:
        return {}
    return {"Access-Control-Allow-Origin": allowed, "Vary": "Origin"}


def _denied(exc: AccessDenied) -> JSONResponse:
    """The JSON error for a refused request."""
    return JSONResponse({"code": exc.code, "message": str(exc)}, status_code=exc.status)


def create_app(factory: ContainerFactory) -> FastAPI:
    """The ASGI app; `factory` builds the container at startup."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        async with AsyncExitStack() as stack:
            app.state.container = await factory(stack)
            yield

    app = FastAPI(
        title="AgentSKU Assistant",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
    )

    def container(request: Request) -> Container:
        return request.app.state.container

    async def tenant(request: Request, key: str | None) -> MerchantConfig:
        return await container(request).guard.tenant(key, request.headers.get("origin"))

    @app.options("/v1/{path:path}")
    async def preflight(request: Request) -> Response:
        """Answer CORS preflights; the real request enforces the tenant's origins."""
        headers = _cors(request.headers.get("origin"))
        if headers:
            headers |= {
                "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
                "Access-Control-Allow-Headers": f"Content-Type, {KEY_HEADER}",
                "Access-Control-Max-Age": str(container(request).settings.cors_max_age),
            }
        return Response(status_code=204, headers=headers)

    @app.get("/v1/health")
    async def health() -> dict[str, str]:
        """Liveness."""
        return {"status": "ok"}

    @app.get("/.well-known/ucp")
    async def ucp_profile(request: Request) -> JSONResponse:
        """This agent's UCP profile, which stores fetch to identify the caller."""
        return JSONResponse(
            container(request).agent_profile, headers={"Cache-Control": "public, max-age=3600"}
        )

    @app.get("/v1/config")
    async def config(request: Request, key: str) -> Response:
        """Remote tenant config for the widget's config pipeline."""
        origin = request.headers.get("origin")
        try:
            merchant = await tenant(request, key)
        except AccessDenied as exc:
            return _denied(exc)
        support = merchant.support
        support_url = safe_https_url(str(support.url)) if support else None
        body = PublicConfig(
            store=merchant.store_domain,
            name=merchant.name or merchant.store_domain,
            locale=merchant.default_locale,
            theme=merchant.theme,
            support=SourceLink(title=support.label, url=support_url)
            if support and support_url
            else None,
        )
        return JSONResponse(
            body.model_dump(by_alias=True),
            headers=_cors(origin) | {"Cache-Control": "public, max-age=300"},
        )

    @app.post("/v1/chat/stream")
    async def chat(
        request: Request,
        body: ChatRequest,
        key: str | None = Header(default=None, alias=KEY_HEADER),
    ) -> Response:
        """Stream one assistant turn as Server-Sent Events."""
        origin = request.headers.get("origin")
        app_container = container(request)
        try:
            merchant = await tenant(request, key)
            await app_container.guard.admit(
                merchant, client_ip(request, app_container.settings.trusted_proxy_hops)
            )
        except AccessDenied as exc:
            return _denied(exc)
        service = app_container.chat
        if service is None:
            return JSONResponse(
                {"code": "unavailable", "message": "The assistant is not configured."},
                status_code=503,
                headers=_cors(origin),
            )

        async def frames() -> AsyncIterator[bytes]:
            try:
                async for event in service.stream(merchant, body):
                    yield encode_sse(event)
            except Exception:
                yield encode_sse(ErrorEvent(code="internal", message="Something went wrong."))
                raise

        return StreamingResponse(
            frames(),
            media_type="text/event-stream",
            headers=_cors(origin)
            | {"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
        )

    @app.post("/v1/checkout")
    async def checkout(
        request: Request,
        body: CheckoutRequest,
        key: str | None = Header(default=None, alias=KEY_HEADER),
    ) -> Response:
        """Where to send the shopper to buy a variant: the best checkout strategy the store supports."""
        origin = request.headers.get("origin")
        try:
            merchant = await tenant(request, key)
        except AccessDenied as exc:
            return _denied(exc)
        if body.store_domain not in {merchant.store_domain, *merchant.connected_stores}:
            return JSONResponse(
                {"code": "store_not_allowed", "message": "Unknown store."},
                status_code=400,
                headers=_cors(origin),
            )
        target = CheckoutTarget(
            store=body.store_domain,
            product_id=body.product_id,
            variant_id=body.variant_id,
            quantity=body.quantity,
        )
        try:
            url, strategy = await container(request).checkout.checkout(target)
        except PortError as exc:
            return JSONResponse(
                {"code": "checkout_unavailable", "message": "Checkout is unavailable right now."},
                status_code=503 if exc.retryable else 422,
                headers=_cors(origin),
            )
        return JSONResponse(
            CheckoutResponse(url=url, strategy=strategy).model_dump(by_alias=True),
            headers=_cors(origin),
        )

    return app
