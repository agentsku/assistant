"""Domain policies: URL safety, anti-hallucination, permission gating, locale and retrieval.

These are pure functions over domain models so every rule is unit-testable without I/O.
"""

import re
from collections.abc import Iterable, Sequence
from urllib.parse import urlsplit

from .models import GroundedSnippet, PolicyDocument, ReviewSummary, Source, Thread

_GEORGIAN = re.compile(r"[\u10a0-\u10ff\u1c90-\u1cbf\u2d00-\u2d2f]")
_DIGITS = re.compile(r"\d[\d,.]*\d|\d")
_WORD = re.compile(r"\w{3,}", re.UNICODE)


def safe_https_url(url: object) -> str | None:
    """`url` when it is an absolute https:// URL with a host and no credentials, else None.

    Rejects javascript:, data:, protocol-relative and http:// URLs so nothing a merchant or a
    search result supplies can run script or downgrade the widget's links.
    """
    if not isinstance(url, str) or len(url) > 2048:
        return None
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return None
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        return None
    return parts.geturl()


def same_site(url: str, domain: str) -> bool:
    """True when `url`'s host is `domain` or one of its subdomains."""
    host = (urlsplit(url).hostname or "").lower()
    domain = domain.lower().removeprefix("www.")
    return host == domain or host.endswith("." + domain)


def _numbers(text: str) -> set[str]:
    """The numbers in `text`, with grouping separators removed."""
    return {re.sub(r"[,.]", "", m) for m in _DIGITS.findall(text)}


def review_count_is_grounded(count_text: str | None, snippets: Iterable[GroundedSnippet]) -> bool:
    """True when every number in `count_text` appears verbatim in some grounded snippet.

    The rule behind it: never invent review counts. A count survives only when the search
    actually returned it.
    """
    if not count_text:
        return False
    wanted = _numbers(count_text)
    if not wanted:
        return False
    return any(wanted <= _numbers(snippet.text) for snippet in snippets)


def enforce_grounding(summary: ReviewSummary, snippets: Sequence[GroundedSnippet]) -> ReviewSummary:
    """`summary` with an ungrounded review count removed and sources limited to the cited ones.

    Sources the model names but the search never returned are dropped, so every link a shopper
    sees came from the grounding metadata.
    """
    cited = {s.source.url: s.source for s in snippets}
    sources = tuple(cited[s.url] for s in summary.sources if s.url in cited) or tuple(
        _dedupe(s.source for s in snippets)
    )
    count = (
        summary.review_count_text
        if review_count_is_grounded(summary.review_count_text, snippets)
        else None
    )
    return summary.model_copy(update={"review_count_text": count, "sources": sources[:8]})


def _dedupe(sources: Iterable[Source]) -> list[Source]:
    """Sources in order, first occurrence of each URL."""
    seen: dict[str, Source] = {}
    for source in sources:
        seen.setdefault(source.url, source)
    return list(seen.values())


def connected_search_allowed(thread: Thread) -> bool:
    """True when the assistant has asked to search connected stores and awaits an answer.

    Live search across other stores happens only after the shopper is asked; the tool is not even
    offered to the model until the primary catalog came back empty and the question was put.
    """
    return thread.pending_connected_search is not None


def detect_locale(text: str, requested: str | None, default: str) -> str:
    """The reply language: an explicit request wins, then Georgian script, then `default`."""
    if requested and requested != "auto":
        return requested
    if _GEORGIAN.search(text):
        return "ka"
    return default


def rank_policy_passages(
    docs: Sequence[PolicyDocument], question: str, *, limit: int = 4, window: int = 900
) -> list[PolicyDocument]:
    """The `limit` policy passages that share the most words with `question`.

    Each document is cut into overlapping windows of about `window` characters and scored by
    word overlap: cheap, deterministic, and enough to ground answers in a store's own policy text.
    """
    terms = {w.lower() for w in _WORD.findall(question)}
    scored: list[tuple[int, int, PolicyDocument]] = []
    for doc_index, doc in enumerate(docs):
        text = doc.text
        step = max(window // 2, 1)
        for start in range(0, max(len(text), 1), step):
            chunk = text[start : start + window]
            if not chunk.strip():
                continue
            words = {w.lower() for w in _WORD.findall(chunk)}
            score = len(terms & words)
            if score:
                passage = doc.model_copy(update={"text": chunk})
                scored.append((score, -doc_index, passage))
            if start + window >= len(text):
                break
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [passage for _, _, passage in scored[:limit]]
