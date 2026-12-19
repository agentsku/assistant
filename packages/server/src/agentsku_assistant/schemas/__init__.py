"""The wire contract: typed SSE events and request bodies, camelCase on the wire.

Card payloads are URL-agnostic: every link is the canonical URL a store's UCP catalog returned,
and the URL fields themselves only accept https:// (an optional unsafe URL becomes None, a
required one is a validation error), so no tool can send the widget a script or downgraded link.
Amounts are integer ISO 4217 minor units, as in UCP; the widget formats them with
Intl.NumberFormat for the shopper's locale.

`CardEvent` is the generic card any tool can emit without a widget release; the other card
events are the polished built-in renderers.
"""

from .base import OptionalSafeUrl, SafeUrl, ShortText, SourceLink, WireModel
from .cards import CardAction, CardField, CartLineCard, ProductCard, SizeVariant
from .config import (
    PublicAppearance,
    PublicBranding,
    PublicConfig,
    PublicContent,
    PublicLocalizedContent,
)
from .events import (
    CARD_EVENT_TYPES,
    CARD_EVENTS,
    TOOL_EVENT_TYPES,
    CardEvent,
    CartEvent,
    DoneEvent,
    ErrorEvent,
    Event,
    ProductCardsEvent,
    ReviewSummaryEvent,
    SizeAdviceEvent,
    StatusEvent,
    SupportEscalationEvent,
    TextDeltaEvent,
    encode_sse,
)
from .requests import ChatRequest, CheckoutRequest, CheckoutResponse, FeedbackRequest

__all__ = [
    "CARD_EVENTS",
    "CARD_EVENT_TYPES",
    "TOOL_EVENT_TYPES",
    "CardAction",
    "CardEvent",
    "CardField",
    "CartEvent",
    "CartLineCard",
    "ChatRequest",
    "CheckoutRequest",
    "CheckoutResponse",
    "DoneEvent",
    "ErrorEvent",
    "Event",
    "FeedbackRequest",
    "OptionalSafeUrl",
    "ProductCard",
    "ProductCardsEvent",
    "PublicAppearance",
    "PublicBranding",
    "PublicConfig",
    "PublicContent",
    "PublicLocalizedContent",
    "ReviewSummaryEvent",
    "SafeUrl",
    "ShortText",
    "SizeAdviceEvent",
    "SizeVariant",
    "SourceLink",
    "StatusEvent",
    "SupportEscalationEvent",
    "TextDeltaEvent",
    "WireModel",
    "encode_sse",
]
