"""The parts cards are built from: products, sizes, cart lines, fields and actions."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from ..domain.models import (
    Product,
)
from .base import OptionalSafeUrl, SafeUrl, ShortText, WireModel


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


class CartLineCard(WireModel):
    """One line of a cart card."""

    variant_id: str
    title: str
    quantity: int
    unit_price: int | None
    currency: str | None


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
