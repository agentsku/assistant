"""Store-agnostic domain models.

Products are addressed only by the opaque ids and the canonical `url` a merchant's UCP catalog
returns; nothing here knows a store's URL structure. Money is integer ISO 4217 minor units, as on
the UCP wire.
"""

from collections.abc import Iterable
from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import AfterValidator, BaseModel, Field, JsonValue, StringConstraints

type Locale = str
"""A BCP 47 language tag such as "en" or "ka"."""
type FitVerdict = Literal["true_to_size", "runs_small", "runs_large", "unknown"]
type FitMagnitude = Literal["none", "half_size", "full_size"]
type Sentiment = Literal["positive", "mixed", "negative", "unknown"]
type Role = Literal["user", "assistant"]
type CountryCode = Annotated[str, Field(pattern=r"^[A-Z]{2}$")]
"""An ISO 3166-1 alpha-2 country code, such as "GE"."""

UCP_VERSION = "2026-08-25"
"""The UCP version the assistant speaks."""


def _https(url: str | None) -> str | None:
    """`url` when it is https:// with a host and no credentials; else a validation error."""
    if url is None:
        return None
    parts = urlsplit(url.strip())
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise ValueError("must be an https:// URL")
    return parts.geturl()


type HttpsUrl = Annotated[str, Field(max_length=2048), AfterValidator(_https)]
type HexColor = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]
type Text = Annotated[str, StringConstraints(strip_whitespace=True)]
"""Configuration text, with surrounding whitespace removed (YAML block scalars end in a newline)."""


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


type PageId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.:/-]{1,256}$")]
"""A product or variant id as a host page passes it: id characters only, so it can't carry text
into the prompt."""


class PageContext(BaseModel, frozen=True):
    """What the shopper is looking at on the host page, as it told the widget (setContext)."""

    product_id: PageId | None = None
    variant_id: PageId | None = None
    store_domain: Annotated[str, Field(max_length=253, pattern=r"^[a-z0-9.-]+$")] | None = None
    """The product's store; None means the tenant's own store."""


class StoreAnswer(BaseModel, frozen=True):
    """A store's own answer to a question (UCP Ask), and the conversation to continue it in."""

    text: str
    conversation_id: str | None = None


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


class Source(BaseModel, frozen=True):
    """A cited web source."""

    title: str
    url: str


class GroundedSnippet(BaseModel, frozen=True):
    """Text a grounded web search actually returned, with where it came from."""

    text: str
    source: Source


class ReviewSummary(BaseModel, frozen=True):
    """Buyer-review consensus for one model, grounded in cited sources."""

    brand: str
    model: str
    sentiment: Sentiment
    review_count_text: str | None = None
    """A review volume quoted verbatim from a source, e.g. "~420 reviews on RunRepeat"."""
    pros: tuple[str, ...] = ()
    cons: tuple[str, ...] = ()
    sources: tuple[Source, ...] = ()


FIT_METADATA_KEY = "dev.agentsku.fit"
"""The product metadata key under which a store supplies `FitData`, e.g.
{"dev.agentsku.fit": {"verdict": "runs_small", "magnitude": "half_size"}}. Store metadata keeps only
reverse-domain keys (see `policies.store_metadata`), so it can't be a bare "fit"."""


class FitData(BaseModel, frozen=True):
    """Pre-computed fit metadata a store or enrichment adapter may supply, under
    `FIT_METADATA_KEY`."""

    verdict: FitVerdict
    magnitude: FitMagnitude = "none"


class SizeAdvice(BaseModel, frozen=True):
    """How one model fits and which size to pick."""

    brand: str
    model: str
    verdict: FitVerdict
    magnitude: FitMagnitude = "none"
    recommended_size: str | None = None
    notes: str = ""
    sources: tuple[Source, ...] = ()


class PolicyDocument(BaseModel, frozen=True):
    """A merchant policy or FAQ text (llms.txt, shipping, returns...)."""

    title: str
    url: str
    text: str


