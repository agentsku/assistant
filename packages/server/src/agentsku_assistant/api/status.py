"""Liveness, readiness and this agent's UCP profile."""

import asyncio
import logging
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from .http import container

log = logging.getLogger(__name__)
router = APIRouter()

PROBE_TIMEOUT_SECONDS = 2.0


async def probe(check: Callable[[], Awaitable[bool]]) -> bool:
    """One readiness check: False when it fails, raises or takes too long."""
    try:
        async with asyncio.timeout(PROBE_TIMEOUT_SECONDS):
            return await check()
    except Exception:
        log.warning("readiness check failed", exc_info=True)
        return False


@router.get("/v1/health")
async def health() -> dict[str, str]:
    """Liveness: the process is serving."""
    return {"status": "ok"}


@router.get("/v1/ready")
async def ready(request: Request) -> JSONResponse:
    """Readiness: every probe (Redis, agents loaded) passes, so this replica can take traffic.
    `chat` reports whether a model is configured; without one the replica is still ready, and
    chat answers 503."""
    app = container(request)
    names = list(app.probes)
    results = await asyncio.gather(*(probe(app.probes[n]) for n in names))
    ok = all(results)
    return JSONResponse(
        {
            "status": "ready" if ok else "unavailable",
            "checks": dict(zip(names, results, strict=True)),
            "chat": app.chat is not None,
        },
        status_code=200 if ok else 503,
        headers={"Cache-Control": "no-store"},
    )


@router.get("/.well-known/ucp")
async def ucp_profile(request: Request) -> JSONResponse:
    """This agent's UCP profile, which stores fetch to identify the caller."""
    return JSONResponse(
        container(request).agent_profile, headers={"Cache-Control": "public, max-age=3600"}
    )
