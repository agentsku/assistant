"""Catalog tools: search_catalog and lookup_product, over the store's UCP catalog."""

from collections.abc import Sequence
from typing import Any, Literal

from pydantic import BaseModel, Field

from ..domain.models import Capability, CatalogQuery, Product
from ..domain.policies import store_metadata
from ..ports import ToolSpec
from ..schemas import ProductCard, ProductCardsEvent
from .context import TurnContext
from .registry import Requires, Tool

BRIEF_METADATA_MAX_CHARS = 1_200
"""The most store metadata (fit, labels, landed cost...) one product brings to a list of results,
so a full page of products stays well inside the tool result limit. lookup_product gives it all."""


def product_brief(product: Product) -> dict[str, Any]:
    """What the model needs to talk about a product, without URLs it might echo or mangle,
    including what the store knows about it beyond the catalog when that is short."""
    lead = product.lead_variant
    metadata = store_metadata(product.extensions, max_chars=BRIEF_METADATA_MAX_CHARS)
    return {
        "id": product.id,
        "store": product.store_domain,
        "title": product.title,
        "brand": product.brand,
        "price_minor": lead.price_minor if lead else None,
        "compare_at_minor": lead.compare_at_minor if lead else None,
        "currency": lead.currency if lead else None,
        "in_stock_sizes": list(product.in_stock_sizes()),
        "in_stock": any(v.in_stock for v in product.variants),
        "badges": list(product.badges),
        **({"store_metadata": metadata} if metadata else {}),
    }


def policies_brief(products: Sequence[Product]) -> list[dict[str, str]]:
    """The terms the products are sold on, once per store and kind, for the model to rely on
    instead of guessing (no returns, customs)."""
    seen: dict[tuple[str, str], dict[str, str]] = {}
    for product in products:
        for policy in product.policies:
            seen.setdefault(
                (product.store_domain, policy.type),
                {"store": product.store_domain, "kind": policy.kind, "terms": policy.terms},
            )
    return list(seen.values())


def _has_size(product: Product, size: str) -> bool:
    """True when `product` has `size` in stock (compared case-insensitively, spaces ignored)."""
    want = "".join(size.lower().split())
    return any("".join(s.lower().split()) == want for s in product.in_stock_sizes())


def _sort(products: list[Product], order: str) -> list[Product]:
    """`products` in the requested price order; relevance keeps the store's order."""
    if order == "relevance":
        return products

    def price(p: Product) -> int:
        lead = p.lead_variant
        return lead.price_minor if lead else 2**62

    return sorted(products, key=price, reverse=order == "price_desc")


async def run_search(ctx: TurnContext, store: str, query: CatalogQuery) -> list[Product]:
    """Search `store`, enrich when configured, and apply the filters UCP can't express."""
    products = await ctx.ports.catalog.search(store, query, ctx.buyer)
    if query.size:
        products = [p for p in products if _has_size(p, query.size)]
    if query.brand:
        brand = query.brand.lower()
        products = [p for p in products if not p.brand or brand in p.brand.lower()] or products
    if ctx.merchant.enrichment and ctx.ports.enrichment is not None and products:
        products = await ctx.ports.enrichment.enrich(products)
    return _sort(products, query.sort)[: query.limit]


class SearchCatalogArgs(BaseModel):
    """Arguments of search_catalog."""

    query: str = Field(min_length=1, max_length=200, description="Short product keywords.")
    brand: str | None = Field(default=None, description="Brand name, if the shopper named one.")
    category: str | None = Field(default=None, description="Product category, e.g. sneakers.")
    size: str | None = Field(default=None, description="Size the shopper needs, e.g. 43 or M.")
    max_price_minor: int | None = Field(
        default=None, ge=0, description="Maximum price in minor units (cents, tetri)."
    )
    currency: str | None = Field(
        default=None, pattern=r"^[A-Z]{3}$", description="ISO 4217 code for max_price_minor."
    )
    sort: Literal["relevance", "price_asc", "price_desc"] = "relevance"
    limit: int = Field(default=6, ge=1, le=12)