class Capability:
    """UCP capability names the built-in tools and checkout strategies bind to. Plugins may bind
    to any other capability or extension name a store's profile advertises.
    """

    CATALOG = "dev.ucp.shopping.catalog"
    CHECKOUT = "dev.ucp.shopping.checkout"
    CART = "dev.ucp.shopping.cart"
    ASK = "dev.ucp.common.ask"


class StoreCapabilities(BaseModel, frozen=True, extra="forbid"):
    """The capabilities (and extensions) negotiated with a store's `/.well-known/ucp` profile,
    by name, with the version both sides agreed on. Empty when discovery failed.
    """

    versions: dict[str, str] = Field(default_factory=dict)

    @classmethod
    def of(cls, *names: str, version: str = UCP_VERSION) -> StoreCapabilities:
        """Capabilities `names`, all at `version`."""
        return cls(versions=dict.fromkeys(names, version))

    def supports(self, *names: str) -> bool:
        """True when every capability in `names` was negotiated."""
        return all(name in self.versions for name in names)

    def version(self, name: str) -> str | None:
        """The negotiated version of `name`, or None when the store doesn't offer it."""
        return self.versions.get(name)


class SupportContact(BaseModel, frozen=True, extra="forbid"):
    """Where shoppers reach a human."""

    label: Annotated[Text, Field(min_length=1, max_length=60)] = "Talk to a human"
    url: HttpsUrl


class Appearance(BaseModel, frozen=True, extra="forbid"):
    """How the widget looks. AgentSKU's own palette unless the merchant sets an accent."""

    mode: Literal["dark", "light", "auto"] = "dark"
    accent: HexColor | None = None
    """Replaces the AgentSKU cyan-to-mint gradient with one solid brand color."""
    position: Literal["bottom-right", "bottom-left"] = "bottom-right"
    offset_bottom: int = Field(default=20, ge=0, le=240)
    """Pixels above the viewport bottom, to clear sticky add-to-cart bars."""
    mobile_mode: Literal["sheet", "fullscreen"] = "sheet"


class Branding(BaseModel, frozen=True, extra="forbid"):
    """The merchant's identity inside the widget."""

    logo_url: HttpsUrl | None = None
    launcher_icon_url: HttpsUrl | None = None
    show_powered_by: bool = True


class LocalizedContent(BaseModel, frozen=True, extra="forbid"):
    """What the widget says before the shopper does, in one language."""

    greeting: Annotated[Text, Field(max_length=160)] = ""
    starter_prompts: tuple[Annotated[Text, Field(min_length=1, max_length=120)], ...] = Field(
        default=(), max_length=4
    )


type LanguageCode = Annotated[str, Field(pattern=r"^[a-z]{2,3}$")]
"""An ISO 639 language code, as the widget reads it from the page's `lang`: "en", "ka"."""


class Content(LocalizedContent, frozen=True, extra="forbid"):
    """What the widget says before the shopper does: the greeting and prompts in the default
    locale, and the same in other languages under `locales`. The widget shows the set for the page's
    language and falls back to the default one.
    """

    locales: dict[LanguageCode, LocalizedContent] = Field(default_factory=dict, max_length=10)


class WidgetSettings(BaseModel, frozen=True, extra="forbid"):
    """Everything the SaaS dashboard edits about a tenant's widget. The embed carries only the
    publishable key; this is the single source of truth, validated on save.
    """

    appearance: Appearance = Appearance()
    branding: Branding = Branding()
    content: Content = Content()


class PromptSettings(BaseModel, frozen=True, extra="forbid"):
    """The agent's voice. These add to the built-in rules (grounding, safe links, formatting),
    which always come first and can't be removed from configuration.

    `{store}` and `{domain}` in `persona` are replaced with the tenant's name and store domain.
    """

    persona: Annotated[Text, Field(min_length=1, max_length=600)] = (
        "You are the shopping and support assistant for {store} ({domain})."
    )
    style: Annotated[Text, Field(max_length=600)] = (
        "Keep replies short: two to four sentences unless asked for more."
    )
    instructions: tuple[Annotated[Text, Field(min_length=1, max_length=600)], ...] = Field(
        default=(), max_length=30
    )
    """Merchant rules appended after the built-in and tool rules."""


