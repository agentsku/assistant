"""What every route shares: the tenant behind a request, its origin and client address, CORS
headers, and the request id.

Routes call `admitted()` for the tenant and, with a guard's admission, its rate limit; an
`AccessDenied` it raises becomes the JSON refusal through the app's exception handler.
"""

import re
import secrets
from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import JSONResponse

from ..container import Container
from ..domain.models import MerchantConfig
from ..middleware.access import AccessDenied, AccessGuard, normalize_origin

KEY_HEADER = "X-AgentSKU-Key"
REQUEST_ID_HEADER = "X-Request-ID"
_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")

type Admission = Callable[[AccessGuard], Callable[[MerchantConfig, str], Awaitable[None]]]
"""Picks the guard's limit for a route, e.g. `lambda guard: guard.admit_checkout`."""


def container(request: Request) -> Container:
    """The application's wired services."""
    return request.app.state.container


def request_id(header: str | None) -> str:
    """The caller's X-Request-ID when well-formed (a proxy's, for end-to-end correlation),
    else a fresh one."""
    return header if header and _REQUEST_ID.match(header) else secrets.token_hex(8)


def client_ip(request: Request, trusted_hops: int) -> str:
    """The client address, read from X-Forwarded-For past `trusted_hops` reverse proxies."""
    peer = request.client.host if request.client else "unknown"
    if trusted_hops <= 0:
        return peer
    chain = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
    return chain[-trusted_hops] if len(chain) >= trusted_hops else peer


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


def cors(request: Request) -> dict[str, str]:
    """CORS headers allowing the request's origin, when it is an http(s) origin."""
    allowed = normalize_origin(request_origin(request))
    if allowed is None:
        return {}
    return {"Access-Control-Allow-Origin": allowed, "Vary": "Origin"}


def denied(exc: AccessDenied) -> JSONResponse:
    """The JSON refusal for `exc`."""
    return JSONResponse({"code": exc.code, "message": str(exc)}, status_code=exc.status)


async def admitted(
    request: Request, key: str | None, admission: Admission | None = None
) -> MerchantConfig:
    """The tenant for publishable `key` when the request's origin may use it and, with
    `admission`, within that limit for its client; else AccessDenied."""
    app = container(request)
    merchant = await app.guard.tenant(key, request_origin(request))
    if admission is not None:
        address = client_ip(request, app.settings.trusted_proxy_hops)
        await admission(app.guard)(merchant, address)
    return merchant
