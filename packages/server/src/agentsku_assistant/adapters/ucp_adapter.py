"""CatalogPort over agentsku-ucp: discovery, search and lookup on any UCP store.

Stores are discovered from `https://{store}/.well-known/ucp` by `ucp.client.UCPClient`, which
enforces the SSRF host policy, caches profiles in-process and negotiates MCP or REST. The
capability summary is also cached in Redis so every replica skips discovery on warm turns.
"""

from contextlib import AbstractContextManager
from typing import Any

from opentelemetry import trace
from opentelemetry.trace import Span
from pydantic import ValidationError
from ucp.client import UCPClient
from ucp.core import UCPResponse
from ucp.core.errors import UCPError
from ucp.protocol.models import CatalogItem
from ucp.protocol.models import Variant as UCPVariant

from ..domain import keys
from ..domain.models import (
    BuyerContext,
    CatalogPage,
    CatalogQuery,
    Product,
    ProductRating,
    ProductVariant,
    StoreCapabilities,
    StorePolicy,
)
from ..domain.policies import policy_terms, safe_https_url, same_site, store_metadata
from ..ports import CachePort, PortError

_tracer = trace.get_tracer(__name__)


def _span(name: str, store: str) -> AbstractContextManager[Span]:
    """An OpenTelemetry span for one UCP call (a no-op when tracing is off). httpx2 has no
    OpenTelemetry instrumentation, so UCP calls are traced here."""
    return _tracer.start_as_current_span(name, attributes={"ucp.store": store})


def _port_error(exc: UCPError, store: str, action: str) -> PortError:
    """A PortError for a UCP failure; client errors (4xx) aren't worth retrying."""
    status = exc.http_status or 0
    return PortError(f"{store} {action} failed: {exc}", retryable=status == 0 or status >= 500)


def to_variant(raw: UCPVariant) -> ProductVariant:
    """The domain variant for a UCP variant; option names lowercased."""
    compare = raw.compare_at
    return ProductVariant(
        id=raw.sku_id,
        title=raw.title,
        options={k.lower(): v for k, v in raw.options.items()},
        price_minor=raw.price.amount_minor,
        compare_at_minor=(
            compare.amount_minor
            if compare and compare.currency == raw.price.currency and compare.amount_minor > 0
            else None
        ),
        currency=raw.price.currency,
        in_stock=raw.in_stock,
        availability=raw.availability,
    )


def response_policies(response: UCPResponse[Any]) -> tuple[StorePolicy, ...]:
    """The policies of a UCP response that apply to all of it, such as a store's return terms.

    A policy that targets single items (`applies_to`) is left out: the items it names are counted
    in the store's response, before any that couldn't be read were dropped, so it can't be pinned
    on the right product here.
    """
    return tuple(
        StorePolicy(type=policy.type, terms=terms)
        for policy in response.policies
        if not policy.applies_to and (terms := policy_terms(policy.description))
    )


def to_product(
    item: CatalogItem, store: str, policies: tuple[StorePolicy, ...] = ()
) -> Product | None:
    """The domain product for a UCP catalog item, or None for gift cards and items without
    variants. A URL off the store's own site is dropped rather than shown to the shopper. The
    item's metadata becomes the product's extensions, within the store metadata policy.
    """
    if item.gift_card or not item.variants or not item.title:
        return None
    url = safe_https_url(item.url)
    if url and not same_site(url, store):
        url = None
    image = item.image_url or next((v.image_url for v in item.variants if v.image_url), None)
    return Product(
        id=item.item_id,
        store_domain=store,
        title=item.title,
        brand=item.brand,
        description=item.description,
        url=url,
        image_url=safe_https_url(image),
        image_urls=tuple(u for url in item.image_urls if (u := safe_https_url(url)))[:8],
        rating=(
            ProductRating(
                value=item.rating.value,
                scale_min=item.rating.scale_min,
                scale_max=item.rating.scale_max,
                count=item.rating.count,
            )
            if item.rating and item.rating.scale_max > item.rating.scale_min
            else None
        ),
        categories=tuple(c[:80] for c in item.categories[:5]),
        variants=tuple(to_variant(v) for v in item.variants),
        extensions=store_metadata(item.metadata),
        policies=policies,
    )


