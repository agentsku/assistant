"""The wire's base model and the https-only URL types every event uses."""

from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from ..domain.models import (
    Source,
)
from ..domain.policies import safe_https_url


def _optional_url(value: str | None) -> str | None:
    """`value` when it is a safe https:// URL, else None."""
    return None if value is None else safe_https_url(value)


def _required_url(value: str) -> str:
    """`value` when it is a safe https:// URL, else a validation error."""
    url = safe_https_url(value)
    if url is None:
        raise ValueError("must be an https:// URL")
    return url


type OptionalSafeUrl = Annotated[str | None, AfterValidator(_optional_url)]


type SafeUrl = Annotated[str, AfterValidator(_required_url)]


class WireModel(BaseModel):
    """A camelCase wire model that also accepts snake_case names."""

    model_config = ConfigDict(
        alias_generator=to_camel, validate_by_name=True, validate_by_alias=True, frozen=True
    )


class SourceLink(WireModel):
    """A cited source."""

    title: str
    url: SafeUrl


def _links(sources: tuple[Source, ...]) -> list[SourceLink]:
    """Sources with safe https URLs only."""
    return [SourceLink(title=s.title, url=url) for s in sources if (url := safe_https_url(s.url))]


type ShortText = Annotated[str, Field(min_length=1, max_length=40)]
