"""Products, searches and pages of results from a store's UCP catalog."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, JsonValue, StringConstraints

from .base import CountryCode, Locale


class ProductVariant(BaseModel, frozen=True):
    """One purchasable variant of a product."""

    id: str
    title: str = ""
    options: dict[str, str] = Field(default_factory=dict)
    """Option values by lowercased option name, e.g. {"size": "43", "color": "Black"}."""
    price_minor: int = Field(ge=0)
    compare_at_minor: int | None = Field(default=None, ge=0)
    currency: str
    in_stock: bool = True
    availability: str | None = None
    """The store's availability status, e.g. "preorder" or "backorder" for a variant that can be
    bought but ships later; None when the store gave none."""


class StorePolicy(BaseModel, frozen=True):
    """A term a store sells a product on, from the UCP `policies` of its catalog response: return
    or warranty terms, or the store's own kind (e.g. customs)."""

    type: str
    """Reverse-DNS policy type, e.g. "dev.ucp.shopping.policy.return"."""
    terms: str
    """The store's summary of the terms, as text without links."""

    @property
    def kind(self) -> str:
        """The type without UCP's prefix: "return", "warranty", or the store's own full type."""
        return self.type.removeprefix("dev.ucp.shopping.policy.")


class ProductRating(BaseModel, frozen=True):
    """A product's average rating on the store's scale, and how many ratings it averages."""

    value: float = Field(ge=0)
    scale_min: float = 1.0
    scale_max: float = Field(gt=0)
    count: int | None = Field(default=None, ge=0)

    @property
    def out_of_five(self) -> float:
        """The rating on a 1-5 scale, rounded to one decimal, to compare across stores."""
        span = self.scale_max - self.scale_min
        if span <= 0:
            return 0.0
        return round(1 + 4 * (self.value - self.scale_min) / span, 1)


class Product(BaseModel, frozen=True):
    """A product as the merchant's UCP catalog describes it."""

    id: str
    store_domain: str
    title: str
    brand: str = ""
    description: str = ""
    url: str | None = None
    """The canonical product URL returned by the store; never built from a slug."""
    image_url: str | None = None
    image_urls: tuple[str, ...] = ()
    """Every image of the product, safe https only; `image_url` is the first."""
    rating: ProductRating | None = None
    categories: tuple[str, ...] = ()
    variants: tuple[ProductVariant, ...] = ()
    badges: tuple[str, ...] = ()
    """Short labels from an optional enrichment adapter, e.g. "Verified deal"."""
    extensions: dict[str, JsonValue] = Field(default_factory=dict)
    """Store-provided extension metadata (shipping estimates, customs risk, landed cost...)."""
    policies: tuple[StorePolicy, ...] = ()
    """The terms the store sells this product on, such as returns."""

    @property
    def lead_variant(self) -> ProductVariant | None:
        """The cheapest in-stock variant, else the cheapest variant, else None."""
        in_stock = [v for v in self.variants if v.in_stock]
        pool = in_stock or list(self.variants)
        return min(pool, key=lambda v: v.price_minor) if pool else None

    def later_shipping(self) -> tuple[str, ...]:
        """The availability statuses of in-stock variants that ship later, such as "preorder" or
        "backorder", in catalog order, each once."""
        statuses = (
            v.availability
            for v in self.variants
            if v.in_stock and v.availability and v.availability not in {"in_stock", "out_of_stock"}
        )
        return tuple(dict.fromkeys(statuses))

    def size_variants(self) -> dict[str, str]:
        """The first in-stock variant id for each size option value, in catalog order."""
        sizes: dict[str, str] = {}
        for variant in self.variants:
            if not variant.in_stock:
                continue
            size = next((v for k, v in variant.options.items() if "size" in k), None)
            if size:
                sizes.setdefault(size, variant.id)
        return sizes

    def in_stock_sizes(self) -> tuple[str, ...]:
        """Distinct in-stock size option values, in catalog order."""
        return tuple(self.size_variants())


class CatalogQuery(BaseModel, frozen=True):
    """A structured catalog search the LLM derives from the shopper's words."""

    query: str = Field(min_length=1, max_length=200)
    brand: str | None = None
    category: str | None = None
    size: str | None = None
    max_price_minor: int | None = Field(default=None, ge=0)
    currency: str | None = None
    sort: Literal["relevance", "price_asc", "price_desc", "rating"] = "relevance"
    limit: int = Field(default=6, ge=1, le=20)
    cursor: str | None = None
    """Where to continue a previous search: the store's cursor for its next page."""


type PageId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.:/-]{1,256}$")]
"""A product or variant id as a host page passes it: id characters only, so it can't carry text
into the prompt."""


class PageContext(BaseModel, frozen=True):
    """What the shopper is looking at on the host page, as it told the widget (setContext)."""

    product_id: PageId | None = None
    variant_id: PageId | None = None
    store_domain: Annotated[str, Field(max_length=253, pattern=r"^[a-z0-9.-]+$")] | None = None
    """The product's store; None means the tenant's own store."""


class CatalogPage(BaseModel, frozen=True):
    """One page of a catalog search, and the cursor of the next when there is one."""

    products: list[Product]
    next_cursor: str | None = None


class MoreResults(BaseModel, frozen=True):
    """A search with more results to show: its store, query and the cursor of the next page."""

    store: str
    query: CatalogQuery
    cursor: str


class BuyerContext(BaseModel, frozen=True):
    """Who is shopping, as UCP's buyer `context` tells the store: the shopper's language and
    country, so it can localize titles, prices and availability. Either may be unknown."""

    language: Locale | None = None
    country: CountryCode | None = None
