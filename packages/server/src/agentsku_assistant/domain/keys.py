"""Redis key layout and TTLs. Every key lives under the `asku:` prefix so the assistant can share
a Redis instance with other services without collisions.
"""

import hashlib
from collections.abc import Iterable
from datetime import timedelta

PREFIX = "asku"

UCP_PROFILE_TTL = timedelta(hours=1)
UCP_UNREACHABLE_TTL = timedelta(seconds=60)
RESEARCH_TTL = timedelta(days=30)
THREAD_TTL = timedelta(hours=24)
THREAD_LOCK_TTL = timedelta(minutes=2)
"""How long a turn holds its thread at most, should it never release it (a crashed replica)."""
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


def thread_lock(tenant: str, thread_id: str) -> str:
    """Held while a turn runs on a thread, so two turns never interleave on one history."""
    return f"{PREFIX}:thread-lock:{tenant}:{thread_id}"


def basket(kind: str, tenant: str, thread_id: str, store: str) -> str:
    """The id of a shopper's open UCP cart or checkout (`kind`) at `store`."""
    return f"{PREFIX}:basket:{kind}:{tenant}:{thread_id}:{_part(store)}"


FEEDBACK_TTL = timedelta(days=90)
"""How long ratings of replies are kept."""


def feedback(tenant: str) -> str:
    """A tenant's reply ratings: a hash from "thread:turn" to the rating as JSON."""
    return f"{PREFIX}:feedback:{tenant}"


def rate_limit(publishable_key: str, client: str, scope: str = "chat") -> str:
    """The sliding window for one publishable key, client IP and endpoint scope."""
    return f"{PREFIX}:ratelimit:{scope}:{publishable_key}:{client}"


def policy_docs(domain: str, urls: Iterable[str] = ()) -> str:
    """A store's fetched llms.txt and the policy pages `urls`. The pages are part of the key, so
    tenants of one store that configure different pages don't read each other's."""
    pages = hashlib.sha256("\n".join(sorted(set(urls))).encode()).hexdigest()[:16]
    return f"{PREFIX}:policy:{_part(domain)}:{pages}"
