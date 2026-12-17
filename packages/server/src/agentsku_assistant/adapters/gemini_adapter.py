"""ResearchPort over Gemini with Grounding with Google Search.

Each request is two calls: a grounded search whose metadata says which sentence came from which
page, then a structured extraction over that grounded text alone. The core then keeps only what
the grounding supports (see `policies.enforce_grounding`).
"""

import asyncio
import logging
from urllib.parse import urlsplit

import httpx2
from google import genai
from google.auth.credentials import Credentials
from google.genai import errors, types
from pydantic import BaseModel, Field, ValidationError

from ..domain.models import (
    FitMagnitude,
    FitVerdict,
    GroundedSnippet,
    ReviewSummary,
    Sentiment,
    SizeAdvice,
    Source,
)
from ..ports import GroundedReviews, PortError

log = logging.getLogger(__name__)

_SEARCH = types.Tool(google_search=types.GoogleSearch())
_REDIRECT_HOST = "vertexaisearch.cloud.google.com"
_RETRY_STATUSES = [408, 429, 500, 502, 503, 504]


def gemini_client(
    *,
    http: httpx2.AsyncClient,
    api_key: str | None = None,
    project: str | None = None,
    location: str = "global",
    credentials: Credentials | None = None,
) -> genai.Client:
    """A Gemini client: the Gemini Developer API with `api_key`, or Vertex AI in `project`.

    Vertex AI bills the Google Cloud project, so trial and startup credits pay for it; it
    authenticates with Application Default Credentials (on a GCE VM, the attached service account)
    unless `credentials` are given. `http` must not follow redirects, so a credential never leaves
    Google's hosts.
    """
    options = types.HttpOptions(
        httpx_async_client=http,
        timeout=60_000,
        retry_options=types.HttpRetryOptions(
            attempts=3, initial_delay=1.0, max_delay=10, http_status_codes=_RETRY_STATUSES
        ),
    )
    if project:
        return genai.Client(
            enterprise=True,
            project=project,
            location=location,
            credentials=credentials,
            http_options=options,
        )
    if not api_key:
        raise ValueError("a Gemini API key or a Google Cloud project is required")
    return genai.Client(api_key=api_key, http_options=options)


class _ReviewDraft(BaseModel):
    """What the extraction step returns for reviews."""

    sentiment: Sentiment
    review_count_text: str | None = Field(
        default=None,
        description="A review count exactly as written in the text, with where it is from;"
        " null if the text states none.",
    )
    pros: list[str] = Field(default_factory=list, max_length=5)
    cons: list[str] = Field(default_factory=list, max_length=5)


class _SizingDraft(BaseModel):
    """What the extraction step returns for sizing."""

    verdict: FitVerdict
    magnitude: FitMagnitude = "none"
    recommended_size: str | None = None
    notes: str = Field(default="", max_length=400)


