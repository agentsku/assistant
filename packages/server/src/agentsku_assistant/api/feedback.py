"""Shoppers' ratings of replies, and the internal summary of them."""

import hmac
import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse, Response

from ..domain.models import Feedback
from ..schemas import FeedbackRequest
from .http import KEY_HEADER, admitted, container, cors

log = logging.getLogger(__name__)
router = APIRouter()


@router.post("/v1/feedback")
async def feedback(
    request: Request,
    body: FeedbackRequest,
    key: str | None = Header(default=None, alias=KEY_HEADER),
) -> Response:
    """A shopper's thumbs up or down on one reply. Only ids and the rating are kept."""
    merchant = await admitted(request, key, lambda guard: guard.admit_feedback)
    entry = Feedback(
        thread_id=body.thread_id, turn_id=body.turn_id, rating=body.rating, at=datetime.now(UTC)
    )
    try:
        await container(request).feedback.record(merchant.publishable_key, entry)
    except Exception:
        log.exception("feedback store unavailable")
        return JSONResponse(
            {"code": "unavailable", "message": "Feedback couldn't be saved."},
            status_code=503,
            headers=cors(request),
        )
    return Response(status_code=204, headers=cors(request))


@router.get("/internal/v1/feedback")
async def feedback_summary(
    request: Request, key: str, authorization: str | None = Header(default=None)
) -> Response:
    """A tenant's reply ratings: counts and the latest 100. Needs the admin token; without one
    configured the endpoint doesn't exist."""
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
