"""Research tools: research_reviews and research_model_sizing.

Both read the (brand, model) research cache first and call grounded web search only on a miss,
so the web is never searched on every turn.
"""

import logging
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from ..domain import keys
from ..domain.models import FIT_METADATA_KEY, Capability, FitData, ReviewSummary, SizeAdvice
from ..domain.policies import enforce_grounding
from ..ports import PortError, ToolSpec
from ..schemas import ReviewSummaryEvent, SizeAdviceEvent
from .context import TurnContext
from .registry import Requires, Tool

log = logging.getLogger(__name__)


class ResearchReviewsArgs(BaseModel):
    """Arguments of research_reviews."""

    brand: str = Field(min_length=1, max_length=80)
    model: str = Field(min_length=1, max_length=120, description="Exact model name, e.g. 530.")
    question: str = Field(
        default="overall sentiment, quality and durability",
        max_length=300,
        description="What the shopper wants to know.",
    )


class ResearchReviews(Tool):
    """research_reviews: grounded buyer-review consensus with sources."""

    name = "research_reviews"
    requires = Requires(ports=frozenset({"research"}))

    def bind(self, ctx: TurnContext) -> ToolSpec:
        """Bind to `ctx`."""
        research = ctx.ports.research
        assert research is not None  # noqa: S101

        async def handler(args: BaseModel) -> dict[str, Any]:
            assert isinstance(args, ResearchReviewsArgs)  # noqa: S101
            key = keys.research("reviews", args.brand, args.model)
            summary = await _cached(ctx, key, ReviewSummary)
            if summary is None:
                grounded = await research.reviews(args.brand, args.model, args.question)
                summary = enforce_grounding(grounded.summary, grounded.snippets)
                if summary.sources:
                    await ctx.ports.cache.set(
                        key, summary.model_dump(mode="json"), keys.RESEARCH_TTL
                    )
            ctx.emit(ReviewSummaryEvent.from_summary(summary))
            return summary.model_dump(mode="json", exclude={"sources"}) | {
                "source_count": len(summary.sources)
            }

        return ToolSpec(
            name=self.name,
            description="Research what buyers say about a specific model across the web:"
            " sentiment, pros and cons, with sources.",
            args_model=ResearchReviewsArgs,
            handler=handler,
            status_label="Checking buyer reviews...",
            timeout_seconds=30.0,
            instructions="Call research_reviews only when the shopper asks about reviews,"
            " quality, durability or overall opinion. Quote a review count only if the tool"
            " returned one.",
        )


class ResearchSizingArgs(BaseModel):
    """Arguments of research_model_sizing."""

    brand: str = Field(min_length=1, max_length=80)
    model: str = Field(min_length=1, max_length=120)
    constraints: str = Field(
        default="",
        max_length=300,
        description="Shopper specifics: usual size, wide or narrow feet, EU/US conversion.",
    )
    product_id: str | None = Field(
        default=None, description="This store's product id, to use its own fit data first."
    )


class ResearchModelSizing(Tool):
    """research_model_sizing: fit verdict and size recommendation for one model."""

    name = "research_model_sizing"
    requires = Requires(ports=frozenset({"research"}))

    def bind(self, ctx: TurnContext) -> ToolSpec:
        """Bind to `ctx`."""
        research = ctx.ports.research
        assert research is not None  # noqa: S101

        async def handler(args: BaseModel) -> dict[str, Any]:
            assert isinstance(args, ResearchSizingArgs)  # noqa: S101
            advice = await self._store_fit(ctx, args) if not args.constraints else None
            key = keys.research("sizing", args.brand, args.model)
            if advice is None and not args.constraints:
                advice = await _cached(ctx, key, SizeAdvice)
            if advice is None:
                advice = await research.sizing(args.brand, args.model, args.constraints)
                if not args.constraints and advice.sources:
                    await ctx.ports.cache.set(
                        key, advice.model_dump(mode="json"), keys.RESEARCH_TTL
                    )
            ctx.emit(SizeAdviceEvent.from_advice(advice))
            return advice.model_dump(mode="json", exclude={"sources"}) | {
                "source_count": len(advice.sources)
            }

        return ToolSpec(
            name=self.name,
            description="Find how a specific model fits (true to size, runs small or large)"
            " and which size to pick.",
            args_model=ResearchSizingArgs,
            handler=handler,
            status_label="Checking sizing...",
            timeout_seconds=30.0,
            instructions="Call research_model_sizing when the shopper asks how a specific model"
            " fits or which size to choose; include constraints like wide feet or EU/US"
            " conversion.",
        )

    @staticmethod
    async def _store_fit(ctx: TurnContext, args: ResearchSizingArgs) -> SizeAdvice | None:
        """Advice from the store's pre-computed fit metadata, if the product carries it. A failed
        lookup is no advice: the caller falls back to the cache and web research."""
        if not args.product_id or not ctx.capabilities.supports(Capability.CATALOG):
            return None
        try:
            product = await ctx.ports.catalog.lookup(
                ctx.merchant.store_domain, args.product_id, ctx.buyer
            )
        except PortError as exc:
            log.warning("store fit lookup failed; researching instead: %s", exc)
            return None
        raw = product.extensions.get(FIT_METADATA_KEY) if product else None
        if raw is None:
            return None
        try:
            fit = FitData.model_validate(raw)
        except ValidationError:
            return None
        if fit.verdict == "unknown":
            return None
        return SizeAdvice(
            brand=args.brand,
            model=args.model,
            verdict=fit.verdict,
            magnitude=fit.magnitude,
            notes="From the store's fit data.",
        )


async def _cached[T: BaseModel](ctx: TurnContext, key: str, model: type[T]) -> T | None:
    """The cached value at `key` parsed as `model`, or None when missing or unreadable."""
    raw = await ctx.ports.cache.get(key)
    if raw is None:
        return None
    try:
        return model.model_validate(raw)
    except ValidationError:
        return None
