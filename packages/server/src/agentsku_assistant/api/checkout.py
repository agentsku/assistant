"""The checkout handoff: where to send the shopper to buy a variant."""

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse, Response

from ..ports import CheckoutTarget, PortError
from ..schemas import CheckoutRequest, CheckoutResponse
from .http import KEY_HEADER, admitted, container, cors

router = APIRouter()


@router.post("/v1/checkout")
async def checkout(
    request: Request,
    body: CheckoutRequest,
    key: str | None = Header(default=None, alias=KEY_HEADER),
) -> Response:
    """The best checkout strategy the store supports, for one variant."""
    merchant = await admitted(request, key, lambda guard: guard.admit_checkout)
    if body.store_domain not in {merchant.store_domain, *merchant.connected_stores}:
        return JSONResponse(
            {"code": "store_not_allowed", "message": "Unknown store."},
            status_code=400,
            headers=cors(request),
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
        url, strategy = await container(request).checkout.checkout(merchant, target)
    except PortError as exc:
        return JSONResponse(
            {"code": "checkout_unavailable", "message": "Checkout is unavailable right now."},
            status_code=503 if exc.retryable else 422,
            headers=cors(request),
        )
    return JSONResponse(
        CheckoutResponse(url=url, strategy=strategy).model_dump(by_alias=True),
        headers=cors(request),
    )
