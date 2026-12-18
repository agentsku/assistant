"""A harness for testing one tool plugin in isolation, through the real registry and tool chain.

harness = ToolHarness(catalog=FakeCatalog({"shop.example": [product()]}))
result = await harness.call(MyTool(), {"query": "runner"})
assert harness.event_types == ["status", "card"]
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from ..domain.models import MerchantConfig, StoreCapabilities, Thread, ToolSettings
from ..middleware.tool_chain import guard_emit, tool_layers, wrap
from ..ports import ToolSpec, Usage
from ..schemas import WireModel
from ..tools.context import Ports, TurnContext
from ..tools.registry import ToolPlugin, ToolRegistry
from .fakes import FakeAsk, FakeCarts, FakeCatalog, FakeResearch, FakeSupport, MemoryCache, merchant


@dataclass
class ToolHarness:
    """A turn's context built from fakes. `capabilities` defaults to the fake catalog's."""

    merchant: MerchantConfig = field(default_factory=merchant)
    catalog: FakeCatalog = field(default_factory=FakeCatalog)
    cache: MemoryCache = field(default_factory=MemoryCache)
    research: FakeResearch | None = None
    support: FakeSupport | None = None
    cart: FakeCarts | None = None
    ask: FakeAsk | None = None
    capabilities: StoreCapabilities | None = None
    consent_query: str | None = None
    locale: str = "en"
    thread: Thread = field(default_factory=lambda: Thread(id="harness-thread", tenant="pk_test"))
    events: list[WireModel] = field(default_factory=list)

    @property
    def event_types(self) -> list[str]:
        """The type of each event emitted so far."""
        return [str(getattr(e, "type", "?")) for e in self.events]

    def enable(self, name: str, **settings: Any) -> None:
        """Enable tool `name` for the harness's agent, with optional ToolSettings fields."""
        tools = dict(self.merchant.tools)
        tools[name] = ToolSettings(enabled=True, **settings)
        self.merchant = self.merchant.model_copy(update={"tools": tools})

    def context(self) -> TurnContext:
        """A fresh turn context whose events go to `events`, through the tool event guard."""
        return TurnContext(
            merchant=self.merchant,
            capabilities=self.capabilities or self.catalog.caps,
            thread=self.thread,
            locale=self.locale,
            ports=Ports(
                catalog=self.catalog,
                cache=self.cache,
                research=self.research,
                support=self.support,
                cart=self.cart,
                ask=self.ask,
            ),
            emit=guard_emit(self.events.append),
            consent_query=self.consent_query,
        )

    def unavailable(self, plugin: ToolPlugin) -> str | None:
        """Why the registry wouldn't offer `plugin` this turn, or None when it would."""
        return ToolRegistry([plugin]).availability(self.context())[plugin.name]

    def bind(self, plugin: ToolPlugin) -> ToolSpec:
        """`plugin` bound as the registry binds it, with the agent's tool settings applied."""
        specs = ToolRegistry([plugin]).bind(self.context())
        if not specs:
            raise LookupError(f"{plugin.name} is not offered: {self.unavailable(plugin)}")
        return specs[0]

    async def call(self, plugin: ToolPlugin, args: Mapping[str, Any]) -> Any:
        """Call `plugin` with `args` through the tool chain, as the model would."""
        spec = self.bind(plugin)
        (wrapped,) = wrap([spec], tool_layers(guard_emit(self.events.append), Usage()))
        return await wrapped.handler(spec.args_model.model_validate(dict(args)))
