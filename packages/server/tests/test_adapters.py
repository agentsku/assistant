"""Redis adapters on fakeredis, the HTTP support adapter on a mock transport, tenant files."""

from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fakeredis import FakeAsyncRedis
from redis.exceptions import ConnectionError as RedisConnectionError

from agentsku_assistant.adapters.redis_adapter import RedisCache, RedisRateLimiter, RedisThreadStore
from agentsku_assistant.adapters.support_adapter import HttpSupportAdapter, html_to_text
from agentsku_assistant.adapters.tenants import StaticTenantDirectory
from agentsku_assistant.domain.models import Thread, Turn
from agentsku_assistant.testing import MemoryCache, merchant


@pytest.fixture
async def redis() -> AsyncIterator[FakeAsyncRedis]:
    client = FakeAsyncRedis(decode_responses=True)
    yield client
    await client.aclose()


async def test_cache_round_trips_json_with_ttl(redis: FakeAsyncRedis) -> None:
    cache = RedisCache(redis)
    await cache.set("asku:x", {"a": [1, 2]}, timedelta(seconds=30))
    assert await cache.get("asku:x") == {"a": [1, 2]}
    assert 0 < await redis.pttl("asku:x") <= 30_000
    assert await cache.get("asku:missing") is None
    await redis.set("asku:bad", "{not json")
    assert await cache.get("asku:bad") is None


async def test_threads_round_trip(redis: FakeAsyncRedis) -> None:
    store = RedisThreadStore(redis)
    thread = Thread(id="t1", tenant="pk_test_a", turns=[Turn(role="user", content="hi")])
    await store.save(thread, timedelta(hours=1))
    loaded = await store.load("pk_test_a", "t1")
    assert loaded == thread
    assert await store.load("pk_test_b", "t1") is None
    await redis.set("asku:thread:pk_test_a:bad", "garbage")
    assert await store.load("pk_test_a", "bad") is None


async def test_a_thread_is_held_by_one_turn_at_a_time(redis: FakeAsyncRedis) -> None:
    store = RedisThreadStore(redis)
    hold = timedelta(minutes=2)
    token = await store.claim("pk_test_a", "t1", hold)
    assert token is not None
    assert 0 < await redis.pttl("asku:thread-lock:pk_test_a:t1") <= 120_000
    assert await store.claim("pk_test_a", "t1", hold) is None
    assert await store.claim("pk_test_b", "t1", hold) is not None

    await store.release("pk_test_a", "t1", "not-the-token")
    assert await store.claim("pk_test_a", "t1", hold) is None
    await store.release("pk_test_a", "t1", token)
    assert await store.claim("pk_test_a", "t1", hold) is not None


async def test_rate_limiter_sliding_window(redis: FakeAsyncRedis) -> None:
    limiter = RedisRateLimiter(redis)
    window = timedelta(minutes=1)
    results = [await limiter.allow("asku:ratelimit:k:ip", 3, window) for _ in range(5)]
    assert results == [True, True, True, False, False]
    assert await limiter.allow("asku:ratelimit:k:other", 3, window)


def test_html_to_text_keeps_visible_text() -> None:
    title, text = html_to_text(
        "<html><head><title>Returns  policy</title><style>.x{}</style></head>"
        "<body><nav>Menu</nav><h1>Returns</h1><p>Within <b>14</b> days.</p>"
        "<script>evil()</script></body></html>"
    )
    assert title == "Returns policy"
    assert text == "Returns\nWithin 14 days."


async def test_support_fetches_same_site_pages_and_caches() -> None:
    requested: list[str] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        requested.append(str(request.url))
        if request.url.path == "/llms.txt":
            return httpx2.Response(
                200, text="# Shop\nShipping takes 7 days.", headers={"content-type": "text/plain"}
            )
        if request.url.path == "/policies/returns":
            return httpx2.Response(
                200,
                text="<title>Returns</title><p>14 days.</p>",
                headers={"content-type": "text/html; charset=utf-8"},
            )
        return httpx2.Response(404)

    cache = MemoryCache()
    tenant = merchant(
        policy_urls=(
            "https://shop.example/policies/returns",
            "https://evil.example/steal",
            "http://shop.example/insecure",
        )
    )
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handle)) as http:
        adapter = HttpSupportAdapter(http, cache)
        docs = await adapter.documents(tenant)
        again = await adapter.documents(tenant)
    assert [d.title for d in docs] == ["llms.txt", "Returns"]
    assert docs[1].text == "14 days."
    assert again == docs
    assert requested == ["https://shop.example/llms.txt", "https://shop.example/policies/returns"]


