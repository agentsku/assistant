"""Pre-checkout carts."""

from pydantic import BaseModel, Field


class CartLine(BaseModel, frozen=True):
    """One product variant in a store cart."""

    variant_id: str
    title: str = ""
    quantity: int = Field(ge=1)
    unit_price_minor: int | None = Field(default=None, ge=0)
    currency: str | None = None


class Cart(BaseModel, frozen=True):
    """A shopper's cart at a store, as the store prices it."""

    id: str
    store: str
    lines: tuple[CartLine, ...] = ()
    subtotal_minor: int | None = Field(default=None, ge=0)
    total_minor: int | None = Field(default=None, ge=0)
    currency: str | None = None
    continue_url: str | None = None
    """The store's page for the cart, where checkout continues."""
