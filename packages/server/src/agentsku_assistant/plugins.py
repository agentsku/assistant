"""The plugin contract: how a package extends the assistant without touching the core.

A plugin is an installed package that declares an entry point in the `agentsku.plugins` group,
pointing at a `setup(ext: Extensions) -> None` function:

    [project.entry-points."agentsku.plugins"]
    acme = "acme_agent:setup"

`setup` registers tools (new ones, or `replace=True` to override a built-in) and hooks. Only the
plugins named in the `ASKU_PLUGINS` setting are loaded, in that order. Plugin tools run inside the
same tool chain as built-in ones, so the chain's guarantees (event guard, result checks, timeouts,
error isolation) and the wire schemas' URL checks hold for them too.
"""

from collections.abc import Callable
from dataclasses import dataclass

from .hooks import Hooks
from .tools.registry import ToolRegistry

ENTRY_POINT_GROUP = "agentsku.plugins"


@dataclass(frozen=True, slots=True)
class Extensions:
    """What a plugin's `setup` may extend."""

    tools: ToolRegistry
    hooks: Hooks


type PluginSetup = Callable[[Extensions], None]
