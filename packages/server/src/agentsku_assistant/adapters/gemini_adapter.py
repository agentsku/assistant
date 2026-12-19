"""ResearchPort over agentsku-researcher's grounded research, with Gemini and Grounding with Google
Search.

Each request is a grounded search, whose metadata says which sentence came from which page, then a
structured extraction over that grounded text alone; the library keeps only what the grounding
supports. This adapter turns its results into the assistant's domain types and its failures into
`PortError`. The core applies `policies.enforce_grounding` again on top.
"""

import httpx2
from google import genai
from researcher import GroundedResearcher, ResearchError
from researcher.gemini import GeminiClient, gemini_client

from ..domain.models import GroundedSnippet, ReviewSummary, SizeAdvice
from ..ports import GroundedReviews, PortError

__all__ = ["GeminiResearchAdapter", "gemini_client"]


class GeminiResearchAdapter:
    """ResearchPort using one Gemini model for grounded search and extraction."""

    def __init__(
        self,
        *,
        client: genai.Client,
        model: str,
        http: httpx2.AsyncClient,
        concurrency: int = 4,
    ) -> None:
        """Call `model` through `client`, at most `concurrency` calls at a time; `http` resolves
        grounding redirect links."""
        gemini = GeminiClient(client, model=model, http=http, concurrency=concurrency)
        self._research = GroundedResearcher(search=gemini, llm=gemini)

    async def reviews(self, brand: str, model: str, question: str) -> GroundedReviews:
        """Grounded buyer-review consensus for one model."""
        try:
            found = await self._research.reviews(brand, model, question)
        except ResearchError as exc:
            raise PortError(f"review research failed: {exc}") from exc
        return GroundedReviews(
            summary=ReviewSummary.model_validate(found.summary.model_dump()),
            snippets=tuple(GroundedSnippet.model_validate(s.model_dump()) for s in found.snippets),
        )

    async def sizing(self, brand: str, model: str, constraints: str) -> SizeAdvice:
        """Grounded fit verdict for one model."""
        try:
            advice = await self._research.sizing(brand, model, constraints)
        except ResearchError as exc:
            raise PortError(f"sizing research failed: {exc}") from exc
        return SizeAdvice.model_validate(advice.model_dump())
