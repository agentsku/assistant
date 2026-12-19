"""The widget's settings and the chat stream."""

from collections.abc import AsyncIterator

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from ..schemas import ChatRequest, ErrorEvent, PublicConfig, encode_sse
from .http import KEY_HEADER, admitted, container, cors
from .sse import HEARTBEAT, with_heartbeat

router = APIRouter()


@router.get("/v1/config")
async def config(request: Request, key: str) -> Response:
    """The tenant's widget settings: the widget's only configuration source."""
    merchant = await admitted(request, key)
    return JSONResponse(
        PublicConfig.from_merchant(merchant).model_dump(by_alias=True),
        headers=cors(request) | {"Cache-Control": "public, max-age=300"},
    )


@router.post("/v1/chat/stream")
async def chat(
    request: Request, body: ChatRequest, key: str | None = Header(default=None, alias=KEY_HEADER)
) -> Response:
    """Stream one assistant turn as Server-Sent Events."""
    merchant = await admitted(request, key, lambda guard: guard.admit)
    app = container(request)
    service = app.chat
    if service is None:
        return JSONResponse(
            {"code": "unavailable", "message": "The assistant is not configured."},
            status_code=503,
            headers=cors(request),
        )
    events = service.stream(merchant, body, request.state.request_id)

    async def frames() -> AsyncIterator[bytes]:
        try:
            async for frame in with_heartbeat(events, app.settings.sse_heartbeat_seconds):
                yield HEARTBEAT if frame is None else encode_sse(frame)
        except Exception:
            yield encode_sse(ErrorEvent(code="internal", message="Something went wrong."))
            raise

    return StreamingResponse(
        frames(),
        media_type="text/event-stream",
        headers=cors(request)
        | {"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )
