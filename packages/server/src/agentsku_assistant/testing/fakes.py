"""In-memory fakes for every port, so tests (the assistant's and plugins') run with zero network
calls.
"""

import secrets
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from pydantic import JsonValue

from ..domain.models import (
    BuyerContext,
    Capability,
    Cart,
    CartLine,
    CatalogPage,
    CatalogQuery,
    Feedback,
    GroundedSnippet,
    MerchantConfig,
    PolicyDocument,
    Product,
    ProductVariant,
    ReviewSummary,
    SizeAdvice,
    Source,
    StoreAnswer,
    StoreCapabilities,
    StorePolicy,
    SupportContact,
    Thread,
    Turn,
)
from ..ports import FeedbackSummary, GroundedReviews, PortError, RunInfo, ToolSpec, Usage


def product(
    pid: str = "p1",
    store: str = "shop.example",
    *,
    title: str = "Runner 530",
    brand: str = "New Balance",
    sizes: Sequence[tuple[str, bool]] = (("42", True), ("43", True), ("44", False)),
    price: int = 12000,
    compare_at: int | None = 15000,
    currency: str = "USD",
    extensions: dict[str, JsonValue] | None = None,
    policies: Sequence[StorePolicy] = (),
) -> Product:
    """A product with one variant per size."""
    return Product(
        id=pid,
        store_domain=store,
        title=title,
        brand=brand,
        url=f"https://{store}/p/{pid}",
        image_url=f"https://{store}/img/{pid}.webp",
        variants=tuple(
            ProductVariant(
                id=f"{pid}-{size}",
                options={"size": size},
                price_minor=price,
                compare_at_minor=compare_at,
                currency=currency,
                in_stock=stock,
            )
            for size, stock in sizes
        ),
        extensions=extensions or {},
        policies=tuple(policies),
    )


def merchant(**overrides: Any) -> MerchantConfig:
    """A tenant for shop.example."""
    values: dict[str, Any] = {
        "publishable_key": "pk_test_shop",
        "store_domain": "shop.example",
        "name": "Shop",
        "allowed_origins": ("https://shop.example",),
        "support": SupportContact(url="https://t.me/shop_support"),
    }
    return MerchantConfig(**(values | overrides))


@dataclass
class FakeCatalog:
    """CatalogPort over a dict of products per store."""

    products: dict[str, list[Product]] = field(default_factory=dict)
    caps: StoreCapabilities = field(
        default_factory=lambda: StoreCapabilities.of(Capability.CATALOG)
    )
    failing: set[str] = field(default_factory=set)
    searches: list[tuple[str, CatalogQuery]] = field(default_factory=list)
    page_size: int | None = None
    """Results per page, continued with a cursor; None returns every match at once."""
    buyers: list[BuyerContext | None] = field(default_factory=list)
    """The buyer context of every search and lookup, in order."""

    async def capabilities(self, store: str) -> StoreCapabilities:
        """`caps`, or a PortError for a failing store."""
        if store in self.failing:
            raise PortError("discovery failed")
        return self.caps

    async def search(
        self, store: str, query: CatalogQuery, buyer: BuyerContext | None = None
    ) -> CatalogPage:
        """Products of `store` whose title contains any word of the query, `page_size` at a time
        when set (the cursor is the offset)."""
        self.searches.append((store, query))
        self.buyers.append(buyer)
        if store in self.failing:
            raise PortError(f"{store} down")
        words = query.query.lower().split()
        found = [
            p for p in self.products.get(store, []) if any(w in p.title.lower() for w in words)
        ]
        if self.page_size is None:
            return CatalogPage(products=found)
        start = int(query.cursor or 0)
        end = start + self.page_size
        return CatalogPage(
            products=found[start:end], next_cursor=str(end) if end < len(found) else None
        )

    async def lookup(
        self, store: str, product_id: str, buyer: BuyerContext | None = None
    ) -> Product | None:
        """The product with `product_id` in `store`, or None."""
        self.buyers.append(buyer)
        return next((p for p in self.products.get(store, []) if p.id == product_id), None)