_EXTRACT_SYSTEM = (
    "Extract facts only from the text given. If the text does not state something, leave it"
    " null or say unknown. Never estimate or invent numbers."
)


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
        """Call `model` through `client`; `http` resolves grounding redirect links."""
        self._model = model
        self._http = http
        self._client = client
        self._slots = asyncio.Semaphore(concurrency)

    async def reviews(self, brand: str, model: str, question: str) -> GroundedReviews:
        """Grounded buyer-review consensus for one model."""
        text, snippets = await self._grounded(
            f"What do buyers and reviewers say about the {brand} {model}? Focus on: {question}."
            " Mention how many reviews a source has only if it states it."
        )
        draft = await self._extract(text, _ReviewDraft)
        summary = ReviewSummary(
            brand=brand,
            model=model,
            sentiment=draft.sentiment if snippets else "unknown",
            review_count_text=draft.review_count_text,
            pros=tuple(draft.pros),
            cons=tuple(draft.cons),
            sources=tuple(dict.fromkeys(s.source for s in snippets)),
        )
        return GroundedReviews(summary=summary, snippets=tuple(snippets))

    async def sizing(self, brand: str, model: str, constraints: str) -> SizeAdvice:
        """Grounded fit verdict for one model."""
        prompt = (
            f'"{brand} {model}" sizing fit: true to size, runs small or runs large? By how much?'
        )
        if constraints:
            prompt += f" Shopper details: {constraints}."
        text, snippets = await self._grounded(prompt)
        if not snippets:
            return SizeAdvice(brand=brand, model=model, verdict="unknown")
        draft = await self._extract(text, _SizingDraft)
        return SizeAdvice(
            brand=brand,
            model=model,
            verdict=draft.verdict,
            magnitude=draft.magnitude if draft.verdict in {"runs_small", "runs_large"} else "none",
            recommended_size=draft.recommended_size,
            notes=draft.notes,
            sources=tuple(dict.fromkeys(s.source for s in snippets))[:6],
        )

    async def _grounded(self, prompt: str) -> tuple[str, list[GroundedSnippet]]:
        """The grounded answer to `prompt` and each supported sentence with its source page."""
        response = await self._generate(prompt, types.GenerateContentConfig(tools=[_SEARCH]))
        candidate = response.candidates[0] if response.candidates else None
        grounding = candidate.grounding_metadata if candidate else None
        chunks = (grounding.grounding_chunks if grounding else None) or []
        supports = (grounding.grounding_supports if grounding else None) or []
        sources: list[Source | None] = await asyncio.gather(*(self._source(c) for c in chunks))
        snippets: list[GroundedSnippet] = []
        for support in supports:
            text = support.segment.text if support.segment else None
            if not text:
                continue
            snippets.extend(
                GroundedSnippet(text=text, source=source)
                for index in support.grounding_chunk_indices or []
                if 0 <= index < len(sources) and (source := sources[index])
            )
        return response.text or "", snippets

    async def _source(self, chunk: types.GroundingChunk) -> Source | None:
        """The cited page behind a grounding chunk, with Google's redirect link resolved."""
        web = chunk.web
        if not web or not web.uri:
            return None
        url = await self._resolve(web.uri)
        if url is None:
            return None
        title = web.title or web.domain or (urlsplit(url).hostname or url)
        return Source(title=title, url=url)

    async def _resolve(self, uri: str) -> str | None:
        """The https page a grounding redirect points to, or `uri` when it isn't a redirect."""
        try:
            parts = urlsplit(uri)
        except ValueError:
            return None
        if parts.hostname != _REDIRECT_HOST:
            return uri if parts.scheme == "https" else None
        try:
            response = await self._http.head(uri, follow_redirects=False, timeout=5)
        except httpx2.HTTPError as exc:
            log.debug("could not resolve grounding link: %s", exc)
            return None
        location = response.headers.get("location", "")
        return location if response.is_redirect and location.startswith("https://") else None

    async def _extract[T: BaseModel](self, text: str, schema: type[T]) -> T:
        """`schema` filled from `text` alone."""
        response = await self._generate(
            text or "(no text)",
            types.GenerateContentConfig(
                system_instruction=_EXTRACT_SYSTEM,
                response_mime_type="application/json",
                response_json_schema=schema.model_json_schema(),
            ),
        )
        if not response.text:
            raise PortError("research extraction returned nothing")
        try:
            return schema.model_validate_json(response.text)
        except ValidationError as exc:
            raise PortError(f"research extraction returned invalid {schema.__name__}") from exc

    async def _generate(
        self, contents: str, config: types.GenerateContentConfig
    ) -> types.GenerateContentResponse:
        """One bounded-concurrency call; API and transport failures raise PortError."""
        async with self._slots:
            try:
                return await self._client.aio.models.generate_content(
                    model=self._model, contents=contents, config=config
                )
            except errors.APIError as exc:
                raise PortError(f"Gemini API error {exc.code}: {exc.message}") from exc
            except httpx2.HTTPError as exc:
                raise PortError(f"Gemini unreachable: {exc}") from exc
