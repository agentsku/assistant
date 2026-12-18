"""What the core needs from the outside world, as Protocols.

The domain, tools and orchestrator depend only on these. Adapters in `adapters/` implement them
against agentsku-ucp, Redis, Gemini and PydanticAI; tests implement them with in-memory fakes.
"""

from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Protocol

from pydantic import BaseModel

from .domain.models import (
    BuyerContext,
    Cart,
    CatalogPage,
    CatalogQuery,
    Feedback,
    GroundedSnippet,
    MerchantConfig,
    PolicyDocument,
    Product,
    ReviewSummary,
    SizeAdvice,
    StoreAnswer,
    StoreCapabilities,
    Thread,
    Turn,
)


class PortError(Exception):
    """An outbound dependency failed. `retryable` says whether trying again may help."""

    def __init__(self, message: str, *, retryable: bool = True) -> None:
        super().__init__(message)
        self.retryable = retryable


class TurnLimitExceeded(PortError):
    """A turn ran past its deadline or its token, cost or tool-call budget."""


class CatalogPort(Protocol):
    """A UCP store's catalog."""

    async def capabilities(self, store: str) -> StoreCapabilities:
        """What the store's `/.well-known/ucp` profile advertises."""
        ...

    async def search(
        self, store: str, query: CatalogQuery, buyer: BuyerContext | None = None
    ) -> CatalogPage:
        """A page of products matching `query`, at most `query.limit`, for `buyer` when known,
        continuing from `query.cursor`; with the next page's cursor when the store has more."""
        ...

    async def lookup(
        self, store: str, product_id: str, buyer: BuyerContext | None = None
    ) -> Product | None:
        """One product with live variants, for `buyer` when known, or None when the store doesn't
        sell it."""
        ...


class EnrichmentPort(Protocol):
    """Optional store-specific metadata (evidence labels, landed cost...) added to products."""

    async def enrich(self, products: list[Product]) -> list[Product]:
        """`products` with badges and extension metadata added; order and identity unchanged."""
        ...


class CartPort(Protocol):
    """A shopper's cart at a UCP store, one per shopper (tenant and thread) and store, shared with
    the cart checkout strategy."""

    async def view(self, store: str, tenant: str, thread_id: str) -> Cart | None:
        """The shopper's open cart at `store`, or None when there is none."""
        ...

    async def set_quantity(
        self, store: str, tenant: str, thread_id: str, variant_id: str, quantity: int
    ) -> Cart | None:
        """The cart with `variant_id` at `quantity` (0 removes it), opening one when needed; None
        when that leaves no cart."""
        ...


class AskPort(Protocol):
    """Questions answered by a store itself, over UCP Ask (read-only)."""

    async def ask(
        self,
        store: str,
        question: str,
        *,
        product_id: str | None = None,
        conversation_id: str | None = None,
        buyer: BuyerContext | None = None,
    ) -> StoreAnswer:
        """The store's answer to `question`, about `product_id` when given, continuing
        `conversation_id` when given."""
        ...


@dataclass(frozen=True, slots=True)
class CheckoutTarget:
    """What the shopper wants to buy."""

    store: str
    product_id: str
    variant_id: str
    quantity: int = 1
    product_url: str | None = None
    tenant: str = ""
    thread_id: str | None = None
    """The shopper's conversation, so a strategy can add to the basket it opened for them
    earlier at this store; None opens a new one."""


class CheckoutStrategy(Protocol):
    """One way to send a shopper to checkout: a store cart, a UCP checkout session, a page link.

    A strategy is tried only for stores that negotiated every capability in `requires`.
    """

    name: str
    requires: frozenset[str]

    async def checkout_url(self, target: CheckoutTarget) -> str:
        """The https:// URL that continues the purchase."""
        ...


@dataclass(frozen=True, slots=True)
class GroundedReviews:
    """A review summary and the snippets it must be grounded in."""

    summary: ReviewSummary
    snippets: tuple[GroundedSnippet, ...]


class ResearchPort(Protocol):
    """Grounded web research on a specific model."""

    async def reviews(self, brand: str, model: str, question: str) -> GroundedReviews:
        """Buyer-review consensus for `brand model`, answering `question`."""
        ...

    async def sizing(self, brand: str, model: str, constraints: str) -> SizeAdvice:
        """How `brand model` fits, considering the shopper's `constraints`."""
        ...


