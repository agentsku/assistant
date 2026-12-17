"""The HTTP adapter: access control, CORS, SSE framing and checkout, with in-memory ports."""

from collections.abc import AsyncIterator
from contextlib import AsyncExitStack

import httpx2
import pytest

from agentsku_assistant.adapters.tenants import StaticTenantDirectory
from agentsku_assistant.api import create_app
from agentsku_assistant.checkout import CheckoutService
from agentsku_assistant.container import Container
from agentsku_assistant.domain.models import StoreCapabilities
from agentsku_assistant.middleware.access import AccessGuard
from agentsku_assistant.orchestrator import ChatService
from agentsku_assistant.ports import CheckoutTarget, PortError
from agentsku_assistant.settings import Settings
from agentsku_assistant.tools import Ports, default_registry

from .fakes import (
    CountingLimiter,
    FakeCatalog,
    MemoryCache,
    MemoryThreads,
    ScriptedRuntime,
    merchant,
    product,
)

ORIGIN = "https://shop.example"
KEY = {"X-AgentSKU-Key": "pk_test_shop"}


class LinkStrategy:
    name = "url_redirect"

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    def applies(self, capabilities: StoreCapabilities) -> bool:
        return True

    async def checkout_url(self, target: CheckoutTarget) -> str:
        if self.fail:
            raise PortError("nope", retryable=False)
        return f"https://{target.store}/p/{target.product_id}?variant={target.variant_id}"


def build_container(
    *, chat: bool = True, rate_limit: int = 30, fail_checkout: bool = False
) -> Container:
    catalog = FakeCatalog({"shop.example": [product()]})
    tenants = StaticTenantDirectory(
        [
            merchant(
                rate_limit_per_minute=rate_limit,
                widget={"appearance": {"accent": "#ff5500"}, "content": {"greeting": "Hi!"}},
            )
        ]
    )
    service = ChatService(
        runtime=ScriptedRuntime(script=[("search_catalog", {"query": "runner"})]),
        registry=default_registry(),
        ports=Ports(catalog=catalog, cache=MemoryCache()),
        threads=MemoryThreads(),
    )
    return Container(
        settings=Settings(trusted_proxy_hops=1),
        tenants=tenants,
        guard=AccessGuard(tenants=tenants, limiter=CountingLimiter()),
        chat=service if chat else None,
        checkout=CheckoutService(catalog=catalog, strategies=[LinkStrategy(fail_checkout)]),
        agent_profile={"ucp": {"version": "2026-08-25"}, "keys": []},
    )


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
    assert body["content"] == {"greeting": "Hi!", "starterPrompts": []}
    assert body["support"]["url"] == "https://t.me/shop_support"


async def test_checkout_handoff(client: httpx2.AsyncClient) -> None:
    body = {"storeDomain": "shop.example", "productId": "p1", "variantId": "p1-43"}
    response = await client.post("/v1/checkout", json=body, headers=KEY | {"Origin": ORIGIN})
    assert response.status_code == 200
    assert response.json() == {
        "url": "https://shop.example/p/p1?variant=p1-43",
        "strategy": "url_redirect",
    }

    foreign = body | {"storeDomain": "evil.example"}
    response = await client.post("/v1/checkout", json=foreign, headers=KEY | {"Origin": ORIGIN})
    assert response.status_code == 400


@pytest.mark.parametrize("client", [{"fail_checkout": True}], indirect=True)
async def test_checkout_failure(client: httpx2.AsyncClient) -> None:
    body = {"storeDomain": "shop.example", "productId": "p1", "variantId": "p1-43"}
    response = await client.post("/v1/checkout", json=body, headers=KEY | {"Origin": ORIGIN})
    assert response.status_code == 422