async def test_tenant_directory(tmp_path: Path) -> None:
    (tmp_path / "a.yaml").write_text(
        "publishable_key: pk_live_a\nstore_domain: a.example\n", encoding="utf-8"
    )
    tenants = StaticTenantDirectory.from_directory(tmp_path)
    found = await tenants.get("pk_live_a")
    assert found is not None
    assert found.store_domain == "a.example"
    assert await tenants.get("pk_live_b") is None
    with pytest.raises(ValueError, match="duplicate"):
        StaticTenantDirectory([merchant(), merchant()])


def test_blank_secrets_are_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    from agentsku_assistant.settings import Settings

    monkeypatch.setenv("ASKU_GEMINI_API_KEY", "")
    monkeypatch.setenv("ASKU_UCP_SIGNING_KEY_PEM", "  ")
    monkeypatch.setenv("ASKU_BUYER_COUNTRY", "")
    settings = Settings(_env_file=None)
    assert settings.gemini_api_key is None
    assert settings.ucp_signing_key_pem is None
    assert settings.buyer_country is None


def test_gemini_configured_by_project_or_key(monkeypatch: pytest.MonkeyPatch) -> None:
    from agentsku_assistant.settings import Settings

    for name in ("ASKU_GEMINI_API_KEY", "ASKU_GCP_PROJECT"):
        monkeypatch.delenv(name, raising=False)
    assert not Settings(_env_file=None).gemini_configured
    monkeypatch.setenv("ASKU_GCP_PROJECT", "agentsku-prod")
    assert Settings(_env_file=None).gemini_configured
    monkeypatch.setenv("ASKU_GCP_PROJECT", "")
    monkeypatch.setenv("ASKU_GEMINI_API_KEY", "k")
    assert Settings(_env_file=None).gemini_configured


def gemini_answering(*answers: object) -> Any:
    """A stand-in genai.Client whose generate_content returns `answers` in turn."""
    from types import SimpleNamespace

    replies = iter(answers)

    async def generate_content(**_: object) -> object:
        return next(replies)

    models = SimpleNamespace(generate_content=generate_content)
    return SimpleNamespace(aio=SimpleNamespace(models=models))


async def test_research_failures_are_port_errors() -> None:
    from types import SimpleNamespace

    from agentsku_assistant.adapters.gemini_adapter import GeminiResearchAdapter
    from agentsku_assistant.ports import PortError

    blocked = SimpleNamespace(candidates=[], prompt_feedback=None, text=None)
    client = gemini_answering(blocked, blocked)
    adapter = GeminiResearchAdapter(client=client, model="m", http=httpx2.AsyncClient())
    with pytest.raises(PortError, match="sizing research failed"):
        await adapter.sizing("NB", "530", "")
    with pytest.raises(PortError, match="review research failed"):
        await adapter.reviews("NB", "530", "quality")


async def test_research_results_become_domain_types() -> None:
    from types import SimpleNamespace

    from agentsku_assistant.adapters.gemini_adapter import GeminiResearchAdapter
    from agentsku_assistant.domain.models import SizeAdvice

    web = SimpleNamespace(uri="https://runrepeat.com/nb-530", title="RunRepeat", domain=None)
    segment = SimpleNamespace(text="Runs half a size small.")
    support = SimpleNamespace(segment=segment, grounding_chunk_indices=[0])
    grounding = SimpleNamespace(
        grounding_chunks=[SimpleNamespace(web=web)], grounding_supports=[support]
    )
    grounded = SimpleNamespace(
        candidates=[SimpleNamespace(grounding_metadata=grounding)], text="Runs half a size small."
    )
    extracted = SimpleNamespace(
        candidates=[SimpleNamespace(grounding_metadata=None)],
        text='{"verdict": "runs_small", "magnitude": "half_size"}',
    )
    client = gemini_answering(grounded, extracted)
    adapter = GeminiResearchAdapter(client=client, model="m", http=httpx2.AsyncClient())
    advice = await adapter.sizing("NB", "530", "")
    assert isinstance(advice, SizeAdvice)
    assert (advice.verdict, advice.magnitude) == ("runs_small", "half_size")
    assert [s.url for s in advice.sources] == ["https://runrepeat.com/nb-530"]


