"""What a tool sees during one turn."""

from collections.abc import Callable
from dataclasses import dataclass

from ..domain.models import BuyerContext, MerchantConfig, StoreCapabilities, Thread
from ..ports import (
    AskPort,
    CachePort,
    CartPort,
    CatalogPort,
    EnrichmentPort,
    ResearchPort,
    SupportPort,
)
from ..schemas import WireModel

type Emit = Callable[[WireModel], None]


@dataclass(frozen=True, slots=True)
class Ports:
    """The outbound ports tools may use. Optional ports disable the tools that need them."""

    catalog: CatalogPort
    cache: CachePort
    research: ResearchPort | None = None
    support: SupportPort | None = None
    enrichment: EnrichmentPort | None = None
    cart: CartPort | None = None
    ask: AskPort | None = None


@dataclass(slots=True)
class TurnContext:
    """One turn: the tenant, what its store can do, the thread, and the event sink.

    `consent_query` is the connected-store search the shopper was asked about last turn, if any;
    it is taken off the thread when the turn starts so permission never outlives one reply.
    """

    merchant: MerchantConfig
    capabilities: StoreCapabilities
    thread: Thread
    locale: str
    ports: Ports
    emit: Emit
    consent_query: str | None = None

    @property
    def buyer(self) -> BuyerContext:
        """The shopper as stores should see them: this turn's language and the tenant's country."""
        return BuyerContext(language=self.locale, country=self.merchant.buyer_country)
