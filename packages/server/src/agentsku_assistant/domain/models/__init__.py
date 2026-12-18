"""Store-agnostic domain models.

Products are addressed only by the opaque ids and the canonical `url` a merchant's UCP catalog
returns; nothing here knows a store's URL structure. Money is integer ISO 4217 minor units, as on
the UCP wire.
"""

from .base import (
    UCP_VERSION,
    CountryCode,
    FitMagnitude,
    FitVerdict,
    HexColor,
    HttpsUrl,
    Locale,
    Role,
    Sentiment,
    Text,
)
from .cart import Cart, CartLine
from .catalog import (
    BuyerContext,
    CatalogPage,
    CatalogQuery,
    MoreResults,
    PageContext,
    PageId,
    Product,
    ProductRating,
    ProductVariant,
    StorePolicy,
)
from .conversation import MAX_SHOWN, Feedback, ShownProduct, Thread, Turn
from .merchant import (
    Appearance,
    Branding,
    Content,
    LanguageCode,
    LocalizedContent,
    MerchantConfig,
    PromptSettings,
    SupportContact,
    ToolSettings,
    WidgetSettings,
)
from .research import (
    FIT_METADATA_KEY,
    FitData,
    GroundedSnippet,
    PolicyDocument,
    ReviewSummary,
    SizeAdvice,
    Source,
    StoreAnswer,
)
from .store import Capability, StoreCapabilities

__all__ = [
    "FIT_METADATA_KEY",
    "MAX_SHOWN",
    "UCP_VERSION",
    "Appearance",
    "Branding",
    "BuyerContext",
    "Capability",
    "Cart",
    "CartLine",
    "CatalogPage",
    "CatalogQuery",
    "Content",
    "CountryCode",
    "Feedback",
    "FitData",
    "FitMagnitude",
    "FitVerdict",
    "GroundedSnippet",
    "HexColor",
    "HttpsUrl",
    "LanguageCode",
    "Locale",
    "LocalizedContent",
    "MerchantConfig",
    "MoreResults",
    "PageContext",
    "PageId",
    "PolicyDocument",
    "Product",
    "ProductRating",
    "ProductVariant",
    "PromptSettings",
    "ReviewSummary",
    "Role",
    "Sentiment",
    "ShownProduct",
    "SizeAdvice",
    "Source",
    "StoreAnswer",
    "StoreCapabilities",
    "StorePolicy",
    "SupportContact",
    "Text",
    "Thread",
    "ToolSettings",
    "Turn",
    "WidgetSettings",
]
