"""Composition root: the one place concrete adapters are built and wired into the core."""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from datetime import timedelta
from importlib.metadata import entry_points

import httpx2
from pydantic_ai.models import Model
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.providers.google import GoogleProvider
from redis.asyncio import Redis
from ucp import LocalSigner
from ucp.client import CircuitBreaker, UCPClient, make_guarded_client
from ucp.protocol.discovery import DEFAULT_AGENT_CAPABILITIES, AgentProfile
from ucp.protocol.versions import DEFAULT_UCP_VERSION

from .adapters.ask_adapter import UCPAskAdapter
from .adapters.cart_adapter import UCPCartAdapter
from .adapters.checkout_strategies import (
    UCPCartStrategy,
    UCPCheckoutStrategy,
    URLRedirectStrategy,
)
from .adapters.gemini_adapter import GeminiResearchAdapter, gemini_client
from .adapters.pydantic_ai_runtime import PydanticAIRuntime
from .adapters.redis_adapter import (
    RedisCache,
    RedisFeedbackStore,
    RedisRateLimiter,
    RedisThreadStore,
)
from .adapters.support_adapter import HttpSupportAdapter
from .adapters.telemetry import agent_instrumentation
from .adapters.tenants import StaticTenantDirectory
from .adapters.ucp_adapter import UCPCatalogAdapter
from .checkout import CheckoutService
from .domain import keys
from .domain.models import Capability
from .hooks import Hooks
from .middleware.access import AccessGuard
from .orchestrator import ChatService
from .plugins import ENTRY_POINT_GROUP, Extensions, PluginSetup
from .ports import FeedbackStore, TenantDirectory
from .settings import Settings
from .tools import Ports, default_registry

type Probe = Callable[[], Awaitable[bool]]


@dataclass(frozen=True, slots=True)
class Container:
    """The wired application services an inbound adapter needs."""

    settings: Settings
    tenants: TenantDirectory
    guard: AccessGuard
    chat: ChatService | None
    """None when no LLM is configured; chat then answers 503."""
    checkout: CheckoutService
    feedback: FeedbackStore
    agent_profile: dict[str, object]
    """This agent's `/.well-known/ucp` document."""
    probes: Mapping[str, Probe] = field(default_factory=dict)
    """Readiness checks by name, run by /v1/ready."""


