"""CartPort over UCP carts: one cart per shopper (tenant and thread) and store.

It shares its baskets with `checkout_strategies.UCPCartStrategy`, so the cart the shopper builds
in the chat is the one the add-to-cart button continues, and the other way round.
"""

import logging

from ucp.client import MerchantSession, UCPClient
from ucp.core.errors import UCPError
from ucp.protocol.models import Cart as UCPCart

from ..domain import keys
from ..domain.models import Cart, CartLine
from ..domain.policies import safe_https_url, same_site
from ..ports import CachePort, PortError

log = logging.getLogger(__name__)


def to_cart(cart: UCPCart, store: str) -> Cart:
    """The domain cart for a UCP cart; a continue_url off the store's site is dropped."""
    url = safe_https_url(cart.continue_url)
    return Cart(
        id=cart.id,
        store=store,
        lines=tuple(
            CartLine(
                variant_id=line.sku_id,
                title=line.title,
                quantity=line.quantity,
                unit_price_minor=line.unit_price.amount_minor if line.unit_price else None,
                currency=line.unit_price.currency if line.unit_price else None,
            )
            for line in cart.line_items
        ),
        subtotal_minor=cart.subtotal.amount_minor if cart.subtotal else None,
        total_minor=cart.total.amount_minor if cart.total else None,
        currency=cart.currency,
        continue_url=url if url and same_site(url, store) else None,
    )


class UCPCartAdapter:
    """CartPort for stores that negotiated `dev.ucp.shopping.cart`."""

    def __init__(self, client: UCPClient, cache: CachePort) -> None:
        """Reach carts through `client`; remember each shopper's in `cache`."""
        self._client = client
        self._cache = cache

    async def view(self, store: str, tenant: str, thread_id: str) -> Cart | None:
        """The shopper's active cart at `store`, or None."""
        try:
            session = await self._client.connect(store)
            current = await self._current(session, keys.basket("cart", tenant, thread_id, store))
        except UCPError as exc:
            raise PortError(f"{store} cart failed: {exc}") from exc
        return to_cart(current, store) if current else None

    async def set_quantity(
        self, store: str, tenant: str, thread_id: str, variant_id: str, quantity: int
    ) -> Cart | None:
        """The cart with `variant_id` at `quantity`; 0 removes it, and removing the last line
        cancels the cart."""
        key = keys.basket("cart", tenant, thread_id, store)
        try:
            session = await self._client.connect(store)
            current = await self._current(session, key)
            lines = {line.sku_id: line.quantity for line in current.line_items} if current else {}
            lines.pop(variant_id, None)
            if quantity > 0:
                lines[variant_id] = quantity
            items = [{"item": {"id": vid}, "quantity": q} for vid, q in lines.items()]
            if not items:
                if current is not None:
                    await session.carts.cancel(current.id)
                return None
            if current is None:
                cart = (await session.carts.create(line_items=items)).data
            else:
                cart = (await session.carts.update(current.id, line_items=items)).data
        except UCPError as exc:
            raise PortError(f"{store} cart failed: {exc}") from exc
        await self._cache.set(key, cart.id, keys.THREAD_TTL)
        return to_cart(cart, store)

    async def _current(self, session: MerchantSession, key: str) -> UCPCart | None:
        """The active cart remembered at `key`, or None when there is none or it closed."""
        cart_id = await self._cache.get(key)
        if not isinstance(cart_id, str):
            return None
        try:
            cart = (await session.carts.get(cart_id)).data
        except UCPError as exc:
            log.info("cart %s can't be read; starting another: %s", cart_id, exc)
            return None
        return cart if cart.status == "active" else None
