"""Capability-driven tool plugins and their registry."""

from .catalog import LookupProduct, SearchCatalog, ShowMore
from .connected import SearchConnectedStores
from .context import Ports, TurnContext
from .registry import Requires, Tool, ToolPlugin, ToolRegistry
from .research import ResearchModelSizing, ResearchReviews
from .support import GetSupportAnswer, RequestHuman

__all__ = [
    "GetSupportAnswer",
    "LookupProduct",
    "Ports",
    "RequestHuman",
    "Requires",
    "ResearchModelSizing",
    "ResearchReviews",
    "SearchCatalog",
    "SearchConnectedStores",
    "ShowMore",
    "Tool",
    "ToolPlugin",
    "ToolRegistry",
    "TurnContext",
    "default_registry",
]


def default_registry() -> ToolRegistry:
    """Every v1 tool, in the order the model sees them."""
    return ToolRegistry(
        [
            SearchCatalog(),
            ShowMore(),
            LookupProduct(),
            ResearchReviews(),
            ResearchModelSizing(),
            SearchConnectedStores(),
            GetSupportAnswer(),
            RequestHuman(),
        ]
    )