class SearchCatalog(Tool):
    """search_catalog: the store's own catalog, the first stop for every product request."""

    name = "search_catalog"
    requires = Requires(capabilities=frozenset({Capability.CATALOG}))

    def bind(self, ctx: TurnContext) -> ToolSpec:
        """Bind to `ctx`."""

        async def handler(args: BaseModel) -> dict[str, Any]:
            assert isinstance(args, SearchCatalogArgs)  # noqa: S101
            query = CatalogQuery(**args.model_dump())
            products = await run_search(ctx, ctx.merchant.store_domain, query)
            if products:
                ctx.emit(ProductCardsEvent(items=[ProductCard.from_product(p) for p in products]))
                terms = policies_brief(products)
                return {
                    "products": [product_brief(p) for p in products],
                    **({"store_policies": terms} if terms else {}),
                }
            if ctx.merchant.connected_stores:
                ctx.thread.pending_connected_search = args.query
                return {
                    "products": [],
                    "connected_stores_searchable": True,
                    "next_step": "Tell the shopper it isn't in stock here and ask whether to"
                    " search connected partner stores live.",
                }
            return {"products": []}

        return ToolSpec(
            name=self.name,
            description="Search this store's catalog. Returns products shown to the shopper as"
            " cards.",
            args_model=SearchCatalogArgs,
            handler=handler,
            status_label="Searching store catalog...",
            instructions=" ".join(
                [
                    (
                        "Use search_catalog for any product request. Map the shopper's words to"
                        " filters (brand, size, max price in minor units with currency) and keep"
                        " `query` short."
                    ),
                    *(
                        [
                            (
                                "When search_catalog says connected stores may be searched, ask the"
                                " shopper whether you may search connected partner stores live."
                                " Never search them unasked."
                            )
                        ]
                        if ctx.merchant.connected_stores
                        else []
                    ),
                ]
            ),
        )


class LookupProductArgs(BaseModel):
    """Arguments of lookup_product."""

    product_id: str = Field(min_length=1, max_length=512, description="The product's id.")
    store: str | None = Field(
        default=None, description="The product's store domain if it is not this store."
    )


class LookupProduct(Tool):
    """lookup_product: live variants, stock and store metadata for one product."""

    name = "lookup_product"
    requires = Requires(capabilities=frozenset({Capability.CATALOG}))

    def bind(self, ctx: TurnContext) -> ToolSpec:
        """Bind to `ctx`."""
        allowed = {ctx.merchant.store_domain, *ctx.merchant.connected_stores}

        async def handler(args: BaseModel) -> dict[str, Any]:
            assert isinstance(args, LookupProductArgs)  # noqa: S101
            store = args.store or ctx.merchant.store_domain
            if store not in allowed:
                return {"error": f"{store} is not a store this assistant may read."}
            product = await ctx.ports.catalog.lookup(store, args.product_id, ctx.buyer)
            if product is None:
                return {"found": False}
            if ctx.merchant.enrichment and ctx.ports.enrichment is not None:
                product = (await ctx.ports.enrichment.enrich([product]))[0]
            ctx.emit(ProductCardsEvent(items=[ProductCard.from_product(product)]))
            return {
                "found": True,
                **product_brief(product),
                "description": product.description[:1500],
                "variants": [
                    {
                        "id": v.id,
                        "options": v.options,
                        "price_minor": v.price_minor,
                        "currency": v.currency,
                        "in_stock": v.in_stock,
                    }
                    for v in product.variants[:60]
                ],
                "store_metadata": product.extensions,
                **({"store_policies": policies_brief([product])} if product.policies else {}),
            }

        return ToolSpec(
            name=self.name,
            description="Get live details of one product: variants, sizes in stock, prices and"
            " store metadata such as shipping or customs estimates.",
            args_model=LookupProductArgs,
            handler=handler,
            status_label="Checking product details...",
            instructions="Use lookup_product for questions about one product already shown"
            " (stock in a size, variants, price); pass its id exactly as given.",
        )
