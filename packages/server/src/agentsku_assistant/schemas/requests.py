"""Request and response bodies of the chat, checkout and feedback endpoints."""

from typing import Literal

from pydantic import Field

from ..domain.models import (
    PageContext,
)
from .base import WireModel


class ChatRequest(WireModel):
    """POST /v1/chat/stream."""

    message: str = Field(min_length=1, max_length=2000)
    thread_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{8,64}$")
    locale: str | None = Field(default=None, pattern=r"^(auto|[a-z]{2,3}(-[A-Za-z0-9]{2,8})*)$")
    page: PageContext | None = None
    """What the shopper is looking at on the host page (`AgentSKU.setContext`)."""


class FeedbackRequest(WireModel):
    """POST /v1/feedback: a shopper's thumbs up or down on one reply."""

    thread_id: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")
    turn_id: str = Field(pattern=r"^[A-Za-z0-9._-]{8,64}$")
    rating: Literal["up", "down"]


class CheckoutRequest(WireModel):
    """POST /v1/checkout: turn a product variant into a checkout destination."""

    store_domain: str = Field(min_length=1, max_length=253)
    product_id: str = Field(min_length=1, max_length=512)
    variant_id: str = Field(min_length=1, max_length=512)
    quantity: int = Field(default=1, ge=1, le=20)
    thread_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{8,64}$")
    """The shopper's conversation, so products land in one basket per store."""


class CheckoutResponse(WireModel):
    """Where to send the shopper, and which strategy produced it."""

    url: str
    strategy: str
