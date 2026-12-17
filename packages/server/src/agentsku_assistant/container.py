"""Composition root: the one place concrete adapters are built and wired into the core."""

from contextlib import AsyncExitStack
from dataclasses import dataclass

import httpx2
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.providers.google import GoogleProvider
from redis.asyncio import Redis
from ucp import LocalSigner
from ucp.client import UCPClient, make_guarded_client
from ucp.protocol.discovery import AgentProfile
from ucp.protocol.versions import DEFAULT_UCP_VERSION

from .adapters.checkout_strategies import UCPCheckoutStrategy, URLRedirectStrategy
from .adapters.gemini_adapter import GeminiResearchAdapter, gemini_client
from .adapters.pydantic_ai_runtime import PydanticAIRuntime
from .adapters.redis_adapter import RedisCache, RedisRateLimiter, RedisThreadStore
from .adapters.support_adapter import HttpSupportAdapter
from .adapters.tenants import StaticTenantDirectory
from .adapters.ucp_adapter import UCPCatalogAdapter
from .checkout import CheckoutService
from .middleware.access import AccessGuard
from .orchestrator import ChatService
from .ports import TenantDirectory
from .settings import Settings
from .tools import Ports, default_registry


@dataclass(frozen=True, slots=True)
class Container:
    """The wired application services an inbound adapter needs."""

    settings: Settings
    tenants: TenantDirectory
    guard: AccessGuard
    chat: ChatService | None
    """None when no LLM is configured; chat then answers 503."""
    checkout: CheckoutService
    agent_profile: dict[str, object]
    """This agent's `/.well-known/ucp` document."""


def agent_profile(settings: Settings) -> AgentProfile:
    """This agent's UCP identity: MCP preferred, the catalog, cart and checkout capabilities."""
    return AgentProfile(
        profile_url=settings.ucp_agent_profile_url,
        supported_versions=(DEFAULT_UCP_VERSION,),
        preferred_transports=("mcp", "rest"),
    )


def agent_profile_document(
    profile: AgentProfile, signer: LocalSigner | None = None
) -> dict[str, object]:
    """The JSON served at the agent's profile URL, publishing the signing key if there is one."""
    return {
        "ucp": {
            "version": DEFAULT_UCP_VERSION,
            "capabilities": {
                name: [{"version": v} for v in profile.supported_versions]
                for name in sorted(profile.supported_capabilities)
            },
        },
        "keys": [signer.public_jwk()] if signer else [],
    }


async def build(settings: Settings, stack: AsyncExitStack) -> Container:
    """Build every adapter from `settings`, registering cleanups on `stack`."""
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    stack.push_async_callback(redis.aclose)
    cache = RedisCache(redis)

    http = make_guarded_client(timeout=settings.ucp_timeout_seconds)
    stack.push_async_callback(http.aclose)
    profile = agent_profile(settings)
    signer = (
        LocalSigner.from_pem(
            settings.ucp_signing_key_pem.get_secret_value(), kid=settings.ucp_signing_kid
        )
        if settings.ucp_signing_key_pem
        else None
    )
    ucp = UCPClient(
        agent_profile_url=settings.ucp_agent_profile_url,
        agent=profile,
        signer=signer,
        http=http,
        timeout=settings.ucp_timeout_seconds,
    )
    context = {"address_country": settings.buyer_country} if settings.buyer_country else None
    catalog = UCPCatalogAdapter(ucp, cache, context=context)

    research = None
    chat = None
    support = HttpSupportAdapter(http, cache)
    if settings.gemini_configured:
        api_http = httpx2.AsyncClient(follow_redirects=False)
        stack.push_async_callback(api_http.aclose)
        client = gemini_client(
            http=api_http,
            api_key=settings.gemini_api_key.get_secret_value() if settings.gemini_api_key else None,
            project=settings.gcp_project,
            location=settings.gcp_location,
        )
        research = GeminiResearchAdapter(client=client, model=settings.research_model, http=http)
        model = GoogleModel(settings.agent_model, provider=GoogleProvider(client=client))
        chat = ChatService(
            runtime=PydanticAIRuntime(model, max_requests=settings.agent_max_requests),
            registry=default_registry(),
            ports=Ports(catalog=catalog, cache=cache, research=research, support=support),
            threads=RedisThreadStore(redis),
        )

    tenants = StaticTenantDirectory.from_file(settings.tenants_file)
    return Container(
        settings=settings,
        tenants=tenants,
        guard=AccessGuard(tenants=tenants, limiter=RedisRateLimiter(redis)),
        chat=chat,
        checkout=CheckoutService(
            catalog=catalog,
            strategies=[UCPCheckoutStrategy(ucp), URLRedirectStrategy(catalog)],
        ),
        agent_profile=agent_profile_document(profile, signer),
    )
