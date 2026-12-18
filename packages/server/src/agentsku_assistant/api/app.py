"""The FastAPI inbound adapter: chat over SSE, checkout handoff, widget config, health, and this
agent's UCP profile.

CORS is per tenant: a preflight can't carry the publishable key, so preflights are answered for
any origin, and every real request is checked against the tenant's Origin allowlist before any
work is done; only allowed origins get CORS headers back.
"""

import asyncio
import hmac
import logging
import re
import secrets
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Header, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse

from ..container import Container
from ..domain.models import Feedback, MerchantConfig
from ..middleware.access import AccessDenied, normalize_origin
from ..ports import CheckoutTarget, PortError
from ..schemas import (
    ChatRequest,
    CheckoutRequest,
    CheckoutResponse,
    ErrorEvent,
    FeedbackRequest,
    PublicConfig,
    encode_sse,
)

type ContainerFactory = Callable[[AsyncExitStack], Awaitable[Container]]

log = logging.getLogger(__name__)

KEY_HEADER = "X-AgentSKU-Key"
REQUEST_ID_HEADER = "X-Request-ID"
_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
PROBE_TIMEOUT_SECONDS = 2.0


def request_id(header: str | None) -> str:
    """The caller's X-Request-ID when well-formed (a proxy's, for end-to-end correlation),
    else a fresh one."""
    return header if header and _REQUEST_ID.match(header) else secrets.token_hex(8)


async def probe(check: Callable[[], Awaitable[bool]]) -> bool:
    """One readiness check: False when it fails, raises or takes too long."""
    try:
        async with asyncio.timeout(PROBE_TIMEOUT_SECONDS):
            return await check()
    except Exception:
        log.warning("readiness check failed", exc_info=True)
        return False


def client_ip(request: Request, trusted_hops: int) -> str:
    """The client address, read from X-Forwarded-For past `trusted_hops` reverse proxies."""
    peer = request.client.host if request.client else "unknown"
    if trusted_hops <= 0:
        return peer
    chain = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
    return chain[-trusted_hops] if len(chain) >= trusted_hops else peer


HEARTBEAT = b": ping\n\n"
"""An SSE comment. Clients ignore it; proxies (Cloudflare cuts idle responses after ~100 s) see
bytes flowing while a slow tool such as grounded research runs."""


async def with_heartbeat[T](source: AsyncIterator[T], interval: float) -> AsyncGenerator[T | None]:
    """Items from `source`, with None whenever `interval` seconds pass without one.

    The pending read runs as a task that is awaited, never cancelled, on a heartbeat, so the
    source generator is not interrupted mid-step; it is closed if the consumer stops early.
    """
    iterator = aiter(source)
    pending: asyncio.Task[T] | None = None
    try:
        while True:
            pending = pending or asyncio.ensure_future(anext(iterator))
            done, _ = await asyncio.wait({pending}, timeout=interval)
            if not done:
                yield None
                continue
            try:
                item = pending.result()
            except StopAsyncIteration:
                pending = None
                return
            pending = None
            yield item
    finally:
        if pending is not None:
            pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)
        closer = getattr(iterator, "aclose", None)
        if closer is not None:
            await closer()


WIDGET_FILE = re.compile(r"^((loader|widget\.[A-Za-z0-9_-]+)\.js|assistant-mark\.svg)$")
"""The only names served from the widget directory, so no path can escape it."""


def widget_response(directory: Path, name: str, accept_encoding: str) -> Response:
    """A built widget file with its caching policy, gzipped when the client accepts it.

    loader.js and the Assistant mark are cached for 5 minutes so changes roll out quickly; hashed
    widget files never change, so they are immutable. The SVG gets a no-script CSP in case it is
    opened directly. `Access-Control-Allow-Origin: *` is required because the loader fetches
    the widget with crossorigin="anonymous" from the merchant's page.
    """
    if not WIDGET_FILE.match(name):
        return Response(status_code=404)
    path = directory / name
    if not path.is_file():
        return Response(status_code=404)
    svg = name.endswith(".svg")
    media_type = "image/svg+xml" if svg else "text/javascript"
    headers = {
        "Cache-Control": "public, max-age=31536000, immutable"
        if name.startswith("widget.")
        else "public, max-age=300, stale-while-revalidate=86400",
        "Access-Control-Allow-Origin": "*",
        "Cross-Origin-Resource-Policy": "cross-origin",
        "X-Content-Type-Options": "nosniff",
        "Vary": "Accept-Encoding",
    }
    if svg:
        headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'"
    gz = path.with_name(name + ".gz")
    if "gzip" in accept_encoding and gz.is_file():
        return FileResponse(
            gz,
            media_type=media_type,
            headers=headers | {"Content-Encoding": "gzip"},
        )
    return FileResponse(path, media_type=media_type, headers=headers)


