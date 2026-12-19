"""Checkout strategies, tried in order of preference for each store.

The assistant hands off to the store: a UCP cart's `continue_url` when the store advertises carts,
else a UCP checkout session's, else the product's canonical page.

A cart or checkout is a basket: one per shopper (tenant and thread) and store. Adding a product
adds it to the basket opened earlier, while the store still has it open, instead of opening one
per click, so the store isn't left with a trail of abandoned sessions. Without a thread there is
no shopper to keep a basket for, and every handoff opens a new one.
"""

import logging
from collections.abc import Sequence
from typing import Any

from ucp.client import MerchantSession, UCPClient
from ucp.core.errors import UCPError
from ucp.protocol.models import CheckoutLineItem

from ..domain import keys
from ..domain.models import Capability
from ..domain.policies import safe_https_url, same_site
from ..ports import CachePort, CatalogPort, CheckoutTarget, PortError

log = logging.getLogger(__name__)

OPEN_CHECKOUT = frozenset({"incomplete", "requires_escalation", "ready_for_complete"})
"""Checkout statuses that still take changes; any other (completed, canceled...) is closed."""


class URLRedirectStrategy:
    """Send the shopper to the product's canonical page on the store."""

    name = "url_redirect"
    requires: frozenset[str] = frozenset()
    """Nothing: every store has product pages."""

    def __init__(self, catalog: CatalogPort) -> None:
        """Resolve product URLs through `catalog` when the caller doesn't supply one."""
        self._catalog = catalog

    async def checkout_url(self, target: CheckoutTarget) -> str:
        """The product's canonical URL, as the store's catalog reports it."""
        product = await self._catalog.lookup(target.store, target.product_id)
        url = safe_https_url(product.url) if product else None
        if url is None:
            raise PortError(
                f"{target.store} gave no product URL for {target.product_id}", retryable=False
            )
        return url


def line_items(lines: Sequence[CheckoutLineItem], target: CheckoutTarget) -> list[dict[str, Any]]:
    """A basket's line items as UCP sends them, with `target` added. A variant already in the
    basket keeps its quantity: adding it again is going back to the basket, not buying more."""
    items = [{"item": {"id": line.sku_id}, "quantity": line.quantity} for line in lines]
    if not any(line.sku_id == target.variant_id for line in lines):
        items.append({"item": {"id": target.variant_id}, "quantity": target.quantity})
    return items


class _BasketStrategy:
    """A strategy that hands off a UCP basket (a cart or a checkout) kept per shopper and store.

    Subclasses say how to open, read and change their kind of basket. A basket that can't be read
    or changed any more (expired, completed, canceled) is replaced by a new one.
    """

    name: str
    kind: str
    """The basket kind, part of its cache key: "cart" or "checkout"."""

    def __init__(self, client: UCPClient, cache: CachePort) -> None:
        """Open baskets through `client`; remember each shopper's in `cache`."""
        self._client = client
        self._cache = cache

    async def checkout_url(self, target: CheckoutTarget) -> str:
        """The shopper's basket at the store, with `target` in it, as a same-site https link."""
        key = (
            keys.basket(self.kind, target.tenant, target.thread_id, target.store)
            if target.thread_id
            else None
        )
        try:
            session = await self._client.connect(target.store)
            basket = await self._reuse(session, key, target)
            if basket is None:
                basket = await self._open(session, target)
        except UCPError as exc:
            raise PortError(f"{target.store} {self.kind} failed: {exc}") from exc
        basket_id, continue_url = basket
        url = safe_https_url(continue_url)
        if url is None or not same_site(url, target.store):
            raise PortError(
                f"{target.store} returned no usable {self.kind} continue_url", retryable=False
            )
        if key is not None:
            await self._cache.set(key, basket_id, keys.THREAD_TTL)
        return url

    async def _reuse(
        self, session: MerchantSession, key: str | None, target: CheckoutTarget
    ) -> tuple[str, str | None] | None:
        """The shopper's open basket with `target` added, or None when there is none to add to."""
        basket_id = await self._cache.get(key) if key is not None else None
        if not isinstance(basket_id, str):
            return None
        try:
            return await self._add(session, basket_id, target)
        except UCPError as exc:
            log.info("%s %s can't be reused; opening another: %s", self.kind, basket_id, exc)
            return None

    async def _open(
        self, session: MerchantSession, target: CheckoutTarget
    ) -> tuple[str, str | None]:
        """A new basket holding `target`: its id and continue_url."""
        raise NotImplementedError

    async def _add(
        self, session: MerchantSession, basket_id: str, target: CheckoutTarget
    ) -> tuple[str, str | None] | None:
        """Basket `basket_id` with `target` added, or None when it is closed."""
        raise NotImplementedError


class UCPCartStrategy(_BasketStrategy):
    """Put the product in the shopper's UCP cart at the store and continue it there."""

    name = "ucp_cart"
    kind = "cart"
    requires: frozenset[str] = frozenset({Capability.CART})

    async def _open(
        self, session: MerchantSession, target: CheckoutTarget
    ) -> tuple[str, str | None]:
        """A new cart holding `target`."""
        cart = (await session.carts.create(line_items=line_items((), target))).data
        return cart.id, cart.continue_url

    async def _add(
        self, session: MerchantSession, basket_id: str, target: CheckoutTarget
    ) -> tuple[str, str | None] | None:
        """The active cart with `target` added, or None when it is no longer active."""
        cart = (await session.carts.get(basket_id)).data
        if cart.status != "active":
            return None
        updated = (
            await session.carts.update(basket_id, line_items=line_items(cart.line_items, target))
        ).data
        return updated.id, updated.continue_url


class UCPCheckoutStrategy(_BasketStrategy):
    """Put the product in the shopper's UCP checkout session and continue it on the store."""

    name = "ucp_checkout"
    kind = "checkout"
    requires: frozenset[str] = frozenset({Capability.CHECKOUT})

    async def _open(
        self, session: MerchantSession, target: CheckoutTarget
    ) -> tuple[str, str | None]:
        """A new checkout session holding `target`."""
        checkout = (await session.checkouts.create(line_items=line_items((), target))).data
        return checkout.id, checkout.continue_url

    async def _add(
        self, session: MerchantSession, basket_id: str, target: CheckoutTarget
    ) -> tuple[str, str | None] | None:
        """The open checkout with `target` added, or None once it is completed or canceled."""
        checkout = (await session.checkouts.get(basket_id)).data
        if checkout.status not in OPEN_CHECKOUT:
            return None
        updated = (
            await session.checkouts.update(
                basket_id,
                line_items=line_items(checkout.line_items, target),
                version=checkout.version,
            )
        ).data
        return updated.id, updated.continue_url