class ToolSettings(BaseModel, frozen=True, extra="forbid"):
    """One tool's per-agent settings. A tool is still offered only when the store's capabilities
    and the configured ports allow it.
    """

    enabled: bool | None = None
    """None keeps the tool's default: built-in tools are on, plugin tools are off until enabled."""
    description: Annotated[Text, Field(min_length=1, max_length=1000)] | None = None
    """Replaces the description the model sees."""
    instructions: Annotated[Text, Field(max_length=1000)] | None = None
    """Replaces the tool's rule in the system prompt; empty removes it."""
    options: dict[str, JsonValue] = Field(default_factory=dict)
    """Tool-specific options, read by the tool itself."""


class MerchantConfig(BaseModel, frozen=True, extra="forbid"):
    """A tenant: one merchant's publishable key and its settings."""

    publishable_key: str
    store_domain: str
    name: str = ""
    allowed_origins: tuple[str, ...] = ()
    """Exact origins (scheme://host[:port]) the widget may be embedded on."""
    connected_stores: tuple[str, ...] = ()
    """Vetted UCP store domains searched live, with permission, on zero hits."""
    support: SupportContact | None = None
    policy_urls: tuple[str, ...] = ()
    """Extra policy pages besides https://{store}/llms.txt."""
    default_locale: Locale = "en"
    buyer_country: CountryCode | None = None
    """Where this store's shoppers are, sent to the store with every catalog call; None uses the
    deployment's ASKU_BUYER_COUNTRY."""
    rate_limit_per_minute: int = Field(default=30, gt=0)
    enrichment: bool = False
    prompt: PromptSettings = PromptSettings()
    tools: dict[str, ToolSettings] = Field(default_factory=dict)
    """Per-tool settings by tool name."""
    widget: WidgetSettings = WidgetSettings()

    def tool(self, name: str) -> ToolSettings:
        """The settings for tool `name`; defaults when the agent sets none."""
        return self.tools.get(name) or ToolSettings()


class Turn(BaseModel, frozen=True):
    """One message in a conversation."""

    role: Role
    content: str


class ShownProduct(BaseModel, frozen=True):
    """A product the shopper was shown as a card, remembered so a later turn can refer to it
    ("the second one", "that one in 43") by its id."""

    id: str
    store: str
    title: str


MAX_SHOWN = 12
"""How many recently shown products a thread remembers."""


class Thread(BaseModel):
    """A shopper's conversation and the state carried between turns."""

    id: str
    tenant: str
    turns: list[Turn] = Field(default_factory=list)
    pending_connected_search: str | None = None
    """The query the assistant offered to search connected stores for, awaiting consent."""
    store_conversations: dict[str, str] = Field(default_factory=dict)
    """The Ask conversation open with each store, so a follow-up question continues it."""
    more: MoreResults | None = None
    """The latest search, when the store has more results for it."""
    shown: list[ShownProduct] = Field(default_factory=list)
    """Products shown as cards, oldest first, at most `MAX_SHOWN`. The turns keep only text, so
    this is how the model knows the ids of what the shopper saw in earlier turns."""

    def window(self, max_turns: int) -> list[Turn]:
        """The latest `max_turns` turns."""
        return self.turns[-max_turns:] if max_turns > 0 else []

    def remember(self, products: Iterable[ShownProduct]) -> None:
        """Add `products` as the most recently shown, each once, keeping the latest `MAX_SHOWN`."""
        for product in products:
            self.shown = [
                p for p in self.shown if (p.store, p.id) != (product.store, product.id)
            ] + [product]
        del self.shown[:-MAX_SHOWN]


class Feedback(BaseModel, frozen=True):
    """A shopper's thumbs up or down on one reply: ids and the rating only, never the text."""

    thread_id: str
    turn_id: str
    rating: Literal["up", "down"]
    at: datetime
