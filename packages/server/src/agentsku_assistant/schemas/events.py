"""Server-Sent Events the widget receives during a turn, and their encoding."""

from typing import Annotated, Any, Literal

from pydantic import Field

from ..domain.models import (
    Cart,
    ReviewSummary,
    SizeAdvice,
)
from ..domain.suggestions import Suggestion
from .base import OptionalSafeUrl, SafeUrl, SourceLink, WireModel, _links
from .cards import CardAction, CardField, CartLineCard, ProductCard


class StatusEvent(WireModel):
    """A transient progress label."""

    type: Literal["status"] = "status"
    label: str


class TextDeltaEvent(WireModel):
    """A chunk of the assistant's reply."""

    type: Literal["text_delta"] = "text_delta"
    delta: str


class ProductCardsEvent(WireModel):
    """Products to render as cards."""

    type: Literal["product_cards"] = "product_cards"
    items: list[ProductCard]


class SizeAdviceEvent(WireModel):
    """A fit verdict and size recommendation."""

    type: Literal["size_advice"] = "size_advice"
    brand: str
    model: str
    verdict: str
    magnitude: str
    recommended_size: str | None
    notes: str
    sources: list[SourceLink]

    @classmethod
    def from_advice(cls, advice: SizeAdvice) -> SizeAdviceEvent:
        """The event for `advice`."""
        return cls(
            brand=advice.brand,
            model=advice.model,
            verdict=advice.verdict,
            magnitude=advice.magnitude,
            recommended_size=advice.recommended_size,
            notes=advice.notes,
            sources=_links(advice.sources),
        )


class ReviewSummaryEvent(WireModel):
    """A grounded review summary."""

    type: Literal["review_summary"] = "review_summary"
    brand: str
    model: str
    sentiment: str
    review_count_text: str | None
    pros: list[str]
    cons: list[str]
    sources: list[SourceLink]

    @classmethod
    def from_summary(cls, summary: ReviewSummary) -> ReviewSummaryEvent:
        """The event for `summary`."""
        return cls(
            brand=summary.brand,
            model=summary.model,
            sentiment=summary.sentiment,
            review_count_text=summary.review_count_text,
            pros=list(summary.pros),
            cons=list(summary.cons),
            sources=_links(summary.sources),
        )


class CartEvent(WireModel):
    """The shopper's cart at a store, with a link to check out there."""

    type: Literal["cart"] = "cart"
    store_domain: str
    lines: list[CartLineCard]
    subtotal: int | None
    total: int | None
    currency: str | None
    checkout_url: OptionalSafeUrl = None

    @classmethod
    def from_cart(cls, cart: Cart) -> CartEvent:
        """The card for `cart`."""
        return cls(
            store_domain=cart.store,
            lines=[
                CartLineCard(
                    variant_id=line.variant_id,
                    title=line.title or line.variant_id,
                    quantity=line.quantity,
                    unit_price=line.unit_price_minor,
                    currency=line.currency or cart.currency,
                )
                for line in cart.lines
            ],
            subtotal=cart.subtotal_minor,
            total=cart.total_minor,
            currency=cart.currency,
            checkout_url=cart.continue_url,
        )


class SupportEscalationEvent(WireModel):
    """The merchant's human-support call to action."""

    type: Literal["support_escalation"] = "support_escalation"
    label: str
    url: SafeUrl


class CardEvent(WireModel):
    """A generic card: any tool can show structured results with it, and the widget renders it
    without knowing the tool. Text is plain (the widget allows only **bold** and short lists).
    """

    type: Literal["card"] = "card"
    id: str | None = Field(default=None, max_length=128)
    """The tool's own id for what the card shows, echoed in `card_action` host events."""
    title: Annotated[str, Field(min_length=1, max_length=120)]
    subtitle: str = Field(default="", max_length=160)
    body: str = Field(default="", max_length=1000)
    image_url: OptionalSafeUrl = None
    badges: list[Annotated[str, Field(min_length=1, max_length=30)]] = Field(
        default_factory=list, max_length=4
    )
    fields: list[CardField] = Field(default_factory=list, max_length=8)
    actions: list[CardAction] = Field(default_factory=list, max_length=3)
    sources: list[SourceLink] = Field(default_factory=list, max_length=8)


class ErrorEvent(WireModel):
    """A failure the widget should show; `retryable` says whether resending may help."""

    type: Literal["error"] = "error"
    code: str
    message: str
    retryable: bool = False


class DoneEvent(WireModel):
    """The end of the stream."""

    type: Literal["done"] = "done"
    thread_id: str
    turn_id: str | None = None
    """This turn's id, which feedback on the reply names."""
    usage: dict[str, Any] = Field(default_factory=dict)
    suggestions: list[Suggestion] = Field(default_factory=list)
    """Quick replies, as codes the widget shows in the shopper's language."""


CARD_EVENTS = (
    ProductCardsEvent,
    CartEvent,
    SizeAdviceEvent,
    ReviewSummaryEvent,
    SupportEscalationEvent,
    CardEvent,
)
"""Events the widget renders as cards. Tools may emit these and `StatusEvent`, nothing else; the
widget's `CARD_TYPES` (protocol.ts) lists the same types."""


CARD_EVENT_TYPES = frozenset(model.model_fields["type"].default for model in CARD_EVENTS)


TOOL_EVENT_TYPES = CARD_EVENT_TYPES | {"status"}
"""Event types a tool may emit through `ctx.emit`."""


type Event = Annotated[
    StatusEvent
    | TextDeltaEvent
    | ProductCardsEvent
    | CartEvent
    | SizeAdviceEvent
    | ReviewSummaryEvent
    | SupportEscalationEvent
    | CardEvent
    | ErrorEvent
    | DoneEvent,
    Field(discriminator="type"),
]


def encode_sse(event: WireModel) -> bytes:
    """`event` as one SSE frame: its type as the event name and its camelCase JSON as data."""
    data = event.model_dump_json(by_alias=True, exclude={"type"})
    kind = getattr(event, "type", "message")
    return f"event: {kind}\ndata: {data}\n\n".encode()
