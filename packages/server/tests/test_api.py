"""The HTTP adapter: access control, CORS, SSE framing and checkout, with in-memory ports."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack
from datetime import timedelta
from pathlib import Path
from typing import ClassVar

import httpx2
import pytest
from pydantic import SecretStr

from agentsku_assistant.adapters.tenants import StaticTenantDirectory
from agentsku_assistant.api import create_app
from agentsku_assistant.api.sse import with_heartbeat
from agentsku_assistant.checkout import CheckoutService
from agentsku_assistant.container import Container, Probe
from agentsku_assistant.middleware.access import AccessGuard
from agentsku_assistant.orchestrator import ChatService
from agentsku_assistant.ports import CheckoutTarget, PortError
from agentsku_assistant.settings import Settings
from agentsku_assistant.testing import (
    CountingLimiter,
    FakeCatalog,
    MemoryCache,
    MemoryFeedback,
    MemoryThreads,
    ScriptedRuntime,
    merchant,
    product,
)
from agentsku_assistant.tools import Ports, default_registry

ORIGIN = "https://shop.example"
KEY = {"X-AgentSKU-Key": "pk_test_shop"}


class LinkStrategy:
    name = "url_redirect"
    requires: frozenset[str] = frozenset()
    seen: ClassVar[list[CheckoutTarget]] = []
    """Every target any instance was asked for, across the test's app."""

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    async def checkout_url(self, target: CheckoutTarget) -> str:
        LinkStrategy.seen.append(target)
        if self.fail:
            raise PortError("nope", retryable=False)
        return f"https://{target.store}/p/{target.product_id}?variant={target.variant_id}"


class SlowRuntime(ScriptedRuntime):
    async def stream(self, **kwargs):
        await asyncio.sleep(0.05)
        async for delta in super().stream(**kwargs):
            yield delta


def build_container(
    *,
    chat: bool = True,
    rate_limit: int = 30,
    fail_checkout: bool = False,
    checkout_limit: int = 10,
    slow_runtime: bool = False,
    limiter_down: bool = False,
    probes: dict[str, Probe] | None = None,
    admin_token: str | None = None,
    feedback: MemoryFeedback | None = None,
) -> Container:
    catalog = FakeCatalog({"shop.example": [product()]})
    tenants = StaticTenantDirectory(
        [
            merchant(
                rate_limit_per_minute=rate_limit,
                widget={
                    "appearance": {"accent": "#ff5500"},
                    "content": {"greeting": "Hi!", "locales": {"ka": {"greeting": "გამარჯობა!"}}},
                },
            )
        ]
    )
    service = ChatService(
        runtime=(SlowRuntime if slow_runtime else ScriptedRuntime)(
            script=[("search_catalog", {"query": "runner"})]
        ),
        registry=default_registry(),
        ports=Ports(catalog=catalog, cache=MemoryCache()),
        threads=MemoryThreads(),
    )
    return Container(
        settings=Settings(
            trusted_proxy_hops=1,
            sse_heartbeat_seconds=0.01,
            admin_token=SecretStr(admin_token) if admin_token else None,
        ),
        tenants=tenants,
        guard=AccessGuard(
            tenants=tenants,
            limiter=DownLimiter() if limiter_down else CountingLimiter(),
            checkout_per_minute=checkout_limit,
        ),
        chat=service if chat else None,
        checkout=CheckoutService(catalog=catalog, strategies=[LinkStrategy(fail_checkout)]),
        feedback=feedback if feedback is not None else MemoryFeedback(),
        agent_profile={"ucp": {"version": "2026-08-25"}, "keys": []},
        probes=probes if probes is not None else {"redis": up},
    )


class DownLimiter:
    async def allow(self, key: str, limit: int, window: timedelta) -> bool:
        raise ConnectionError("redis down")


async def up() -> bool:
    return True


async def broken() -> bool:
    raise ConnectionError("redis down")


@pytest.fixture
async def client(request: pytest.FixtureRequest) -> AsyncIterator[httpx2.AsyncClient]:
    options = getattr(request, "param", {})

    async def factory(stack: AsyncExitStack) -> Container:
        return build_container(**options)

    app = create_app(factory)
    async with (
        app.router.lifespan_context(app),
        httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app), base_url="https://api.test"
        ) as http,
    ):
        yield http


def parse_sse(body: str) -> list[tuple[str, str]]:
    frames = []
    for block in body.strip().split("\n\n"):
        if block.startswith(":"):
            continue
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        frames.append((lines["event"], lines["data"]))
    return frames


