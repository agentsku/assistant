"""Shopper threads, turns, the products they were shown, and reply feedback."""

from collections.abc import Iterable
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from .base import Role
from .catalog import MoreResults


class Turn(BaseModel, frozen=True):
    """One message in a conversation."""

    role: Role
    content: str


class ShownProduct(BaseModel, frozen=True):
    """A product the shopper was shown as a card, remembered so a later turn can refer to it
    ("the second one", "that one in 43") by its id."""

    id: str
    store: str
    title: str


MAX_SHOWN = 12
"""How many recently shown products a thread remembers."""


class Thread(BaseModel):
    """A shopper's conversation and the state carried between turns."""

    id: str
    tenant: str
    turns: list[Turn] = Field(default_factory=list)
    pending_connected_search: str | None = None
    """The query the assistant offered to search connected stores for, awaiting consent."""
    store_conversations: dict[str, str] = Field(default_factory=dict)
    """The Ask conversation open with each store, so a follow-up question continues it."""
    more: MoreResults | None = None
    """The latest search, when the store has more results for it."""
    shown: list[ShownProduct] = Field(default_factory=list)
    """Products shown as cards, oldest first, at most `MAX_SHOWN`. The turns keep only text, so
    this is how the model knows the ids of what the shopper saw in earlier turns."""

    def window(self, max_turns: int) -> list[Turn]:
        """The latest `max_turns` turns."""
        return self.turns[-max_turns:] if max_turns > 0 else []

    def remember(self, products: Iterable[ShownProduct]) -> None:
        """Add `products` as the most recently shown, each once, keeping the latest `MAX_SHOWN`."""
        for product in products:
            self.shown = [
                p for p in self.shown if (p.store, p.id) != (product.store, product.id)
            ] + [product]
        del self.shown[:-MAX_SHOWN]


class Feedback(BaseModel, frozen=True):
    """A shopper's thumbs up or down on one reply: ids and the rating only, never the text."""

    thread_id: str
    turn_id: str
    rating: Literal["up", "down"]
    at: datetime
