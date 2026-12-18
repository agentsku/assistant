"""Shared value types: locales, enumerations, https URLs, colors and configuration text."""

from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import AfterValidator, Field, StringConstraints

type Locale = str
"""A BCP 47 language tag such as "en" or "ka"."""
type FitVerdict = Literal["true_to_size", "runs_small", "runs_large", "unknown"]
type FitMagnitude = Literal["none", "half_size", "full_size"]
type Sentiment = Literal["positive", "mixed", "negative", "unknown"]
type Role = Literal["user", "assistant"]
type CountryCode = Annotated[str, Field(pattern=r"^[A-Z]{2}$")]
"""An ISO 3166-1 alpha-2 country code, such as "GE"."""

UCP_VERSION = "2026-08-25"
"""The UCP version the assistant speaks."""


def _https(url: str | None) -> str | None:
    """`url` when it is https:// with a host and no credentials; else a validation error."""
    if url is None:
        return None
    parts = urlsplit(url.strip())
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise ValueError("must be an https:// URL")
    return parts.geturl()


type HttpsUrl = Annotated[str, Field(max_length=2048), AfterValidator(_https)]
type HexColor = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]
type Text = Annotated[str, StringConstraints(strip_whitespace=True)]
"""Configuration text, with surrounding whitespace removed (YAML block scalars end in a newline)."""