@dataclass
class MemoryCache:
    """CachePort in a dict, ignoring TTLs."""

    data: dict[str, Any] = field(default_factory=dict)

    async def get(self, key: str) -> Any | None:
        """The stored value, or None."""
        return self.data.get(key)

    async def set(self, key: str, value: Any, ttl: timedelta) -> None:
        """Store `value`; the TTL is ignored."""
        self.data[key] = value


@dataclass
class MemoryThreads:
    """ThreadStore in a dict."""

    data: dict[tuple[str, str], str] = field(default_factory=dict)
    holds: dict[tuple[str, str], str] = field(default_factory=dict)

    async def load(self, tenant: str, thread_id: str) -> Thread | None:
        """The saved thread, or None."""
        raw = self.data.get((tenant, thread_id))
        return Thread.model_validate_json(raw) if raw else None

    async def save(self, thread: Thread, ttl: timedelta) -> None:
        """Save `thread` as JSON; the TTL is ignored."""
        self.data[(thread.tenant, thread.id)] = thread.model_dump_json()

    async def claim(self, tenant: str, thread_id: str, ttl: timedelta) -> str | None:
        """A token, or None while the thread is held; holds never lapse."""
        if (tenant, thread_id) in self.holds:
            return None
        token = secrets.token_hex(8)
        self.holds[(tenant, thread_id)] = token
        return token

    async def release(self, tenant: str, thread_id: str, token: str) -> None:
        """Drop the hold if `token` owns it."""
        if self.holds.get((tenant, thread_id)) == token:
            del self.holds[(tenant, thread_id)]


@dataclass
class CountingLimiter:
    """RateLimiter allowing `limit` hits per key, ever."""

    hits: dict[str, int] = field(default_factory=dict)

    async def allow(self, key: str, limit: int, window: timedelta) -> bool:
        """Count a hit; False beyond `limit`."""
        self.hits[key] = self.hits.get(key, 0) + 1
        return self.hits[key] <= limit


@dataclass
class FakeResearch:
    """ResearchPort returning canned results and counting calls."""

    count_text: str | None = "~420 reviews on RunRepeat"
    snippet_text: str = "RunRepeat aggregates ~420 reviews; most say the 530 is comfy."
    calls: list[str] = field(default_factory=list)

    async def reviews(self, brand: str, model: str, question: str) -> GroundedReviews:
        """A positive summary citing one real and one invented source."""
        self.calls.append(f"reviews:{brand}:{model}")
        source = Source(title="RunRepeat", url="https://runrepeat.com/nb-530")
        summary = ReviewSummary(
            brand=brand,
            model=model,
            sentiment="positive",
            review_count_text=self.count_text,
            pros=("comfortable",),
            cons=("sole wears fast",),
            sources=(source, Source(title="Made up", url="https://invented.example/x")),
        )
        return GroundedReviews(
            summary=summary, snippets=(GroundedSnippet(text=self.snippet_text, source=source),)
        )

    async def sizing(self, brand: str, model: str, constraints: str) -> SizeAdvice:
        """Runs small by half a size."""
        self.calls.append(f"sizing:{brand}:{model}:{constraints}")
        return SizeAdvice(
            brand=brand,
            model=model,
            verdict="runs_small",
            magnitude="half_size",
            recommended_size="43.5",
            sources=(Source(title="Fit guide", url="https://fit.example/530"),),
        )


@dataclass
class FakeSupport:
    """SupportPort with fixed documents."""

    docs: list[PolicyDocument] = field(
        default_factory=lambda: [
            PolicyDocument(
                title="Shipping",
                url="https://shop.example/llms.txt",
                text="Shipping to Georgia takes 7-10 days. Customs duty applies above 300 GEL.",
            ),
            PolicyDocument(
                title="Returns",
                url="https://shop.example/returns",
                text="Returns are accepted within 14 days if unworn.",
            ),
        ]
    )

    async def documents(self, merchant: MerchantConfig) -> list[PolicyDocument]:
        """`docs`."""
        return self.docs


