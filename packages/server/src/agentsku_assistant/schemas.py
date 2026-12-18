"""The wire contract: typed SSE events and request bodies, camelCase on the wire.

Card payloads are URL-agnostic: every link is the canonical URL a store's UCP catalog returned,
and the URL fields themselves only accept https:// (an optional unsafe URL becomes None, a
required one is a validation error), so no tool can send the widget a script or downgraded link.
Amounts are integer ISO 4217 minor units, as in UCP; the widget formats them with
Intl.NumberFormat for the shopper's locale.

`CardEvent` is the generic card any tool can emit without a widget release; the other card
events are the polished built-in renderers.
"""

from typing import Annotated, Any, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel

from .domain.models import (
    Cart,
    MerchantConfig,
    PageContext,
    Product,
    ReviewSummary,
    SizeAdvice,
    Source,
)
from .domain.policies import safe_https_url
from .domain.suggestions import Suggestion


def _optional_url(value: str | None) -> str | None:
    """`value` when it is a safe https:// URL, else None."""
    return None if value is None else safe_https_url(value)


def _required_url(value: str) -> str:
    """`value` when it is a safe https:// URL, else a validation error."""
    url = safe_https_url(value)
    if url is None:
        raise ValueError("must be an https:// URL")
    return url


type OptionalSafeUrl = Annotated[str | None, AfterValidator(_optional_url)]
type SafeUrl = Annotated[str, AfterValidator(_required_url)]


class WireModel(BaseModel):
    """A camelCase wire model that also accepts snake_case names."""

    model_config = ConfigDict(
        alias_generator=to_camel, validate_by_name=True, validate_by_alias=True, frozen=True
    )


class SourceLink(WireModel):
    """A cited source."""

    title: str
    url: SafeUrl


def _links(sources: tuple[Source, ...]) -> list[SourceLink]:
    """Sources with safe https URLs only."""
    return [SourceLink(title=s.title, url=url) for s in sources if (url := safe_https_url(s.url))]


class SizeVariant(WireModel):
    """The variant to buy for one in-stock size."""

    size: str
    variant_id: str


class ProductCard(WireModel):
    """One product as the widget renders it."""

    id: str
    variant_id: str | None
    store_domain: str
    url: OptionalSafeUrl
    checkout_url: OptionalSafeUrl = None
    title: str
    brand: str
    price: int | None
    compare_at_price: int | None
    currency: str | None
    discount_pct: int | None
    image_url: OptionalSafeUrl
    image_urls: list[SafeUrl] = Field(default_factory=list)
    """Every image, for a gallery; `image_url` is the first."""
    rating: float | None = None
    """The average rating on a 1-5 scale."""
    rating_count: int | None = None
    sizes: list[str]
    size_variants: list[SizeVariant]
    badges: list[str]
    availability: str | None = None
    """How the shown variant ships when not from stock: "preorder" or "backorder" (or another
    status the store gave); None when it is in stock."""

    @classmethod
    def from_product(cls, product: Product) -> ProductCard:
        """The card for `product`, showing its cheapest in-stock variant."""
        lead = product.lead_variant
        discount = None
        if lead and lead.compare_at_minor and lead.compare_at_minor > lead.price_minor > 0:
            discount = round(
                100 * (lead.compare_at_minor - lead.price_minor) / lead.compare_at_minor
            )
        return cls(
            id=product.id,
            variant_id=lead.id if lead else None,
            store_domain=product.store_domain,
            url=product.url,
            title=product.title,
            brand=product.brand,
            price=lead.price_minor if lead else None,
            compare_at_price=lead.compare_at_minor if lead and discount else None,
            currency=lead.currency if lead else None,
            discount_pct=discount,
            image_url=product.image_url,
            image_urls=list(product.image_urls),
            rating=product.rating.out_of_five if product.rating else None,
            rating_count=product.rating.count if product.rating else None,
            sizes=list(product.in_stock_sizes()),
            size_variants=[
                SizeVariant(size=size, variant_id=vid)
                for size, vid in product.size_variants().items()
            ],
            badges=list(product.badges),
            availability=(
                lead.availability
                if lead and lead.in_stock and lead.availability not in {None, "in_stock"}
                else None
            ),
        )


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


class CartLineCard(WireModel):
    """One line of a cart card."""

    variant_id: str
    title: str
    quantity: int
    unit_price: int | None
    currency: str | None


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


type ShortText = Annotated[str, Field(min_length=1, max_length=40)]


class CardField(WireModel):
    """One label and value row on a generic card, e.g. "Delivery" / "2-4 days"."""

    label: ShortText
    value: Annotated[str, Field(min_length=1, max_length=200)]


class CardAction(WireModel):
    """A button on a generic card.

    `link` opens `url`; `message` sends `message` as the shopper's next message; `host` does
    nothing itself and exists for the host page, which receives it, by `name`, in its
    `card_action` event. Every kind reports `card_action` first, and the host may cancel the
    default with `preventDefault()`.
    """

    kind: Literal["link", "message", "host"]
    label: ShortText
    url: OptionalSafeUrl = None
    message: str | None = Field(default=None, min_length=1, max_length=300)
    name: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_.-]{0,63}$")

    @model_validator(mode="after")
    def _has_target(self) -> Self:
        """Each kind carries what it needs: an https URL, a message, or a name."""
        value, needs = {
            "link": (self.url, "an https url"),
            "message": (self.message, "a message"),
            "host": (self.name, "a name"),
        }[self.kind]
        if value is None:
            raise ValueError(f"a {self.kind} action needs {needs}")
        return self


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


class PublicAppearance(WireModel):
    """Appearance as the widget reads it."""

    mode: str
    accent: str | None
    position: str
    offset_bottom: int
    mobile_mode: str


class PublicBranding(WireModel):
    """Branding as the widget reads it."""

    logo_url: str | None
    launcher_icon_url: str | None
    show_powered_by: bool


class PublicLocalizedContent(WireModel):
    """The greeting and starter prompts in one language, as the widget reads them."""

    greeting: str
    starter_prompts: list[str]


class PublicContent(PublicLocalizedContent):
    """Content as the widget reads it: the default locale's, and other languages' by code."""

    locales: dict[str, PublicLocalizedContent]


class PublicConfig(WireModel):
    """GET /v1/config: the tenant's widget settings. The widget's only source of configuration."""

    store: str
    name: str
    locale: str
    appearance: PublicAppearance
    branding: PublicBranding
    content: PublicContent
    support: SourceLink | None

    @classmethod
    def from_merchant(cls, merchant: MerchantConfig) -> PublicConfig:
        """The public view of `merchant`; secrets and internals stay server-side."""
        widget = merchant.widget
        support = merchant.support
        return cls(
            store=merchant.store_domain,
            name=merchant.name or merchant.store_domain,
            locale=merchant.default_locale,
            appearance=PublicAppearance(**widget.appearance.model_dump()),
            branding=PublicBranding(**widget.branding.model_dump()),
            content=PublicContent(
                greeting=widget.content.greeting,
                starter_prompts=list(widget.content.starter_prompts),
                locales={
                    code: PublicLocalizedContent(
                        greeting=localized.greeting,
                        starter_prompts=list(localized.starter_prompts),
                    )
                    for code, localized in widget.content.locales.items()
                },
            ),
            support=SourceLink(title=support.label, url=support.url) if support else None,
        )
