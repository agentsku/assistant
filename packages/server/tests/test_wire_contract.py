"""The widget and the server agree on which events are cards.

The widget's SSE parser drops event types it doesn't know, so a card event the server can send but
`CARD_TYPES` in packages/widget/src/protocol.ts lacks would silently never render.
"""

import re
from pathlib import Path

from agentsku_assistant.schemas import CARD_EVENT_TYPES

PROTOCOL = Path(__file__).parents[2] / "widget" / "src" / "protocol.ts"


def widget_card_types() -> set[str]:
    source = PROTOCOL.read_text(encoding="utf-8")
    match = re.search(r"export const CARD_TYPES = \[(.*?)\]", source, re.DOTALL)
    assert match, "CARD_TYPES not found in protocol.ts"
    return set(re.findall(r'"([a-z_]+)"', match.group(1)))


def test_widget_knows_every_card_event() -> None:
    assert widget_card_types() == CARD_EVENT_TYPES