class BrokenRedis:
    async def get(self, key: str) -> None:
        raise RedisConnectionError("down")

    async def set(self, key: str, value: str, px: int) -> None:
        raise RedisConnectionError("down")


async def test_cache_outage_is_a_miss() -> None:
    cache = RedisCache(BrokenRedis())  # ty: ignore[invalid-argument-type]
    assert await cache.get("asku:x") is None
    await cache.set("asku:x", {"a": 1}, timedelta(seconds=5))


async def test_failed_discovery_is_skipped_briefly() -> None:
    from ucp.core.errors import UCPError

    from agentsku_assistant.adapters.ucp_adapter import UCPCatalogAdapter
    from agentsku_assistant.ports import PortError

    class DownClient:
        connects = 0

        async def connect(self, store: str) -> None:
            DownClient.connects += 1
            raise UCPError("unreachable")

    cache = MemoryCache()
    adapter = UCPCatalogAdapter(DownClient(), cache)  # ty: ignore[invalid-argument-type]
    for _ in range(3):
        with pytest.raises(PortError):
            await adapter.capabilities("down.example")
    assert DownClient.connects == 1
    assert cache.data["asku:ucp:unreachable:down.example"] is True


def test_telemetry_is_off_unless_configured() -> None:
    from agentsku_assistant.adapters.telemetry import (
        SENTRY_DATA_COLLECTION,
        agent_instrumentation,
        configure_errors,
        configure_tracing,
    )
    from agentsku_assistant.settings import Settings

    off = Settings(_env_file=None)
    assert configure_tracing(off) is None
    assert agent_instrumentation(off) is None
    assert configure_errors(off) is False
    traced = agent_instrumentation(Settings(_env_file=None, tracing=True))
    assert traced is not None
    assert traced.include_content is False
    assert SENTRY_DATA_COLLECTION.get("gen_ai") == {"inputs": False, "outputs": False}
    assert SENTRY_DATA_COLLECTION.get("http_bodies") == []
    assert SENTRY_DATA_COLLECTION.get("stack_frame_variables") is False


def test_the_agent_model_falls_back_in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    from google import genai
    from pydantic_ai.models.fallback import FallbackModel
    from pydantic_ai.models.google import GoogleModel
    from pydantic_ai.providers.google import GoogleProvider

    from agentsku_assistant.container import agent_model
    from agentsku_assistant.settings import Settings

    provider = GoogleProvider(client=genai.Client(api_key="test"))
    single = agent_model(Settings(agent_model="gemini-a"), provider)
    assert isinstance(single, GoogleModel)
    assert single.model_name == "gemini-a"

    monkeypatch.setenv("ASKU_AGENT_FALLBACK_MODELS", "gemini-b, gemini-c")
    settings = Settings(agent_model="gemini-a")
    assert settings.agent_fallback_models == ["gemini-b", "gemini-c"]
    chained = agent_model(settings, provider)
    assert isinstance(chained, FallbackModel)
    assert [m.model_name for m in chained.models] == ["gemini-a", "gemini-b", "gemini-c"]


async def test_feedback_keeps_one_rating_per_reply(redis: FakeAsyncRedis) -> None:
    from datetime import UTC, datetime

    from agentsku_assistant.adapters.redis_adapter import RedisFeedbackStore
    from agentsku_assistant.domain.models import Feedback

    store = RedisFeedbackStore(redis)
    at = datetime(2026, 12, 19, tzinfo=UTC)
    await store.record("pk_a", Feedback(thread_id="t1", turn_id="r1", rating="down", at=at))
    await store.record("pk_a", Feedback(thread_id="t1", turn_id="r1", rating="up", at=at))
    await store.record("pk_a", Feedback(thread_id="t1", turn_id="r2", rating="down", at=at))
    await store.record("pk_b", Feedback(thread_id="t9", turn_id="r9", rating="up", at=at))
    summary = await store.summary("pk_a")
    assert (summary.up, summary.down, len(summary.recent)) == (1, 1, 2)
    assert await redis.pttl("asku:feedback:pk_a") > 0
