"""Redis key layout and TTLs. Every key lives under the `asku:` prefix so the assistant can share
a Redis instance with other services without collisions.
"""

from datetime import timedelta

PREFIX = "asku"

UCP_PROFILE_TTL = timedelta(hours=1)
UCP_UNREACHABLE_TTL = timedelta(seconds=60)
RESEARCH_TTL = timedelta(days=30)
THREAD_TTL = timedelta(hours=24)
RATE_LIMIT_WINDOW = timedelta(minutes=1)
POLICY_DOCS_TTL = timedelta(hours=1)


def _part(value: str) -> str:
    """`value` normalized for a key segment: lowercased, colons and spaces replaced."""
    return "-".join(value.strip().lower().replace(":", " ").split())


def ucp_profile(domain: str) -> str:
    """Discovered store capabilities."""
    return f"{PREFIX}:ucp:profile:{_part(domain)}"


def ucp_unreachable(domain: str) -> str:
    """A store whose discovery just failed, skipped until the key expires."""
    return f"{PREFIX}:ucp:unreachable:{_part(domain)}"


def research(kind: str, brand: str, model: str) -> str:
    """Grounded review or sizing research for one model."""
    return f"{PREFIX}:research:{_part(kind)}:{_part(brand)}:{_part(model)}"


def thread(tenant: str, thread_id: str) -> str:
    """A shopper's conversation."""
    return f"{PREFIX}:thread:{tenant}:{thread_id}"


def rate_limit(publishable_key: str, client: str, scope: str = "chat") -> str:
    """The sliding window for one publishable key, client IP and endpoint scope."""
    return f"{PREFIX}:ratelimit:{scope}:{publishable_key}:{client}"


def policy_docs(domain: str) -> str:
    """A store's fetched llms.txt and policy pages."""
    return f"{PREFIX}:policy:{_part(domain)}"