class SupportPort(Protocol):
    """A merchant's own policy and FAQ texts."""

    async def documents(self, merchant: MerchantConfig) -> list[PolicyDocument]:
        """llms.txt and configured policy pages, as plain text."""
        ...


class CachePort(Protocol):
    """A JSON key-value cache with TTLs."""

    async def get(self, key: str) -> Any | None:
        """The cached JSON value, or None."""
        ...

    async def set(self, key: str, value: Any, ttl: timedelta) -> None:
        """Cache a JSON-serializable value for `ttl`."""
        ...


class ThreadStore(Protocol):
    """Conversation persistence."""

    async def load(self, tenant: str, thread_id: str) -> Thread | None:
        """The thread, or None if unknown or expired."""
        ...

    async def save(self, thread: Thread, ttl: timedelta) -> None:
        """Persist `thread` for `ttl` after its latest turn."""
        ...

    async def claim(self, tenant: str, thread_id: str, ttl: timedelta) -> str | None:
        """Hold the thread for one turn: a token to release it with, or None when another turn
        holds it. The hold lapses after `ttl` if never released."""
        ...

    async def release(self, tenant: str, thread_id: str, token: str) -> None:
        """Let go of the thread, if `token` still holds it."""
        ...


class FeedbackStore(Protocol):
    """Shoppers' ratings of replies, per tenant."""

    async def record(self, tenant: str, feedback: Feedback) -> None:
        """Keep `feedback`; a second rating of the same reply replaces the first."""
        ...

    async def summary(self, tenant: str, limit: int = 100) -> FeedbackSummary:
        """How many replies were rated up and down, and the latest `limit` ratings."""
        ...


@dataclass(frozen=True, slots=True)
class FeedbackSummary:
    """A tenant's reply ratings."""

    up: int
    down: int
    recent: list[Feedback]


class RateLimiter(Protocol):
    """A distributed sliding-window limiter."""

    async def allow(self, key: str, limit: int, window: timedelta) -> bool:
        """Record one hit on `key`; False when it exceeds `limit` hits within `window`."""
        ...


class TenantDirectory(Protocol):
    """Merchant configuration by publishable key."""

    async def get(self, publishable_key: str) -> MerchantConfig | None:
        """The tenant, or None for an unknown key."""
        ...


type ToolHandler = Callable[[BaseModel], Awaitable[Any]]


@dataclass(frozen=True, slots=True)
class ToolSpec:
    """A tool bound for one turn: its name, description, typed arguments and handler.

    The handler receives validated `args_model` instances and returns JSON-serializable data for
    the model; UI events go to the turn's event sink, not through the return value.
    `instructions` is the tool's rule in the system prompt, empty for none. `cites_sources`
    declares that the result quotes source URLs for the model to cite (policy passages); every
    other tool keeps URLs out of its result, which the tool contract checks.
    """

    name: str
    description: str
    args_model: type[BaseModel]
    handler: ToolHandler
    status_label: str | None = None
    timeout_seconds: float = 15.0
    instructions: str = ""
    cites_sources: bool = False


@dataclass(frozen=True, slots=True)
class RunInfo:
    """Who a turn is for, so the runtime can label, trace and correlate it.

    `request_id` is unique per turn; `thread_id` is shared by every turn of a conversation.
    """

    tenant: str
    store: str
    thread_id: str
    request_id: str


@dataclass(slots=True)
class Usage:
    """Token usage for one turn."""

    input_tokens: int = 0
    output_tokens: int = 0
    requests: int = 0
    tool_calls: int = 0
    extra: dict[str, Any] = field(default_factory=dict)


class AgentRuntime(Protocol):
    """The LLM agent loop (the spec's LLMPort): PydanticAI today, swappable for ADK or LangGraph."""

    def stream(
        self,
        *,
        instructions: str,
        history: Sequence[Turn],
        message: str,
        tools: Sequence[ToolSpec],
        usage: Usage,
        run: RunInfo,
    ) -> AsyncIterator[str]:
        """Run one turn, calling `tools` as the model asks, and yield reply text deltas.

        Implementations add token counts to `usage` as the run proceeds, and raise
        TurnLimitExceeded when the turn passes its deadline or budget.
        """
        ...