async def test_health_and_agent_profile(client: httpx2.AsyncClient) -> None:
    assert (await client.get("/v1/health")).json() == {"status": "ok"}
    profile = await client.get("/.well-known/ucp")
    assert profile.json()["ucp"]["version"] == "2026-08-25"


async def test_chat_streams_sse(client: httpx2.AsyncClient) -> None:
    response = await client.post(
        "/v1/chat/stream", json={"message": "runners"}, headers=KEY | {"Origin": ORIGIN}
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["access-control-allow-origin"] == ORIGIN
    assert response.headers["x-accel-buffering"] == "no"
    events = [name for name, _ in parse_sse(response.text)]
    assert events == ["status", "product_cards", "text_delta", "text_delta", "done"]
    assert '"threadId"' in parse_sse(response.text)[-1][1]


@pytest.mark.parametrize(
    ("headers", "status", "code"),
    [
        ({"Origin": ORIGIN}, 401, "invalid_key"),
        ({"Origin": ORIGIN, "X-AgentSKU-Key": "pk_test_unknown"}, 401, "invalid_key"),
        ({"Origin": ORIGIN, "X-AgentSKU-Key": "sk_live_secret"}, 401, "invalid_key"),
        ({"Origin": "https://evil.example"} | KEY, 403, "origin_not_allowed"),
        (KEY, 403, "origin_not_allowed"),
    ],
)
async def test_chat_rejects_bad_keys_and_origins(
    client: httpx2.AsyncClient, headers: dict[str, str], status: int, code: str
) -> None:
    response = await client.post("/v1/chat/stream", json={"message": "x"}, headers=headers)
    assert response.status_code == status
    assert response.json()["code"] == code
    assert "access-control-allow-origin" not in response.headers


@pytest.mark.parametrize("client", [{"rate_limit": 2}], indirect=True)
async def test_chat_rate_limit(client: httpx2.AsyncClient) -> None:
    headers = KEY | {"Origin": ORIGIN, "X-Forwarded-For": "203.0.113.9"}
    codes = [
        (await client.post("/v1/chat/stream", json={"message": "x"}, headers=headers)).status_code
        for _ in range(3)
    ]
    assert codes == [200, 200, 429]


@pytest.mark.parametrize("client", [{"chat": False}], indirect=True)
async def test_chat_unconfigured_is_503(client: httpx2.AsyncClient) -> None:
    response = await client.post(
        "/v1/chat/stream", json={"message": "x"}, headers=KEY | {"Origin": ORIGIN}
    )
    assert response.status_code == 503


async def test_chat_validates_body(client: httpx2.AsyncClient) -> None:
    headers = KEY | {"Origin": ORIGIN}
    assert (
        await client.post("/v1/chat/stream", json={"message": ""}, headers=headers)
    ).status_code == 422
    bad_thread = {"message": "x", "threadId": "../../etc"}
    assert (
        await client.post("/v1/chat/stream", json=bad_thread, headers=headers)
    ).status_code == 422


async def test_preflight(client: httpx2.AsyncClient) -> None:
    response = await client.options("/v1/chat/stream", headers={"Origin": ORIGIN})
    assert response.status_code == 204
    assert response.headers["access-control-allow-origin"] == ORIGIN
    assert "X-AgentSKU-Key" in response.headers["access-control-allow-headers"]


async def test_public_config(client: httpx2.AsyncClient) -> None:
    response = await client.get(
        "/v1/config", params={"key": "pk_test_shop"}, headers={"Origin": ORIGIN}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["store"] == "shop.example"
    assert body["appearance"] == {
        "mode": "dark",
        "accent": "#ff5500",
        "position": "bottom-right",
        "offsetBottom": 20,
        "mobileMode": "sheet",
    }
    assert body["branding"]["showPoweredBy"] is True
    assert body["content"] == {
        "greeting": "Hi!",
        "starterPrompts": [],
        "locales": {"ka": {"greeting": "გამარჯობა!", "starterPrompts": []}},
    }
    assert body["support"]["url"] == "https://t.me/shop_support"


async def test_checkout_handoff(client: httpx2.AsyncClient) -> None:
    body = {"storeDomain": "shop.example", "productId": "p1", "variantId": "p1-43"}
    response = await client.post("/v1/checkout", json=body, headers=KEY | {"Origin": ORIGIN})
    assert response.status_code == 200
    assert response.json() == {
        "url": "https://shop.example/p/p1?variant=p1-43",
        "strategy": "url_redirect",
    }

    LinkStrategy.seen.clear()
    response = await client.post(
        "/v1/checkout", json=body | {"threadId": "thread-0001"}, headers=KEY | {"Origin": ORIGIN}
    )
    assert response.status_code == 200
    assert (LinkStrategy.seen[-1].tenant, LinkStrategy.seen[-1].thread_id) == (
        KEY["X-AgentSKU-Key"],
        "thread-0001",
    )
    response = await client.post(
        "/v1/checkout", json=body | {"threadId": "../x"}, headers=KEY | {"Origin": ORIGIN}
    )
    assert response.status_code == 422

    foreign = body | {"storeDomain": "evil.example"}
    response = await client.post("/v1/checkout", json=foreign, headers=KEY | {"Origin": ORIGIN})
    assert response.status_code == 400


@pytest.mark.parametrize("client", [{"fail_checkout": True}], indirect=True)
async def test_checkout_failure(client: httpx2.AsyncClient) -> None:
    body = {"storeDomain": "shop.example", "productId": "p1", "variantId": "p1-43"}
    response = await client.post("/v1/checkout", json=body, headers=KEY | {"Origin": ORIGIN})
    assert response.status_code == 422


@pytest.mark.parametrize("client", [{"checkout_limit": 2}], indirect=True)
async def test_checkout_rate_limit(client: httpx2.AsyncClient) -> None:
    body = {"storeDomain": "shop.example", "productId": "p1", "variantId": "p1-43"}
    headers = KEY | {"Origin": ORIGIN, "X-Forwarded-For": "198.51.100.7"}
    codes = [
        (await client.post("/v1/checkout", json=body, headers=headers)).status_code
        for _ in range(3)
    ]
    assert codes == [200, 200, 429]
    other_ip = headers | {"X-Forwarded-For": "198.51.100.8"}
    assert (await client.post("/v1/checkout", json=body, headers=other_ip)).status_code == 200


async def test_heartbeat_fills_idle_gaps_and_closes_the_source() -> None:
    closed: list[bool] = []

    async def slow() -> AsyncIterator[str]:
        try:
            yield "a"
            await asyncio.sleep(0.05)
            yield "b"
        finally:
            closed.append(True)

    out = [item async for item in with_heartbeat(slow(), 0.01)]
    assert out[0] == "a"
    assert out[-1] == "b"
    assert None in out
    assert closed == [True]


async def test_heartbeat_consumer_stopping_early_closes_a_running_source() -> None:
    closed: list[bool] = []

    async def never() -> AsyncIterator[str]:
        try:
            await asyncio.sleep(10)
            yield "never"
        finally:
            closed.append(True)

    stream = with_heartbeat(never(), 0.01)
    assert await anext(stream) is None
    await stream.aclose()
    assert closed == [True]


@pytest.mark.parametrize("client", [{"slow_runtime": True}], indirect=True)
async def test_chat_stream_sends_keepalive_comments(client: httpx2.AsyncClient) -> None:
    response = await client.post(
        "/v1/chat/stream", json={"message": "x"}, headers=KEY | {"Origin": ORIGIN}
    )
    assert response.status_code == 200
    assert ": ping\n\n" in response.text
    assert [name for name, _ in parse_sse(response.text)][-1] == "done"


def test_widget_files_are_served_with_their_cache_policy(tmp_path: Path) -> None:
    import gzip

    from agentsku_assistant.api.widget import widget_response

    (tmp_path / "loader.js").write_text("loader()")
    (tmp_path / "widget.AbC123.js").write_text("widget()")
    (tmp_path / "widget.AbC123.js.gz").write_bytes(gzip.compress(b"widget()"))
    (tmp_path / "secret.txt").write_text("nope")

    loader = widget_response(tmp_path, "loader.js", "")
    assert loader.status_code == 200
    assert loader.headers["cache-control"].startswith("public, max-age=300")
    assert loader.headers["access-control-allow-origin"] == "*"
    assert loader.media_type == "text/javascript"

    bundle = widget_response(tmp_path, "widget.AbC123.js", "gzip, br")
    assert bundle.headers["content-encoding"] == "gzip"
    assert "immutable" in bundle.headers["cache-control"]
    plain = widget_response(tmp_path, "widget.AbC123.js", "")
    assert "content-encoding" not in plain.headers

    (tmp_path / "assistant-mark.svg").write_text("<svg/>")
    mark = widget_response(tmp_path, "assistant-mark.svg", "")
    assert mark.media_type == "image/svg+xml"
    assert mark.headers["content-security-policy"].startswith("default-src 'none'")
    assert mark.headers["access-control-allow-origin"] == "*"

    for name in ("secret.txt", "../secret.txt", "widget.missing.js", "loader.js.gz", "x.svg"):
        assert widget_response(tmp_path, name, "").status_code == 404


async def test_widget_route_is_off_without_a_widget_dir(client: httpx2.AsyncClient) -> None:
    assert (await client.get("/widget/loader.js")).status_code == 404


async def test_same_origin_config_uses_the_referer(client: httpx2.AsyncClient) -> None:
    ok = await client.get(
        "/v1/config", params={"key": "pk_test_shop"}, headers={"Referer": "https://shop.example/"}
    )
    assert ok.status_code == 200
    wrong = await client.get(
        "/v1/config", params={"key": "pk_test_shop"}, headers={"Referer": "https://evil.example/x"}
    )
    assert wrong.status_code == 403
    none = await client.get("/v1/config", params={"key": "pk_test_shop"})
    assert none.status_code == 403


@pytest.mark.parametrize(
    "client", [{"probes": {"redis": up, "agents": up}}], indirect=True, ids=["ready"]
)
async def test_ready_when_every_probe_passes(client: httpx2.AsyncClient) -> None:
    response = await client.get("/v1/ready")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "checks": {"redis": True, "agents": True},
        "chat": True,
    }


@pytest.mark.parametrize(
    "client",
    [{"probes": {"redis": broken, "agents": up}, "chat": False}],
    indirect=True,
    ids=["redis-down"],
)
async def test_not_ready_when_a_probe_fails(client: httpx2.AsyncClient) -> None:
    response = await client.get("/v1/ready")
    assert response.status_code == 503
    assert response.json()["checks"] == {"redis": False, "agents": True}
    assert response.json()["chat"] is False
    assert (await client.get("/v1/health")).status_code == 200


async def test_every_response_carries_a_request_id(client: httpx2.AsyncClient) -> None:
    generated = (await client.get("/v1/health")).headers["x-request-id"]
    assert len(generated) == 16
    echoed = await client.get("/v1/health", headers={"X-Request-ID": "edge-1234abcd"})
    assert echoed.headers["x-request-id"] == "edge-1234abcd"
    unsafe = await client.get("/v1/health", headers={"X-Request-ID": "bad id\\n"})
    assert unsafe.headers["x-request-id"] != "bad id\\n"


@pytest.mark.parametrize("client", [{"limiter_down": True}], indirect=True, ids=["limiter-down"])
async def test_chat_fails_closed_when_the_rate_limiter_is_down(client: httpx2.AsyncClient) -> None:
    response = await client.post(
        "/v1/chat/stream", json={"message": "runners"}, headers=KEY | {"Origin": ORIGIN}
    )
    assert response.status_code == 503
    assert response.json()["code"] == "unavailable"


SHARED_FEEDBACK = MemoryFeedback()


@pytest.mark.parametrize(
    "client", [{"admin_token": "admin-secret", "feedback": SHARED_FEEDBACK}], indirect=True
)
async def test_reply_feedback_is_kept_and_readable_with_the_admin_token(
    client: httpx2.AsyncClient,
) -> None:
    body = {"threadId": "thread-0001", "turnId": "turn-00001", "rating": "down"}
    headers = KEY | {"Origin": ORIGIN}
    assert (await client.post("/v1/feedback", json=body, headers=headers)).status_code == 204
    changed = body | {"rating": "up"}
    assert (await client.post("/v1/feedback", json=changed, headers=headers)).status_code == 204
    bad = body | {"rating": "meh"}
    assert (await client.post("/v1/feedback", json=bad, headers=headers)).status_code == 422
    foreign = await client.post(
        "/v1/feedback", json=body, headers=KEY | {"Origin": "https://evil.example"}
    )
    assert foreign.status_code == 403

    summary = await client.get("/internal/v1/feedback", params={"key": "pk_test_shop"})
    assert summary.status_code == 401
    summary = await client.get(
        "/internal/v1/feedback",
        params={"key": "pk_test_shop"},
        headers={"Authorization": "Bearer admin-secret"},
    )
    assert summary.status_code == 200
    data = summary.json()
    assert (data["up"], data["down"]) == (1, 0)
    assert data["recent"][0]["turn_id"] == "turn-00001"


async def test_the_feedback_summary_is_off_without_an_admin_token(
    client: httpx2.AsyncClient,
) -> None:
    response = await client.get(
        "/internal/v1/feedback",
        params={"key": "pk_test_shop"},
        headers={"Authorization": "Bearer anything"},
    )
    assert response.status_code == 404
