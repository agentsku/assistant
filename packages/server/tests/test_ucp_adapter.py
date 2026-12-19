"""The UCP adapter against a real agentsku-ucp MerchantApp served in-process over ASGI."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

import httpx2
import pytest
from ucp import LocalSigner, MerchantApp
from ucp.client import UCPClient
from ucp.core import RequestContext
from ucp.testing import (
    FakeAgentIdentity,
    FakeCartPort,
    FakeCatalogPort,
    FakeCheckoutPort,
    FakeIdempotencyStore,
    FakeOrderPort,
    FakePaymentPort,
    StaticProfileFetcher,
)

from agentsku_assistant.adapters.checkout_strategies import UCPCartStrategy, UCPCheckoutStrategy
from agentsku_assistant.adapters.ucp_adapter import UCPCatalogAdapter
from agentsku_assistant.container import agent_profile, agent_profile_document
from agentsku_assistant.domain.models import Capability, CatalogQuery
from agentsku_assistant.ports import CheckoutTarget, PortError
from agentsku_assistant.settings import Settings
from agentsku_assistant.testing import MemoryCache

HOST = "shop.example"


class LinkedCarts(FakeCartPort):
    """Carts that, like a real store's, link to the store's cart page."""

    async def create(self, data: dict[str, Any], ctx: RequestContext) -> dict[str, Any]:
        cart = await super().create(data, ctx)
        return cart | {"continue_url": f"https://{HOST}/cart/{cart['id']}"}

    async def get(self, cart_id: str, ctx: RequestContext) -> dict[str, Any]:
        cart = await super().get(cart_id, ctx)
        return cart | {"continue_url": f"https://{HOST}/cart/{cart_id}"}

    async def update(
        self, cart_id: str, data: dict[str, Any], ctx: RequestContext
    ) -> dict[str, Any]:
        cart = await super().update(cart_id, data, ctx)
        return cart | {"continue_url": f"https://{HOST}/cart/{cart_id}"}


@asynccontextmanager
async def shop(
    *,
    carts: bool = False,
    handoff: bool = False,
    catalog: FakeCatalogPort | None = None,
    ask: Any = None,
) -> AsyncGenerator[tuple[UCPCatalogAdapter, UCPClient, MemoryCache]]:
    """A UCP store in process; `carts` serves the cart capability, `handoff` hands checkouts off
    to the store's own page (a continue_url) instead of taking payment."""
    agent = FakeAgentIdentity.create()
    profile = agent_profile(Settings(ucp_agent_profile_url=agent.profile_url))
    catalog = catalog or FakeCatalogPort()
    app = MerchantApp(
        base_url=f"https://{HOST}",
        signer=LocalSigner.generate(kid="shop-key-1"),
        profile_fetcher=StaticProfileFetcher(
            {agent.profile_url: agent_profile_document(profile, agent.key)}
        ),
        idempotency=FakeIdempotencyStore(),
        catalog=catalog,
        cart=LinkedCarts(catalog) if carts else None,
        checkout=FakeCheckoutPort(catalog),
        order=FakeOrderPort(),
        payment=None if handoff else FakePaymentPort(),
        handoff_base_url=f"https://{HOST}/checkout" if handoff else None,
        ask=ask,
    )
    cache = MemoryCache()
    async with (
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app)) as http,
        UCPClient(
            agent_profile_url=agent.profile_url,
            agent=profile,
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
        assert not caps.supports("dev.ucp.common.payment.example")
        assert caps.version(Capability.CATALOG)
        cached = cache.data["asku:ucp:profile:shop.example"]["versions"]
        assert Capability.CATALOG in cached


async def test_search_maps_ucp_items_to_products() -> None:
    async with shop() as (adapter, _, _):
        products = (await adapter.search(HOST, CatalogQuery(query="sneakers"))).products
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
        assert (await adapter.search(HOST, query)).products == []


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
        strategy = UCPCheckoutStrategy(client, MemoryCache())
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


async def test_buyer_context_overrides_the_deployment_default() -> None:
    from agentsku_assistant.domain.models import BuyerContext

    async with shop() as (_, client, cache):
        adapter = UCPCatalogAdapter(client, cache, context={"address_country": "US"})
        assert adapter._buyer_context(None) == {"address_country": "US"}
        assert adapter._buyer_context(BuyerContext(language="ka", country="GE"), "USD") == {
            "address_country": "GE",
            "language": "ka",
            "currency": "USD",
        }
        assert adapter._buyer_context(BuyerContext(language="en")) == {
            "address_country": "US",
            "language": "en",
        }
        assert UCPCatalogAdapter(client, cache)._buyer_context(BuyerContext()) is None
        assert (
            await adapter.search(HOST, CatalogQuery(query="sneakers"), BuyerContext(language="ka"))
        ).products


def target(variant: str, thread: str | None = "thread-0001") -> CheckoutTarget:
    """Buying one of `variant` in a shopper's thread."""
    product = variant.rsplit("-", 1)[0].replace("sku-", "prod-")
    return CheckoutTarget(
        store=HOST, product_id=product, variant_id=variant, tenant="pk_test_shop", thread_id=thread
    )


async def test_products_land_in_one_cart_per_shopper_and_store() -> None:
    async with shop(carts=True) as (_, client, cache):
        strategy = UCPCartStrategy(client, cache)
        first = await strategy.checkout_url(target("sku-sneakers-42"))
        second = await strategy.checkout_url(target("sku-jacket-m"))
        again = await strategy.checkout_url(target("sku-sneakers-42"))
        assert first == second == again
        assert first.startswith(f"https://{HOST}/cart/")
        session = await client.connect(HOST)
        cart = (await session.carts.get(first.rsplit("/", 1)[-1])).data
        assert [(line.sku_id, line.quantity) for line in cart.line_items] == [
            ("sku-sneakers-42", 1),
            ("sku-jacket-m", 1),
        ]

        other_shopper = await strategy.checkout_url(target("sku-sneakers-42", "thread-0002"))
        no_thread = await strategy.checkout_url(target("sku-sneakers-42", None))
        assert len({first, other_shopper, no_thread}) == 3


async def test_a_closed_cart_is_replaced() -> None:
    async with shop(carts=True) as (_, client, cache):
        strategy = UCPCartStrategy(client, cache)
        first = await strategy.checkout_url(target("sku-sneakers-42"))
        session = await client.connect(HOST)
        await session.carts.cancel(first.rsplit("/", 1)[-1])
        second = await strategy.checkout_url(target("sku-jacket-m"))
        assert second != first
        cart = (await session.carts.get(second.rsplit("/", 1)[-1])).data
        assert [line.sku_id for line in cart.line_items] == ["sku-jacket-m"]


async def test_products_land_in_one_open_checkout_per_shopper_and_store() -> None:
    async with shop(handoff=True) as (_, client, cache):
        strategy = UCPCheckoutStrategy(client, cache)
        first = await strategy.checkout_url(target("sku-sneakers-42"))
        second = await strategy.checkout_url(target("sku-jacket-m"))
        assert first == second
        session = await client.connect(HOST)
        checkout_id = first.rsplit("/", 1)[-1]
        checkout = (await session.checkouts.get(checkout_id)).data
        assert [line.sku_id for line in checkout.line_items] == [
            "sku-sneakers-42",
            "sku-jacket-m",
        ]

        await session.checkouts.cancel(checkout_id)
        third = await strategy.checkout_url(target("sku-sneakers-42"))
        assert third != first


def test_only_whole_response_policies_reach_products() -> None:
    from ucp.core import UCPPolicy, UCPResponse

    from agentsku_assistant.adapters.ucp_adapter import response_policies
    from agentsku_assistant.domain.models import StorePolicy

    response = UCPResponse(
        data=(),
        version="2026-08-25",
        policies=(
            UCPPolicy(
                type="dev.ucp.shopping.policy.return",
                description="No returns. See https://shop.example/faq",
            ),
            UCPPolicy(
                type="dev.ucp.shopping.policy.warranty",
                description="2 years",
                applies_to=("$.products[1]",),
            ),
            UCPPolicy(type="com.example.policy.blank", description="   "),
        ),
    )
    assert response_policies(response) == (
        StorePolicy(type="dev.ucp.shopping.policy.return", terms="No returns. See (link)"),
    )
    assert response_policies(UCPResponse(data=(), version="2026-08-25")) == ()
    assert StorePolicy(type="com.example.policy.customs", terms="x").kind == (
        "com.example.policy.customs"
    )


async def test_store_policies_reach_products_through_ucp() -> None:
    from agentsku_assistant.domain.models import StorePolicy

    returns = {
        "type": "dev.ucp.shopping.policy.return",
        "description": {"plain": "Final sale."},
    }

    class TermsCatalog(FakeCatalogPort):
        async def search(self, query: dict[str, Any], ctx: RequestContext) -> dict[str, Any]:
            return await super().search(query, ctx) | {"policies": [returns]}

    async with shop(catalog=TermsCatalog()) as (adapter, _, _):
        products = (await adapter.search(HOST, CatalogQuery(query="sneakers"))).products
        assert products
        assert products[0].policies == (
            StorePolicy(type="dev.ucp.shopping.policy.return", terms="Final sale."),
        )


async def test_the_chat_cart_and_the_add_to_cart_button_share_one_cart() -> None:
    from agentsku_assistant.adapters.cart_adapter import UCPCartAdapter

    async with shop(carts=True) as (_, client, cache):
        carts = UCPCartAdapter(client, cache)
        tenant, thread = "pk_test_shop", "thread-0001"
        assert await carts.view(HOST, tenant, thread) is None

        cart = await carts.set_quantity(HOST, tenant, thread, "sku-sneakers-42", 2)
        assert cart is not None
        assert [(line.variant_id, line.quantity) for line in cart.lines] == [("sku-sneakers-42", 2)]
        assert cart.continue_url == f"https://{HOST}/cart/{cart.id}"

        button = await UCPCartStrategy(client, cache).checkout_url(target("sku-jacket-m"))
        assert button == cart.continue_url
        viewed = await carts.view(HOST, tenant, thread)
        assert viewed is not None
        assert [line.variant_id for line in viewed.lines] == ["sku-sneakers-42", "sku-jacket-m"]

        await carts.set_quantity(HOST, tenant, thread, "sku-sneakers-42", 0)
        assert await carts.set_quantity(HOST, tenant, thread, "sku-jacket-m", 0) is None
        assert await carts.view(HOST, tenant, thread) is None


class StoreDesk:
    """An Ask port that answers from a fixed text and records the requests it got."""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []

    async def ask(self, request: dict[str, Any], ctx: RequestContext) -> dict[str, Any]:
        self.requests.append(request)
        return {
            "answer": {"plain": "Yes, we ship to Georgia. See https://shop.example/shipping"},
            "conversation": {"id": "conv-9"},
        }


async def test_store_answers_come_through_ucp_ask() -> None:
    from agentsku_assistant.adapters.ask_adapter import UCPAskAdapter
    from agentsku_assistant.domain.models import BuyerContext, StoreAnswer

    desk = StoreDesk()
    async with shop(ask=desk) as (adapter, client, _):
        assert (await adapter.capabilities(HOST)).supports(Capability.ASK)
        answer = await UCPAskAdapter(client).ask(
            HOST,
            "Do you ship to Georgia?",
            product_id="prod-sneakers",
            conversation_id="conv-8",
            buyer=BuyerContext(language="ka"),
        )
    assert answer == StoreAnswer(
        text="Yes, we ship to Georgia. See (link)", conversation_id="conv-9"
    )
    assert desk.requests[0]["query"] == "Do you ship to Georgia?"
    assert desk.requests[0]["ids"] == ["prod-sneakers"]
    assert desk.requests[0]["conversation"] == {"id": "conv-8"}
    assert desk.requests[0]["context"] == {"language": "ka"}


def test_an_empty_answer_is_a_port_error() -> None:
    from agentsku_assistant.adapters.ask_adapter import to_answer

    with pytest.raises(PortError):
        to_answer({"answer": {"plain": "  "}})


def test_rating_images_and_categories_reach_the_product() -> None:
    from ucp.protocol.models import CatalogItem

    from agentsku_assistant.adapters.ucp_adapter import to_product
    from agentsku_assistant.domain.models import ProductRating

    item = CatalogItem.model_validate(
        {
            "merchant_host": HOST,
            "item_id": "p1",
            "title": "Runner",
            "image_url": "https://shop.example/a.webp",
            "image_urls": ["https://shop.example/a.webp", "http://shop.example/b.webp"],
            "rating": {"value": 9, "scale_min": 0, "scale_max": 10, "count": 40},
            "categories": ["Shoes"],
            "variants": [{"sku_id": "s1", "price": {"amount_minor": 8000, "currency": "USD"}}],
        }
    )
    product = to_product(item, HOST)
    assert product is not None
    assert product.image_urls == ("https://shop.example/a.webp",)
    assert product.rating == ProductRating(value=9, scale_min=0, scale_max=10, count=40)
    assert product.rating.out_of_five == 4.6
    assert product.categories == ("Shoes",)
