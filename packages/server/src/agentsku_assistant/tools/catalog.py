"""Catalog tools: search_catalog and lookup_product, over the store's UCP catalog."""

from collections.abc import Sequence
from typing import Any, Literal

from pydantic import BaseModel, Field

from ..domain.models import Capability, CatalogPage, CatalogQuery, MoreResults, Product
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
        **(
            {"rating": {"out_of_five": product.rating.out_of_five, "count": product.rating.count}}
            if product.rating
            else {}
        ),
        **({"categories": list(product.categories)} if product.categories else {}),
        **({"ships_later": list(later)} if (later := product.later_shipping()) else {}),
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
    """`products` in the requested order: by price, best rated first (unrated last, more ratings
    first on a tie), or the store's own for relevance."""
    if order == "relevance":
        return products
    if order == "rating":
        return sorted(
            products,
            key=lambda p: (
                -(p.rating.out_of_five if p.rating else -1),
                -((p.rating.count or 0) if p.rating else 0),
            ),
        )

    def price(p: Product) -> int:
        lead = p.lead_variant
        return lead.price_minor if lead else 2**62

    return sorted(products, key=price, reverse=order == "price_desc")


async def run_search(ctx: TurnContext, store: str, query: CatalogQuery) -> CatalogPage:
    """Search `store`, enrich when configured, and apply the filters UCP can't express; with the
    store's cursor for more results."""
    page = await ctx.ports.catalog.search(store, query, ctx.buyer)
    products = page.products
    if query.size:
        products = [p for p in products if _has_size(p, query.size)]
    if query.brand:
        brand = query.brand.lower()
        products = [p for p in products if not p.brand or brand in p.brand.lower()] or products
    if ctx.merchant.enrichment and ctx.ports.enrichment is not None and products:
        products = await ctx.ports.enrichment.enrich(products)
    return CatalogPage(
        products=_sort(products, query.sort)[: query.limit], next_cursor=page.next_cursor
    )


def show_page(
    ctx: TurnContext, store: str, query: CatalogQuery, page: CatalogPage
) -> dict[str, Any]:
    """Show `page` as cards, remember whether the store has more for `query`, and say so to the
    model with the products and the store's terms."""
    ctx.thread.more = (
        MoreResults(store=store, query=query, cursor=page.next_cursor) if page.next_cursor else None
    )
    products = page.products
    if products:
        ctx.emit(ProductCardsEvent(items=[ProductCard.from_product(p) for p in products]))
    terms = policies_brief(products)
    return {
        "products": [product_brief(p) for p in products],
        **({"store_policies": terms} if terms else {}),
        **({"more_results": True} if page.next_cursor else {}),
    }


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
    sort: Literal["relevance", "price_asc", "price_desc", "rating"] = Field(
        default="relevance", description="rating: best rated first, for 'top rated' or 'best'."
    )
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
            page = await run_search(ctx, ctx.merchant.store_domain, query)
            if page.products:
                return show_page(ctx, ctx.merchant.store_domain, query, page)
            ctx.thread.more = None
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


class ShowMoreArgs(BaseModel):
    """Arguments of show_more: none, it continues the latest search."""


class ShowMore(Tool):
    """show_more: the next page of the latest search, while the store has more results."""

    name = "show_more"
    requires = Requires(capabilities=frozenset({Capability.CATALOG}))

    def applies(self, ctx: TurnContext) -> bool:
        """When the latest search in this conversation has more results."""
        return ctx.thread.more is not None

    def bind(self, ctx: TurnContext) -> ToolSpec:
        """Bind to `ctx`."""

        async def handler(args: BaseModel) -> dict[str, Any]:
            more = ctx.thread.more
            if more is None:
                return {"products": [], "note": "There are no more results to show."}
            query = more.query.model_copy(update={"cursor": more.cursor})
            page = await run_search(ctx, more.store, query)
            return show_page(ctx, more.store, more.query, page)

        return ToolSpec(
            name=self.name,
            description="Show the next results of the latest product search.",
            args_model=ShowMoreArgs,
            handler=handler,
            status_label="Loading more products...",
            instructions="When the shopper wants more of the latest search results, call"
            " show_more instead of searching again.",
        )
