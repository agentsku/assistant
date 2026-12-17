"""Capability-driven tool registry.

Each tool is a plugin that declares what it `requires` (UCP capabilities the store must have
negotiated, ports that must be configured) and may refine that per turn with `applies` (the
shopper granted permission, the tenant configured a contact). The registry checks both, applies
the agent's `tools:` settings (enable, description, prompt rule) and binds the tool to the turn.
The core never branches on which merchant it serves.

Registering a second tool under a taken name is an error unless it is registered with
`replace=True`: overriding a built-in is always explicit. Overrides are process-wide; a
tenant-specific tool is a new tool, off by default and enabled in that agent's settings.
"""

import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, fields, replace
from typing import ClassVar, Protocol

from ..ports import ToolSpec
from .context import Ports, TurnContext

log = logging.getLogger(__name__)

_PORTS = frozenset(f.name for f in fields(Ports))


@dataclass(frozen=True, slots=True)
class Requires:
    """What a tool needs before it is offered: negotiated UCP capabilities and configured ports
    (field names of `Ports`, e.g. "research").
    """

    capabilities: frozenset[str] = field(default_factory=frozenset)
    ports: frozenset[str] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        """Reject port names `Ports` doesn't have, so a typo fails at startup."""
        unknown = self.ports - _PORTS
        if unknown:
            raise ValueError(f"unknown ports {sorted(unknown)}; known: {sorted(_PORTS)}")

    def missing(self, ctx: TurnContext) -> str | None:
        """Why `ctx` doesn't satisfy this, or None when it does."""
        caps = sorted(c for c in self.capabilities if not ctx.capabilities.supports(c))
        if caps:
            return f"store lacks {', '.join(caps)}"
        ports = sorted(p for p in self.ports if getattr(ctx.ports, p) is None)
        if ports:
            return f"no {', '.join(ports)} port"
        return None


class ToolPlugin(Protocol):
    """A tool that binds itself to a turn when its requirements are met. Subclass `Tool` for the
    defaults.
    """

    @property
    def name(self) -> str:
        """The tool's name, as the model and the agent's `tools:` settings know it."""
        ...

    @property
    def requires(self) -> Requires:
        """Capabilities and ports the tool needs."""
        ...

    @property
    def enabled_by_default(self) -> bool:
        """Whether agents get the tool without enabling it in their settings."""
        ...

    def applies(self, ctx: TurnContext) -> bool:
        """True when, beyond `requires`, this tool should be offered this turn."""
        ...

    def bind(self, ctx: TurnContext) -> ToolSpec:
        """The tool bound to `ctx`."""
        ...


class Tool:
    """Base class for tool plugins: no requirements, always applies, on by default.

    Subclasses set `name` and `requires` and implement `bind`. Third-party tools usually set
    `enabled_by_default = False` so they are offered only to the agents that enable them.
    """

    name: ClassVar[str]
    requires: ClassVar[Requires] = Requires()
    enabled_by_default: ClassVar[bool] = True

    def applies(self, ctx: TurnContext) -> bool:
        """True: override for per-turn conditions such as consent."""
        return True

    def bind(self, ctx: TurnContext) -> ToolSpec:
        """The tool bound to `ctx`."""
        raise NotImplementedError


class ToolRegistry:
    """An ordered set of tool plugins, by unique name."""

    def __init__(self, plugins: Iterable[ToolPlugin] = ()) -> None:
        """Register `plugins`; names must be unique."""
        self._plugins: dict[str, ToolPlugin] = {}
        for plugin in plugins:
            self.register(plugin)

    def register(self, plugin: ToolPlugin, *, replace: bool = False) -> None:
        """Add `plugin`. With `replace`, it takes the place (and position) of the registered tool
        of the same name, which must exist.
        """
        taken = plugin.name in self._plugins
        if taken and not replace:
            raise ValueError(f"duplicate tool {plugin.name!r}; pass replace=True to override it")
        if replace and not taken:
            raise ValueError(f"no tool {plugin.name!r} to replace")
        self._plugins[plugin.name] = plugin

    @property
    def names(self) -> tuple[str, ...]:
        """Registered tool names, in registration order."""
        return tuple(self._plugins)

    def get(self, name: str) -> ToolPlugin | None:
        """The plugin registered as `name`, or None."""
        return self._plugins.get(name)

    def availability(self, ctx: TurnContext) -> dict[str, str | None]:
        """Each tool's name and why it isn't offered for `ctx` (None when it is)."""
        return {name: self._unavailable(plugin, ctx) for name, plugin in self._plugins.items()}

    def bind(self, ctx: TurnContext) -> Sequence[ToolSpec]:
        """The tools offered for `ctx`, bound to it, with the agent's tool settings applied."""
        specs: list[ToolSpec] = []
        for name, plugin in self._plugins.items():
            reason = self._unavailable(plugin, ctx)
            if reason is not None:
                log.debug("tool %s not offered: %s", name, reason)
                continue
            specs.append(_configure(plugin.bind(ctx), ctx))
        return specs

    @staticmethod
    def _unavailable(plugin: ToolPlugin, ctx: TurnContext) -> str | None:
        """Why `plugin` isn't offered for `ctx`, or None when it is."""
        settings = ctx.merchant.tool(plugin.name)
        enabled = plugin.enabled_by_default if settings.enabled is None else settings.enabled
        if not enabled:
            return "disabled for this agent"
        missing = plugin.requires.missing(ctx)
        if missing is not None:
            return missing
        if not plugin.applies(ctx):
            return "does not apply this turn"
        return None


def _configure(spec: ToolSpec, ctx: TurnContext) -> ToolSpec:
    """`spec` with the agent's description and prompt-rule overrides."""
    settings = ctx.merchant.tool(spec.name)
    return replace(
        spec,
        description=settings.description or spec.description,
        instructions=spec.instructions if settings.instructions is None else settings.instructions,
    )
