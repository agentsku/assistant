"""The checkout use case: pick a checkout strategy per store and hand the shopper off."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field

from .domain.models import MerchantConfig
from .hooks import CheckoutDone, Hooks
from .ports import CatalogPort, CheckoutStrategy, CheckoutTarget, PortError

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class CheckoutService:
    """Tries strategies in order of preference, skipping those the store can't serve and falling
    back to the next one when a strategy fails.
    """

    catalog: CatalogPort
    strategies: Sequence[CheckoutStrategy]
    hooks: Hooks = field(default_factory=Hooks)

    async def checkout(self, merchant: MerchantConfig, target: CheckoutTarget) -> tuple[str, str]:
        """The checkout URL for `target` and the name of the strategy that produced it."""
        try:
            url, strategy = await self._first(target)
        except PortError:
            await self.hooks.on_checkout(CheckoutDone(merchant, target, None, None))
            raise
        await self.hooks.on_checkout(CheckoutDone(merchant, target, strategy, url))
        return url, strategy

    async def _first(self, target: CheckoutTarget) -> tuple[str, str]:
        """The first strategy, in order, that the store's capabilities allow and that succeeds."""
        capabilities = await self.catalog.capabilities(target.store)
        last: PortError | None = None
        for strategy in self.strategies:
            if not capabilities.supports(*strategy.requires):
                continue
            try:
                return await strategy.checkout_url(target), strategy.name
            except PortError as exc:
                log.warning("checkout strategy %s failed: %s", strategy.name, exc)
                last = exc
        raise last or PortError("no checkout strategy applies", retryable=False)
