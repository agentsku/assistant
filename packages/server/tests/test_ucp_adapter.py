"""The UCP adapter against a real agentsku-ucp MerchantApp served in-process over ASGI."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import httpx2
import pytest
from ucp import LocalSigner, MerchantApp
from ucp.client import UCPClient
from ucp.testing import (
    FakeAgentIdentity,
    FakeCatalogPort,
    FakeCheckoutPort,
    FakeIdempotencyStore,
    FakeOrderPort,
    FakePaymentPort,
    StaticProfileFetcher,
)

from agentsku_assistant.adapters.checkout_strategies import UCPCheckoutStrategy
from agentsku_assistant.adapters.ucp_adapter import UCPCatalogAdapter
from agentsku_assistant.container import agent_profile, agent_profile_document
from agentsku_assistant.domain.models import Capability, CatalogQuery
from agentsku_assistant.ports import CheckoutTarget, PortError
from agentsku_assistant.settings import Settings
from agentsku_assistant.testing import MemoryCache

HOST = "shop.example"


@asynccontextmanager
async def shop() -> AsyncGenerator[tuple[UCPCatalogAdapter, UCPClient, MemoryCache]]:
    agent = FakeAgentIdentity.create()
    catalog = FakeCatalogPort()
    app = MerchantApp(
        base_url=f"https://{HOST}",
        signer=LocalSigner.generate(kid="shop-key-1"),
        profile_fetcher=StaticProfileFetcher({agent.profile_url: agent.profile_document()}),
        idempotency=FakeIdempotencyStore(),
        catalog=catalog,
        checkout=FakeCheckoutPort(catalog),
        order=FakeOrderPort(),
        payment=FakePaymentPort(),
    )
    cache = MemoryCache()
    async with (
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app)) as http,
        UCPClient(
            agent_profile_url=agent.profile_url,
            signer=agent.key,
            allowed_hosts=[HOST],
            http=http,
        ) as client,
    ):
        yield UCPCatalogAdapter(client, cache), client, cache


async def test_capabilities_are_discovered_and_cached() -> None:
    async with shop() as (adapter, _, cache):
        caps = await adapter.capabilities(HOST)
        assert caps.supports(Capability.CATALOG, Capability.CHECKOUT)
        assert not caps.supports(Capability.AP2_MANDATE)
        assert caps.version(Capability.CATALOG)
        cached = cache.data["asku:ucp:profile:shop.example"]["versions"]
        assert Capability.CATALOG in cached


async def test_search_maps_ucp_items_to_products() -> None:
    async with shop() as (adapter, _, _):
        products = await adapter.search(HOST, CatalogQuery(query="sneakers"))
        assert [p.title for p in products] == ["White Sneakers"]
        sneaker = products[0]
        assert sneaker.id == "prod-sneakers"
        assert sneaker.store_domain == HOST
        assert sneaker.variants[0].id == "sku-sneakers-42"
        assert sneaker.variants[0].price_minor == 8900
        assert sneaker.variants[0].currency == "USD"


async def test_max_price_filters_results() -> None:
    async with shop() as (adapter, _, _):
        query = CatalogQuery(query="sneakers", max_price_minor=5000, currency="USD")
        assert await adapter.search(HOST, query) == []


async def test_lookup_returns_one_product_or_none() -> None:
    async with shop() as (adapter, _, _):
        product = await adapter.lookup(HOST, "prod-jacket")
        assert product is not None
        assert product.title == "Rain Jacket"
        assert await adapter.lookup(HOST, "nope") is None


async def test_unknown_host_is_refused_as_port_error() -> None:
    async with shop() as (adapter, _, _):
        with pytest.raises(PortError):
            await adapter.search("other.example", CatalogQuery(query="x"))


async def test_ucp_checkout_without_continue_url_falls_back() -> None:
    async with shop() as (_, client, _):
        strategy = UCPCheckoutStrategy(client)
        target = CheckoutTarget(
            store=HOST, product_id="prod-sneakers", variant_id="sku-sneakers-42"
        )
        with pytest.raises(PortError, match="continue_url") as info:
            await strategy.checkout_url(target)
        assert info.value.retryable is False


async def test_signed_agent_profile_publishes_public_key() -> None:
    signer = LocalSigner.generate(kid="asku-test")
    document = agent_profile_document(agent_profile(Settings()), signer)
    assert document["keys"] == [signer.public_jwk()]
    ucp = document["ucp"]
    assert isinstance(ucp, dict)
    assert "dev.ucp.shopping.catalog" in ucp["capabilities"]


async def test_unreadable_cached_capabilities_are_rediscovered() -> None:
    async with shop() as (adapter, _, cache):
        cache.data["asku:ucp:profile:shop.example"] = {"catalog": True, "checkout": True}
        caps = await adapter.capabilities(HOST)
        assert caps.supports(Capability.CATALOG)
        assert "versions" in cache.data["asku:ucp:profile:shop.example"]


def test_item_metadata_and_brand_reach_the_product() -> None:
    from ucp.protocol.models import CatalogItem

    from agentsku_assistant.adapters.ucp_adapter import to_product

    item = CatalogItem.model_validate(
        {
            "merchant_host": HOST,
            "item_id": "p1",
            "title": "Air Max 90",
            "brand": "Nike",
            "url": f"https://{HOST}/product/p1",
            "variants": [{"sku_id": "s1", "price": {"amount_minor": 8000, "currency": "USD"}}],
            "metadata": {"com.example.deal": {"customs_risk": "safe"}, "secret": 1},
        }
    )
    product = to_product(item, HOST)
    assert product is not None
    assert product.brand == "Nike"
    assert product.extensions == {"com.example.deal": {"customs_risk": "safe"}}


def test_store_fit_data_survives_the_metadata_policy() -> None:
    from ucp.protocol.models import CatalogItem

    from agentsku_assistant.adapters.ucp_adapter import to_product
    from agentsku_assistant.domain.models import FIT_METADATA_KEY

    fit = {"verdict": "runs_small", "magnitude": "half_size"}
    item = CatalogItem.model_validate(
        {
            "merchant_host": HOST,
            "item_id": "p1",
            "title": "Air Max 90",
            "variants": [{"sku_id": "s1", "price": {"amount_minor": 8000, "currency": "USD"}}],
            "metadata": {FIT_METADATA_KEY: fit, "fit": fit},
        }
    )
    product = to_product(item, HOST)
    assert product is not None
    assert product.extensions == {FIT_METADATA_KEY: fit}
