"""The widget's public configuration: a tenant's settings minus anything private."""

from ..domain.models import (
    MerchantConfig,
)
from .base import SourceLink, WireModel


class PublicAppearance(WireModel):
    """Appearance as the widget reads it."""

    mode: str
    accent: str | None
    position: str
    offset_bottom: int
    mobile_mode: str


class PublicBranding(WireModel):
    """Branding as the widget reads it."""

    logo_url: str | None
    launcher_icon_url: str | None
    show_powered_by: bool


class PublicLocalizedContent(WireModel):
    """The greeting and starter prompts in one language, as the widget reads them."""

    greeting: str
    starter_prompts: list[str]


class PublicContent(PublicLocalizedContent):
    """Content as the widget reads it: the default locale's, and other languages' by code."""

    locales: dict[str, PublicLocalizedContent]


class PublicConfig(WireModel):
    """GET /v1/config: the tenant's widget settings. The widget's only source of configuration."""

    store: str
    name: str
    locale: str
    appearance: PublicAppearance
    branding: PublicBranding
    content: PublicContent
    support: SourceLink | None

    @classmethod
    def from_merchant(cls, merchant: MerchantConfig) -> PublicConfig:
        """The public view of `merchant`; secrets and internals stay server-side."""
        widget = merchant.widget
        support = merchant.support
        return cls(
            store=merchant.store_domain,
            name=merchant.name or merchant.store_domain,
            locale=merchant.default_locale,
            appearance=PublicAppearance(**widget.appearance.model_dump()),
            branding=PublicBranding(**widget.branding.model_dump()),
            content=PublicContent(
                greeting=widget.content.greeting,
                starter_prompts=list(widget.content.starter_prompts),
                locales={
                    code: PublicLocalizedContent(
                        greeting=localized.greeting,
                        starter_prompts=list(localized.starter_prompts),
                    )
                    for code, localized in widget.content.locales.items()
                },
            ),
            support=SourceLink(title=support.label, url=support.url) if support else None,
        )
