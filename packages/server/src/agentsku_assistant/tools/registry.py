"""Capability-driven tool registry.

Each tool is a plugin that decides from the turn's context whether it applies (the store
advertises the capability, the port is configured, the shopper granted permission) and builds a
`ToolSpec` bound to that context. The core never branches on which merchant it serves.
"""

from collections.abc import Iterable, Sequence
from typing import Protocol

from ..ports import ToolSpec
from .context import TurnContext


class ToolPlugin(Protocol):
    """A tool that binds itself to a turn when it applies."""

    name: str

    def applies(self, ctx: TurnContext) -> bool:
        """True when this tool should be offered to the model this turn."""
        ...

    def bind(self, ctx: TurnContext) -> ToolSpec:
        """The tool bound to `ctx`."""
        ...


class ToolRegistry:
    """An ordered set of tool plugins."""

    def __init__(self, plugins: Iterable[ToolPlugin]) -> None:
        """Register `plugins`; names must be unique."""
        self._plugins: dict[str, ToolPlugin] = {}
        for plugin in plugins:
            if plugin.name in self._plugins:
                raise ValueError(f"duplicate tool {plugin.name!r}")
            self._plugins[plugin.name] = plugin

    @property
    def names(self) -> tuple[str, ...]:
        """Registered tool names, in registration order."""
        return tuple(self._plugins)

    def bind(self, ctx: TurnContext) -> Sequence[ToolSpec]:
        """The tools that apply to `ctx`, bound to it."""
        return [p.bind(ctx) for p in self._plugins.values() if p.applies(ctx)]
