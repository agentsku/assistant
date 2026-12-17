"""Checkout strategies, tried in order of preference for each store.

v1 hands off to the store: a UCP checkout session's `continue_url` when the store advertises
checkout, else the product's canonical page. An `AP2MandateStrategy` slots in ahead of both once
stores advertise AP2, without touching the core.
"""

import logging

from ucp.client import UCPClient
from ucp.core.errors import UCPError

from ..domain.models import Capability
from ..domain.policies import safe_https_url, same_site
from ..ports import CatalogPort, CheckoutTarget, PortError

log = logging.getLogger(__name__)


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


class UCPCheckoutStrategy:
    """Create a UCP checkout session and continue it on the store."""

    name = "ucp_checkout"
    requires: frozenset[str] = frozenset({Capability.CHECKOUT})

    def __init__(self, client: UCPClient) -> None:
        """Create sessions through `client`."""
        self._client = client

    async def checkout_url(self, target: CheckoutTarget) -> str:
        """The new session's continue_url, on the store's own site."""
        try:
            session = await self._client.connect(target.store)
            checkout = await session.create_checkout(
                line_items=[{"item": {"id": target.variant_id}, "quantity": target.quantity}]
            )
        except UCPError as exc:
            raise PortError(f"{target.store} create_checkout failed: {exc}") from exc
        url = safe_https_url(checkout.data.continue_url)
        if url is None or not same_site(url, target.store):
            raise PortError(f"{target.store} returned no usable continue_url", retryable=False)
        return url