def request_origin(request: Request) -> str | None:
    """The page origin the request comes from: the Origin header, else the Referer's origin.

    Browsers omit Origin on same-origin GET requests (the widget's config fetch when it is served
    from the store's own domain), so the Referer, which the widget sends with
    `referrerPolicy: "origin"`, stands in. Either way only browsers are constrained by this check;
    rate limits and quotas are what bound non-browser clients.
    """
    origin = request.headers.get("origin")
    if origin:
        return origin
    referer = request.headers.get("referer")
    if not referer:
        return None
    try:
        parts = urlsplit(referer)
    except ValueError:
        return None
    if not parts.scheme or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}"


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

    @app.middleware("http")
    async def correlate(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """Give every request an id, echoed in X-Request-ID and used as the agent run's id."""
        request.state.request_id = request_id(request.headers.get(REQUEST_ID_HEADER))
        response = await call_next(request)
        response.headers[REQUEST_ID_HEADER] = request.state.request_id
        return response

    async def tenant(request: Request, key: str | None) -> MerchantConfig:
        return await container(request).guard.tenant(key, request_origin(request))

    @app.options("/v1/{path:path}")
    async def preflight(request: Request) -> Response:
        """Answer CORS preflights; the real request enforces the tenant's origins."""
        headers = _cors(request_origin(request))
        if headers:
            headers |= {
                "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
                "Access-Control-Allow-Headers": f"Content-Type, {KEY_HEADER}",
                "Access-Control-Max-Age": str(container(request).settings.cors_max_age),
            }
        return Response(status_code=204, headers=headers)

    @app.api_route("/widget/{name}", methods=["GET", "HEAD"])
    async def widget(request: Request, name: str) -> Response:
        """The embeddable widget: loader.js and the hashed bundle it loads."""
        directory = container(request).settings.widget_dir
        if directory is None:
            return Response(status_code=404)
        return widget_response(directory, name, request.headers.get("accept-encoding", ""))

    @app.get("/v1/health")
    async def health() -> dict[str, str]:
        """Liveness: the process is serving."""
        return {"status": "ok"}

    @app.get("/v1/ready")
    async def ready(request: Request) -> JSONResponse:
        """Readiness: every probe (Redis, agents loaded) passes, so this replica can take
        traffic. `chat` reports whether a model is configured; without one the replica is still
        ready, and chat answers 503."""
        app_container = container(request)
        names = list(app_container.probes)
        results = await asyncio.gather(*(probe(app_container.probes[n]) for n in names))
        checks = dict(zip(names, results, strict=True))
        ok = all(results)
        return JSONResponse(
            {"status": "ready" if ok else "unavailable", "checks": checks}
            | {"chat": app_container.chat is not None},
            status_code=200 if ok else 503,
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/.well-known/ucp")
    async def ucp_profile(request: Request) -> JSONResponse:
        """This agent's UCP profile, which stores fetch to identify the caller."""
        return JSONResponse(
            container(request).agent_profile, headers={"Cache-Control": "public, max-age=3600"}
        )

    @app.get("/v1/config")
    async def config(request: Request, key: str) -> Response:
        """The tenant's widget settings: the widget's only configuration source."""
        origin = request_origin(request)
        try:
            merchant = await tenant(request, key)
        except AccessDenied as exc:
            return _denied(exc)
        return JSONResponse(
            PublicConfig.from_merchant(merchant).model_dump(by_alias=True),
            headers=_cors(origin) | {"Cache-Control": "public, max-age=300"},
        )

    @app.post("/v1/chat/stream")
    async def chat(
        request: Request,
        body: ChatRequest,
        key: str | None = Header(default=None, alias=KEY_HEADER),
    ) -> Response:
        """Stream one assistant turn as Server-Sent Events."""
        origin = request_origin(request)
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
                async for frame in with_heartbeat(
                    service.stream(merchant, body, request.state.request_id),
                    app_container.settings.sse_heartbeat_seconds,
                ):
                    yield HEARTBEAT if frame is None else encode_sse(frame)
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
        origin = request_origin(request)
        app_container = container(request)
        try:
            merchant = await tenant(request, key)
            await app_container.guard.admit_checkout(
                merchant, client_ip(request, app_container.settings.trusted_proxy_hops)
            )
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
            tenant=merchant.publishable_key,
            thread_id=body.thread_id,
        )
        try:
            url, strategy = await app_container.checkout.checkout(merchant, target)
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

    @app.post("/v1/feedback")
    async def feedback(
        request: Request,
        body: FeedbackRequest,
        key: str | None = Header(default=None, alias=KEY_HEADER),
    ) -> Response:
        """A shopper's thumbs up or down on one reply. Only ids and the rating are kept."""
        origin = request_origin(request)
        app_container = container(request)
        try:
            merchant = await tenant(request, key)
            await app_container.guard.admit_feedback(
                merchant, client_ip(request, app_container.settings.trusted_proxy_hops)
            )
        except AccessDenied as exc:
            return _denied(exc)
        entry = Feedback(
            thread_id=body.thread_id, turn_id=body.turn_id, rating=body.rating, at=datetime.now(UTC)
        )
        try:
            await app_container.feedback.record(merchant.publishable_key, entry)
        except Exception:
            log.exception("feedback store unavailable")
            return JSONResponse(
                {"code": "unavailable", "message": "Feedback couldn't be saved."},
                status_code=503,
                headers=_cors(origin),
            )
        return Response(status_code=204, headers=_cors(origin))

    @app.get("/internal/v1/feedback")
    async def feedback_summary(
        request: Request, key: str, authorization: str | None = Header(default=None)
    ) -> Response:
        """A tenant's reply ratings: counts and the latest 100. Needs the admin token."""
        admin = container(request).settings.admin_token
        if admin is None:
            return Response(status_code=404)
        expected = f"Bearer {admin.get_secret_value()}"
        if not authorization or not hmac.compare_digest(authorization, expected):
            return JSONResponse({"code": "unauthorized"}, status_code=401)
        summary = await container(request).feedback.summary(key)
        return JSONResponse(
            {
                "up": summary.up,
                "down": summary.down,
                "recent": [f.model_dump(mode="json", by_alias=True) for f in summary.recent],
            },
            headers={"Cache-Control": "no-store"},
        )

    return app
