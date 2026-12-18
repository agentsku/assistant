"""Access guards for inbound requests: publishable key, Origin allowlist, rate limit.

Framework-free so any inbound adapter (HTTP today, Telegram or MCP later) applies the same rules.
"""

import logging
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from ..domain import keys
from ..domain.models import MerchantConfig
from ..ports import RateLimiter, TenantDirectory

log = logging.getLogger(__name__)


class AccessDenied(Exception):
    """The request may not proceed. `status` is the HTTP status an HTTP adapter should use."""

    def __init__(self, code: str, message: str, status: int) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


def normalize_origin(origin: str | None) -> str | None:
    """`scheme://host[:port]` lowercased, or None when `origin` isn't an http(s) origin."""
    if not origin:
        return None
    try:
        parts = urlsplit(origin.strip())
        port = parts.port
    except ValueError:
        return None
    if parts.scheme not in {"https", "http"} or not parts.hostname or parts.path not in {"", "/"}:
        return None
    default = {"https": 443, "http": 80}[parts.scheme]
    suffix = f":{port}" if port and port != default else ""
    return f"{parts.scheme}://{parts.hostname.lower()}{suffix}"


def origin_allowed(merchant: MerchantConfig, origin: str | None) -> bool:
    """True when `origin` exactly matches one of the tenant's allowed origins."""
    wanted = normalize_origin(origin)
    if wanted is None:
        return False
    return any(normalize_origin(o) == wanted for o in merchant.allowed_origins)


@dataclass(frozen=True, slots=True)
class AccessGuard:
    """Resolves the tenant for a request and enforces Origin and rate limits."""

    tenants: TenantDirectory
    limiter: RateLimiter
    checkout_per_minute: int = field(default=10)
    feedback_per_minute: int = field(default=30)
    """Reply ratings per key and IP per minute."""
    """Checkout handoffs per key and IP per minute. Each may create a UCP checkout session on the
    store, so the budget is far below chat's."""

    async def tenant(self, publishable_key: str | None, origin: str | None) -> MerchantConfig:
        """The tenant for `publishable_key` when `origin` may use it; else AccessDenied."""
        if not publishable_key or not publishable_key.startswith(("pk_live_", "pk_test_")):
            raise AccessDenied("invalid_key", "Missing or malformed publishable key.", 401)
        merchant = await self.tenants.get(publishable_key)
        if merchant is None:
            raise AccessDenied("invalid_key", "Unknown publishable key.", 401)
        if not origin_allowed(merchant, origin):
            raise AccessDenied("origin_not_allowed", "This site may not use this key.", 403)
        return merchant

    async def admit(self, merchant: MerchantConfig, client_ip: str) -> None:
        """Count one chat request; AccessDenied (429) beyond the tenant's per-minute limit."""
        key = keys.rate_limit(merchant.publishable_key, client_ip)
        if not await self._allow(key, merchant.rate_limit_per_minute):
            raise AccessDenied("rate_limited", "Too many messages. Try again in a minute.", 429)

    async def admit_checkout(self, merchant: MerchantConfig, client_ip: str) -> None:
        """Count one checkout handoff; AccessDenied (429) beyond `checkout_per_minute`."""
        key = keys.rate_limit(merchant.publishable_key, client_ip, scope="checkout")
        if not await self._allow(key, self.checkout_per_minute):
            raise AccessDenied("rate_limited", "Too many checkout attempts. Try again soon.", 429)

    async def admit_feedback(self, merchant: MerchantConfig, client_ip: str) -> None:
        """Count one reply rating; AccessDenied (429) beyond `feedback_per_minute`."""
        key = keys.rate_limit(merchant.publishable_key, client_ip, scope="feedback")
        if not await self._allow(key, self.feedback_per_minute):
            raise AccessDenied("rate_limited", "Too many ratings. Try again soon.", 429)

    async def _allow(self, key: str, limit: int) -> bool:
        """The limiter's verdict. When the limiter itself fails, refuse (503): unmetered requests
        would spend the model budget with no bound."""
        try:
            return await self.limiter.allow(key, limit, keys.RATE_LIMIT_WINDOW)
        except Exception as exc:
            log.exception("rate limiter unavailable")
            raise AccessDenied(
                "unavailable", "The assistant is unavailable right now. Try again soon.", 503
            ) from exc
