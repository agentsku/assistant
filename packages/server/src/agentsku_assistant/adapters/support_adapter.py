"""SupportPort over HTTP: the store's llms.txt and configured policy pages, as plain text.

Fetched with the SSRF-guarded client from agentsku-ucp (HTTPS only, public IPs, no redirects)
and only from the store's own site; cached in Redis for an hour.
"""

import asyncio
import logging
from html.parser import HTMLParser

import httpx2
from pydantic import TypeAdapter, ValidationError

from ..domain import keys
from ..domain.models import MerchantConfig, PolicyDocument
from ..domain.policies import safe_https_url, same_site
from ..ports import CachePort

log = logging.getLogger(__name__)

_DOCS = TypeAdapter(list[PolicyDocument])
_MAX_BYTES = 256 * 1024
_MAX_CHARS = 40_000


class _TextExtractor(HTMLParser):
    """Visible text of an HTML page, with block elements on their own lines."""

    _SKIP = frozenset({"script", "style", "noscript", "svg", "nav", "footer", "header", "form"})
    _BLOCK = frozenset({"p", "div", "li", "br", "h1", "h2", "h3", "h4", "tr", "section", "article"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.title = ""
        self._skip = 0
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Track skipped regions, titles and block boundaries."""
        if tag in self._SKIP:
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        """Close skipped regions and titles."""
        if tag in self._SKIP and self._skip:
            self._skip -= 1
        elif tag == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        """Keep visible text."""
        if self._in_title:
            self.title += data
        elif not self._skip:
            self.parts.append(data)


def html_to_text(html: str) -> tuple[str, str]:
    """The title and visible text of `html`, whitespace collapsed per line."""
    parser = _TextExtractor()
    parser.feed(html)
    lines = (" ".join(line.split()) for line in "".join(parser.parts).splitlines())
    return " ".join(parser.title.split()), "\n".join(line for line in lines if line)


class HttpSupportAdapter:
    """SupportPort reading llms.txt and policy pages from the store's site."""

    def __init__(self, http: httpx2.AsyncClient, cache: CachePort) -> None:
        """Fetch through `http`, which should be `ucp.client.make_guarded_client()`."""
        self._http = http
        self._cache = cache

    async def documents(self, merchant: MerchantConfig) -> list[PolicyDocument]:
        """The merchant's policy texts; pages that fail to load are skipped."""
        key = keys.policy_docs(merchant.store_domain, merchant.policy_urls)
        cached = await self._cache.get(key)
        if cached is not None:
            try:
                return _DOCS.validate_python(cached)
            except ValidationError:
                pass
        urls = [f"https://{merchant.store_domain}/llms.txt", *merchant.policy_urls]
        safe = [
            u
            for u in dict.fromkeys(urls)
            if (s := safe_https_url(u)) and same_site(s, merchant.store_domain)
        ]
        fetched = await asyncio.gather(*(self._fetch(u) for u in safe))
        docs = [d for d in fetched if d is not None]
        if docs:
            await self._cache.set(key, _DOCS.dump_python(docs, mode="json"), keys.POLICY_DOCS_TTL)
        return docs

    async def _fetch(self, url: str) -> PolicyDocument | None:
        """One page as text, or None on any failure or non-text content."""
        try:
            response = await self._http.get(url, follow_redirects=False, timeout=8)
        except httpx2.HTTPError as exc:
            log.info("policy page %s failed: %s", url, exc)
            return None
        if response.status_code != 200 or len(response.content) > _MAX_BYTES:
            return None
        kind = response.headers.get("content-type", "").split(";")[0].strip().lower()
        body = response.text
        if kind == "text/html":
            title, text = html_to_text(body)
        elif kind in {"text/plain", "text/markdown", "text/x-markdown", ""}:
            title, text = "", body
        else:
            return None
        text = text.strip()[:_MAX_CHARS]
        if not text:
            return None
        return PolicyDocument(title=title or url.rsplit("/", 1)[-1] or url, url=url, text=text)
