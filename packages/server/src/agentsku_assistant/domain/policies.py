"""Domain policies: URL safety, anti-hallucination, permission gating, locale, retrieval and
store metadata.

These are pure functions over domain models so every rule is unit-testable without I/O.
"""

import re
from collections.abc import Iterable, Sequence
from typing import Any
from urllib.parse import urlsplit

from pydantic import TypeAdapter

from .models import GroundedSnippet, PolicyDocument, ReviewSummary, Source

_GEORGIAN = re.compile(r"[\u10a0-\u10ff\u1c90-\u1cbf\u2d00-\u2d2f]")
_DIGITS = re.compile(r"\d[\d,.]*\d|\d")
_WORD = re.compile(r"\w{3,}", re.UNICODE)
_URL_SCHEME = re.compile(r"\b[a-z][a-z0-9+.-]*://", re.IGNORECASE)
_NAMESPACED = re.compile(r"^[a-z0-9-]+(\.[a-z0-9_-]+)+$")

STORE_METADATA_MAX_CHARS = 4_000
"""The most JSON (in UTF-8 bytes, so at least as many characters) one product's store metadata
may take in a tool result."""
_METADATA_MAX_DEPTH = 6
_JSON: TypeAdapter[Any] = TypeAdapter(Any)


_URL_TEXT = re.compile(r"\b[a-z][a-z0-9+.-]*://\S+", re.IGNORECASE)
POLICY_MAX_CHARS = 600
"""The longest policy summary the model is given."""


def without_links(text: str) -> str:
    """`text` with its links replaced by "(link)" and whitespace collapsed: links go to the
    shopper in cards, never to the model."""
    return " ".join(_URL_TEXT.sub("(link)", text).split())


def policy_terms(text: str) -> str:
    """A store policy's summary as the model may read it: without links, length bounded."""
    return without_links(text)[:POLICY_MAX_CHARS]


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


def store_metadata(raw: object, *, max_chars: int = STORE_METADATA_MAX_CHARS) -> dict[str, Any]:
    """The part of a store's product metadata the model may read.

    Stores put data UCP doesn't model (customs estimates, landed cost, fit research) under
    reverse-domain keys such as "com.example.deal"; only those keys are kept, so a store's other
    internals stay out of the prompt. Values pass the tool-result rules: strings holding a URL
    are dropped (links go to the shopper in cards, never to the model), a `*_minor` amount must
    be an integer, and nesting is bounded. Keys are kept in order while the JSON stays within
    `max_chars`; one that would exceed it is dropped whole.
    """
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {}
    size = 2
    for key, value in raw.items():
        if not isinstance(key, str) or not _NAMESPACED.match(key):
            continue
        clean = _clean_metadata(value, key, 0)
        if clean is None:
            continue
        entry = len(_JSON.dump_json({key: clean})) + 1
        if size + entry > max_chars:
            continue
        out[key] = clean
        size += entry
    return out


def _clean_metadata(value: object, key: str, depth: int) -> Any:
    """`value` within the tool-result rules, or None to drop it."""
    if key.endswith("_minor"):
        return value if type(value) is int else None
    match value:
        case bool() | int() | None:
            return value
        case float():
            return value if value == value and abs(value) != float("inf") else None
        case str():
            return None if _URL_SCHEME.search(value) else value[:500]
        case dict() if depth < _METADATA_MAX_DEPTH:
            items = {
                k: c
                for k, v in value.items()
                if isinstance(k, str) and (c := _clean_metadata(v, k, depth + 1)) is not None
            }
            return items or None
        case list() if depth < _METADATA_MAX_DEPTH:
            kept = [c for v in value[:50] if (c := _clean_metadata(v, "", depth + 1)) is not None]
            return kept or None
    return None