@dataclass
class ScriptedRuntime:
    """AgentRuntime that calls tools from a script, then streams fixed text.

    Each script step is (tool name, args dict); results are recorded in `results`, and the
    tools offered and instructions given in the last turn in `seen_tools` and
    `seen_instructions`.
    """

    script: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    reply: tuple[str, ...] = ("Here ", "you go.")
    fail: bool = False
    results: list[Any] = field(default_factory=list)
    seen_tools: list[str] = field(default_factory=list)
    seen_history: list[Turn] = field(default_factory=list)
    seen_instructions: str = ""
    seen_run: RunInfo | None = None

    async def stream(
        self,
        *,
        instructions: str,
        history: Sequence[Turn],
        message: str,
        tools: Sequence[ToolSpec],
        usage: Usage,
        run: RunInfo,
    ) -> AsyncIterator[str]:
        """Run the script against `tools`, then yield `reply`."""
        self.seen_run = run
        self.seen_tools = [t.name for t in tools]
        self.seen_history = list(history)
        self.seen_instructions = instructions
        by_name = {t.name: t for t in tools}
        for name, args in self.script:
            spec = by_name[name]
            self.results.append(await spec.handler(spec.args_model.model_validate(args)))
        if self.fail:
            raise RuntimeError("model exploded")
        usage.input_tokens += 10
        usage.output_tokens += 5
        usage.requests += 1
        for chunk in self.reply:
            yield chunk


@dataclass
class FakeCarts:
    """CartPort in memory: one cart per (store, tenant, thread), every line priced at 1000."""

    carts: dict[tuple[str, str, str], dict[str, int]] = field(default_factory=dict)

    async def view(self, store: str, tenant: str, thread_id: str) -> Cart | None:
        """The cart, or None when it is empty."""
        return self._cart(store, tenant, thread_id)

    async def set_quantity(
        self, store: str, tenant: str, thread_id: str, variant_id: str, quantity: int
    ) -> Cart | None:
        """Set `variant_id` to `quantity` (0 removes it)."""
        lines = self.carts.setdefault((store, tenant, thread_id), {})
        lines.pop(variant_id, None)
        if quantity > 0:
            lines[variant_id] = quantity
        return self._cart(store, tenant, thread_id)

    def _cart(self, store: str, tenant: str, thread_id: str) -> Cart | None:
        lines = self.carts.get((store, tenant, thread_id)) or {}
        if not lines:
            return None
        return Cart(
            id=f"cart-{thread_id}",
            store=store,
            lines=tuple(
                CartLine(variant_id=v, title=v, quantity=q, unit_price_minor=1000, currency="USD")
                for v, q in lines.items()
            ),
            total_minor=1000 * sum(lines.values()),
            currency="USD",
            continue_url=f"https://{store}/cart/{thread_id}",
        )


@dataclass
class FakeAsk:
    """AskPort that answers every question the same way and records what it was asked."""

    answer: str = "We ship to Georgia within 10 days."
    asked: list[tuple[str, str, str | None, str | None]] = field(default_factory=list)
    """(store, question, product_id, conversation_id) per question."""

    async def ask(
        self,
        store: str,
        question: str,
        *,
        product_id: str | None = None,
        conversation_id: str | None = None,
        buyer: BuyerContext | None = None,
    ) -> StoreAnswer:
        """The fixed answer, in conversation "conv-1"."""
        self.asked.append((store, question, product_id, conversation_id))
        return StoreAnswer(text=self.answer, conversation_id="conv-1")


@dataclass
class MemoryFeedback:
    """FeedbackStore in memory, by tenant and (thread, turn)."""

    ratings: dict[str, dict[tuple[str, str], Feedback]] = field(default_factory=dict)

    async def record(self, tenant: str, feedback: Feedback) -> None:
        """Keep `feedback`, replacing an earlier rating of the same reply."""
        self.ratings.setdefault(tenant, {})[(feedback.thread_id, feedback.turn_id)] = feedback

    async def summary(self, tenant: str, limit: int = 100) -> FeedbackSummary:
        """Counts and the latest `limit` ratings, newest first."""
        entries = sorted(self.ratings.get(tenant, {}).values(), key=lambda f: f.at, reverse=True)
        up = sum(1 for f in entries if f.rating == "up")
        return FeedbackSummary(up=up, down=len(entries) - up, recent=entries[:limit])
