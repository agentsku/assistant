"""The chat use case: one shopper message in, one ordered stream of typed events out.

`ChatService` holds the thread, prepares the turn, runs it and saves it; `TurnStream` merges tool
events and reply text into one ordered stream; `ThreadKeeper` owns thread persistence and holds.
"""

from .service import ChatService
from .stream import TurnStream
from .threads import ThreadKeeper

__all__ = ["ChatService", "ThreadKeeper", "TurnStream"]
