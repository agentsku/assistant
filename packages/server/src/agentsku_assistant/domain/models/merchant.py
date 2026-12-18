"""A merchant's agent configuration: widget, prompt and tool settings."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, JsonValue

from .base import CountryCode, HexColor, HttpsUrl, Locale, Text


class SupportContact(BaseModel, frozen=True, extra="forbid"):
    """Where shoppers reach a human."""

    label: Annotated[Text, Field(min_length=1, max_length=60)] = "Talk to a human"
    url: HttpsUrl


class Appearance(BaseModel, frozen=True, extra="forbid"):
    """How the widget looks. AgentSKU's own palette unless the merchant sets an accent."""

    mode: Literal["dark", "light", "auto"] = "dark"
    accent: HexColor | None = None
    """Replaces the AgentSKU cyan-to-mint gradient with one solid brand color."""
    position: Literal["bottom-right", "bottom-left"] = "bottom-right"
    offset_bottom: int = Field(default=20, ge=0, le=240)
    """Pixels above the viewport bottom, to clear sticky add-to-cart bars."""
    mobile_mode: Literal["sheet", "fullscreen"] = "sheet"


class Branding(BaseModel, frozen=True, extra="forbid"):
    """The merchant's identity inside the widget."""

    logo_url: HttpsUrl | None = None
    launcher_icon_url: HttpsUrl | None = None
    show_powered_by: bool = True


class LocalizedContent(BaseModel, frozen=True, extra="forbid"):
    """What the widget says before the shopper does, in one language."""

    greeting: Annotated[Text, Field(max_length=160)] = ""
    starter_prompts: tuple[Annotated[Text, Field(min_length=1, max_length=120)], ...] = Field(
        default=(), max_length=4
    )


type LanguageCode = Annotated[str, Field(pattern=r"^[a-z]{2,3}$")]
"""An ISO 639 language code, as the widget reads it from the page's `lang`: "en", "ka"."""


class Content(LocalizedContent, frozen=True, extra="forbid"):
    """What the widget says before the shopper does: the greeting and prompts in the default
    locale, and the same in other languages under `locales`. The widget shows the set for the page's
    language and falls back to the default one.
    """

    locales: dict[LanguageCode, LocalizedContent] = Field(default_factory=dict, max_length=10)


class WidgetSettings(BaseModel, frozen=True, extra="forbid"):
    """Everything the SaaS dashboard edits about a tenant's widget. The embed carries only the
    publishable key; this is the single source of truth, validated on save.
    """

    appearance: Appearance = Appearance()
    branding: Branding = Branding()
    content: Content = Content()


class PromptSettings(BaseModel, frozen=True, extra="forbid"):
    """The agent's voice. These add to the built-in rules (grounding, safe links, formatting),
    which always come first and can't be removed from configuration.

    `{store}` and `{domain}` in `persona` are replaced with the tenant's name and store domain.
    """

    persona: Annotated[Text, Field(min_length=1, max_length=600)] = (
        "You are the shopping and support assistant for {store} ({domain})."
    )
    style: Annotated[Text, Field(max_length=600)] = (
        "Keep replies short: two to four sentences unless asked for more."
    )
    instructions: tuple[Annotated[Text, Field(min_length=1, max_length=600)], ...] = Field(
        default=(), max_length=30
    )
    """Merchant rules appended after the built-in and tool rules."""


class ToolSettings(BaseModel, frozen=True, extra="forbid"):
    """One tool's per-agent settings. A tool is still offered only when the store's capabilities
    and the configured ports allow it.
    """

    enabled: bool | None = None
    """None keeps the tool's default: built-in tools are on, plugin tools are off until enabled."""
    description: Annotated[Text, Field(min_length=1, max_length=1000)] | None = None
    """Replaces the description the model sees."""
    instructions: Annotated[Text, Field(max_length=1000)] | None = None
    """Replaces the tool's rule in the system prompt; empty removes it."""
    options: dict[str, JsonValue] = Field(default_factory=dict)
    """Tool-specific options, read by the tool itself."""


class MerchantConfig(BaseModel, frozen=True, extra="forbid"):
    """A tenant: one merchant's publishable key and its settings."""

    publishable_key: str
    store_domain: str
    name: str = ""
    allowed_origins: tuple[str, ...] = ()
    """Exact origins (scheme://host[:port]) the widget may be embedded on."""
    connected_stores: tuple[str, ...] = ()
    """Vetted UCP store domains searched live, with permission, on zero hits."""
    support: SupportContact | None = None
    policy_urls: tuple[str, ...] = ()
    """Extra policy pages besides https://{store}/llms.txt."""
    default_locale: Locale = "en"
    buyer_country: CountryCode | None = None
    """Where this store's shoppers are, sent to the store with every catalog call; None uses the
    deployment's ASKU_BUYER_COUNTRY."""
    rate_limit_per_minute: int = Field(default=30, gt=0)
    enrichment: bool = False
    prompt: PromptSettings = PromptSettings()
    tools: dict[str, ToolSettings] = Field(default_factory=dict)
    """Per-tool settings by tool name."""
    widget: WidgetSettings = WidgetSettings()

    def tool(self, name: str) -> ToolSettings:
        """The settings for tool `name`; defaults when the agent sets none."""
        return self.tools.get(name) or ToolSettings()