def agent_profile(settings: Settings) -> AgentProfile:
    """This agent's UCP identity: MCP preferred; the catalog, cart, checkout and order
    capabilities, and Ask. A store offers only what both profiles list, so a capability the
    assistant has a tool for must be declared here."""
    return AgentProfile(
        profile_url=settings.ucp_agent_profile_url,
        supported_versions=(DEFAULT_UCP_VERSION,),
        supported_capabilities=DEFAULT_AGENT_CAPABILITIES | {Capability.ASK},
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


def agent_model(settings: Settings, provider: GoogleProvider) -> Model:
    """The agent's model, falling back to `agent_fallback_models` in order when its API fails."""
    primary = GoogleModel(settings.agent_model, provider=provider)
    if not settings.agent_fallback_models:
        return primary
    return FallbackModel(
        primary, *(GoogleModel(name, provider=provider) for name in settings.agent_fallback_models)
    )


def load_plugins(names: Sequence[str], ext: Extensions) -> None:
    """Run the `setup` of each named `agentsku.plugins` entry point, in order."""
    available = {ep.name: ep for ep in entry_points(group=ENTRY_POINT_GROUP)}
    missing = [name for name in names if name not in available]
    if missing:
        raise RuntimeError(
            f"plugins {missing} are not installed; installed: {sorted(available) or 'none'}"
        )
    for name in names:
        setup: PluginSetup = available[name].load()
        setup(ext)


def extensions(settings: Settings) -> Extensions:
    """The built-in tools, extended by the configured plugins."""
    ext = Extensions(tools=default_registry(), hooks=Hooks())
    load_plugins(settings.plugins, ext)
    return ext


@dataclass(frozen=True, slots=True)
class _Infrastructure:
    """The shared clients every area is built on."""

    redis: Redis
    cache: RedisCache
    http: httpx2.AsyncClient
    """The SSRF-guarded client for store and support pages."""
    ucp: UCPClient
    profile: AgentProfile
    signer: LocalSigner | None


async def _infrastructure(settings: Settings, stack: AsyncExitStack) -> _Infrastructure:
    """Redis, the guarded HTTP client and the UCP client, closed with `stack`."""
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    stack.push_async_callback(redis.aclose)
    http = make_guarded_client(timeout=settings.ucp_timeout_seconds)
    stack.push_async_callback(http.aclose)
    profile = agent_profile(settings)
    signer = _signer(settings)
    ucp = UCPClient(
        agent_profile_url=settings.ucp_agent_profile_url,
        agent=profile,
        signer=signer,
        http=http,
        timeout=settings.ucp_timeout_seconds,
        circuit_breaker=CircuitBreaker(failure_threshold=5, recovery_timeout_seconds=30),
    )
    return _Infrastructure(redis, RedisCache(redis), http, ucp, profile, signer)


def _signer(settings: Settings) -> LocalSigner | None:
    """This agent's request signer, when a signing key is configured."""
    pem = settings.ucp_signing_key_pem
    if pem is None:
        return None
    return LocalSigner.from_pem(pem.get_secret_value(), kid=settings.ucp_signing_kid)


def _catalog(settings: Settings, infra: _Infrastructure) -> UCPCatalogAdapter:
    """Catalog search and discovery over UCP, priced for the configured buyer country."""
    context = {"address_country": settings.buyer_country} if settings.buyer_country else None
    return UCPCatalogAdapter(infra.ucp, infra.cache, context=context)


def _chat(
    settings: Settings,
    stack: AsyncExitStack,
    infra: _Infrastructure,
    catalog: UCPCatalogAdapter,
    ext: Extensions,
) -> ChatService | None:
    """The chat service, or None without a model (chat then answers 503)."""
    if not settings.gemini_configured:
        return None
    api_http = httpx2.AsyncClient(follow_redirects=False)
    stack.push_async_callback(api_http.aclose)
    key = settings.gemini_api_key
    client = gemini_client(
        http=api_http,
        api_key=key.get_secret_value() if key else None,
        project=settings.gcp_project,
        location=settings.gcp_location,
    )
    return ChatService(
        runtime=PydanticAIRuntime(
            agent_model(settings, GoogleProvider(client=client)),
            max_requests=settings.agent_max_requests,
            max_tool_calls=settings.agent_max_tool_calls,
            max_total_tokens=settings.agent_max_total_tokens,
            timeout_seconds=settings.turn_timeout_seconds,
            instrumentation=agent_instrumentation(settings),
            billing_labels=settings.gcp_project is not None,
        ),
        registry=ext.tools,
        ports=Ports(
            catalog=catalog,
            cache=infra.cache,
            research=GeminiResearchAdapter(
                client=client, model=settings.research_model, http=infra.http
            ),
            support=HttpSupportAdapter(infra.http, infra.cache),
            cart=UCPCartAdapter(infra.ucp, infra.cache),
            ask=UCPAskAdapter(infra.ucp),
        ),
        threads=RedisThreadStore(infra.redis),
        thread_hold=max(keys.THREAD_LOCK_TTL, timedelta(seconds=2 * settings.turn_timeout_seconds)),
        hooks=ext.hooks,
    )


def _checkout(infra: _Infrastructure, catalog: UCPCatalogAdapter, hooks: Hooks) -> CheckoutService:
    """Checkout handoff: a UCP cart, else a UCP checkout, else the product page."""
    return CheckoutService(
        catalog=catalog,
        strategies=[
            UCPCartStrategy(infra.ucp, infra.cache),
            UCPCheckoutStrategy(infra.ucp, infra.cache),
            URLRedirectStrategy(catalog),
        ],
        hooks=hooks,
    )


def _probes(redis: Redis, tenants: StaticTenantDirectory) -> dict[str, Probe]:
    """Readiness: Redis answers and at least one agent is loaded."""

    async def redis_ready() -> bool:
        return bool(await redis.ping())

    async def agents_ready() -> bool:
        return len(tenants) > 0

    return {"redis": redis_ready, "agents": agents_ready}


async def build(settings: Settings, stack: AsyncExitStack) -> Container:
    """Build every adapter from `settings`, registering cleanups on `stack`."""
    infra = await _infrastructure(settings, stack)
    ext = extensions(settings)
    catalog = _catalog(settings, infra)
    tenants = StaticTenantDirectory.from_directory(settings.agents_path)
    return Container(
        settings=settings,
        tenants=tenants,
        guard=AccessGuard(tenants=tenants, limiter=RedisRateLimiter(infra.redis)),
        chat=_chat(settings, stack, infra, catalog, ext),
        checkout=_checkout(infra, catalog, ext.hooks),
        feedback=RedisFeedbackStore(infra.redis),
        agent_profile=agent_profile_document(infra.profile, infra.signer),
        probes=_probes(infra.redis, tenants),
    )