class UCPCatalogAdapter:
    """CatalogPort for any store that serves `/.well-known/ucp`."""

    def __init__(
        self, client: UCPClient, cache: CachePort, *, context: dict[str, Any] | None = None
    ) -> None:
        """Call stores through `client`; `context` is the UCP buyer context sent with searches
        (for example {"address_country": "GE"})."""
        self._client = client
        self._cache = cache
        self._context = dict(context or {})

    async def capabilities(self, store: str) -> StoreCapabilities:
        """Every capability and extension negotiated with the store, with its version, cached
        for an hour. A cached value that doesn't parse is treated as a miss."""
        key = keys.ucp_profile(store)
        cached = await self._cache.get(key)
        if cached is not None:
            try:
                return StoreCapabilities.model_validate(cached)
            except ValidationError:
                pass
        down = keys.ucp_unreachable(store)
        if await self._cache.get(down):
            raise PortError(f"{store} discovery failed recently; retrying after a short pause")
        try:
            with _span("ucp.discovery", store):
                session = await self._client.connect(store)
        except UCPError as exc:
            await self._cache.set(down, True, keys.UCP_UNREACHABLE_TTL)
            raise _port_error(exc, store, "discovery") from exc
        caps = StoreCapabilities(versions=dict(session.negotiated.capabilities))
        await self._cache.set(key, caps.model_dump(), keys.UCP_PROFILE_TTL)
        return caps

    def _buyer_context(
        self, buyer: BuyerContext | None, currency: str | None = None
    ) -> dict[str, Any] | None:
        """The UCP buyer context: the deployment's, then the buyer's country and language and
        the currency a price filter is in."""
        context = dict(self._context)
        if buyer is not None and buyer.country:
            context["address_country"] = buyer.country
        if buyer is not None and buyer.language:
            context["language"] = buyer.language
        if currency:
            context["currency"] = currency
        return context or None

    async def search(
        self, store: str, query: CatalogQuery, buyer: BuyerContext | None = None
    ) -> CatalogPage:
        """UCP search_catalog with the filters UCP supports (category, max price), continuing
        from `query.cursor`, with the store's cursor for the next page when it has more."""
        filters: dict[str, Any] = {}
        if query.category:
            filters["categories"] = [query.category]
        if query.max_price_minor is not None and query.currency:
            filters["price"] = {"max": query.max_price_minor}
        context = self._buyer_context(buyer, query.currency)
        text = (
            f"{query.brand} {query.query}"
            if query.brand and query.brand.lower() not in query.query.lower()
            else query.query
        )
        try:
            with _span("ucp.search", store):
                session = await self._client.connect(store)
                response = await session.search_catalog(
                    text,
                    limit=min(query.limit * 2, 20) if query.size else query.limit,
                    context=context,
                    filters=filters or None,
                    cursor=query.cursor,
                )
        except UCPError as exc:
            raise _port_error(exc, store, "search") from exc
        terms = response_policies(response)
        products = [p for item in response.data if (p := to_product(item, store, terms))]
        if query.max_price_minor is not None:
            products = [
                p
                for p in products
                if (lead := p.lead_variant) is None
                or query.currency is None
                or lead.currency != query.currency
                or lead.price_minor <= query.max_price_minor
            ]
        page = response.page
        more = page.cursor if page is not None and page.has_next_page else None
        return CatalogPage(products=products, next_cursor=more)

    async def lookup(
        self, store: str, product_id: str, buyer: BuyerContext | None = None
    ) -> Product | None:
        """UCP lookup_catalog for one product id."""
        try:
            with _span("ucp.lookup", store):
                session = await self._client.connect(store)
                response = await session.lookup_catalog_items(
                    [product_id], context=self._buyer_context(buyer)
                )
        except UCPError as exc:
            if exc.http_status == 404:
                return None
            raise _port_error(exc, store, "lookup") from exc
        terms = response_policies(response)
        items = [p for item in response.data if (p := to_product(item, store, terms))]
        return next((p for p in items if p.id == product_id), None)
