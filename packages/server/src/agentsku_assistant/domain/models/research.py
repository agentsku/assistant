"""Grounded answers about products: store answers, review summaries, fit and size advice, policies."""

from pydantic import BaseModel

from .base import FitMagnitude, FitVerdict, Sentiment


class StoreAnswer(BaseModel, frozen=True):
    """A store's own answer to a question (UCP Ask), and the conversation to continue it in."""

    text: str
    conversation_id: str | None = None


class Source(BaseModel, frozen=True):
    """A cited web source."""

    title: str
    url: str


class GroundedSnippet(BaseModel, frozen=True):
    """Text a grounded web search actually returned, with where it came from."""

    text: str
    source: Source


class ReviewSummary(BaseModel, frozen=True):
    """Buyer-review consensus for one model, grounded in cited sources."""

    brand: str
    model: str
    sentiment: Sentiment
    review_count_text: str | None = None
    """A review volume quoted verbatim from a source, e.g. "~420 reviews on RunRepeat"."""
    pros: tuple[str, ...] = ()
    cons: tuple[str, ...] = ()
    sources: tuple[Source, ...] = ()


FIT_METADATA_KEY = "dev.agentsku.fit"
"""The product metadata key under which a store supplies `FitData`, e.g.
{"dev.agentsku.fit": {"verdict": "runs_small", "magnitude": "half_size"}}. Store metadata keeps only
reverse-domain keys (see `policies.store_metadata`), so it can't be a bare "fit"."""


class FitData(BaseModel, frozen=True):
    """Pre-computed fit metadata a store or enrichment adapter may supply, under
    `FIT_METADATA_KEY`."""

    verdict: FitVerdict
    magnitude: FitMagnitude = "none"


class SizeAdvice(BaseModel, frozen=True):
    """How one model fits and which size to pick."""

    brand: str
    model: str
    verdict: FitVerdict
    magnitude: FitMagnitude = "none"
    recommended_size: str | None = None
    notes: str = ""
    sources: tuple[Source, ...] = ()


class PolicyDocument(BaseModel, frozen=True):
    """A merchant policy or FAQ text (llms.txt, shipping, returns...)."""

    title: str
    url: str
    text: str
