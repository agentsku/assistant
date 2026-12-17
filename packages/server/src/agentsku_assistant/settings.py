"""Runtime settings, read from ASKU_* environment variables (and .env in development)."""

from functools import cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Service configuration."""

    model_config = SettingsConfigDict(
        env_prefix="ASKU_", env_file=".env", extra="ignore", use_attribute_docstrings=True
    )

    redis_url: str = "redis://localhost:6379/0"
    """Redis 8; every key lives under `asku:`, so a shared instance is safe."""
    tenants_file: Path = Path("tenants.json")
    """JSON array of merchant configs (publishable key, store, allowed origins...)."""

    gemini_api_key: SecretStr | None = None
    """Enables the agent and grounded research. Without it, /v1/chat/stream answers 503."""
    agent_model: str = "gemini-3.8-flash"
    """Gemini model for the conversational agent: fast catalog triage and replies."""
    research_model: str = "gemini-3.8-flash"
    """Gemini model for grounded review and sizing research."""
    agent_max_requests: int = Field(default=8, gt=0)
    """Model requests allowed per turn, bounding tool-call loops."""

    ucp_agent_profile_url: str = "https://api.agentsku.dev/.well-known/ucp"
    """This agent's public UCP profile; stores fetch it, so it must be reachable."""
    ucp_signing_key_pem: SecretStr | None = None
    """EC P-256 or Ed25519 private key (PEM) for RFC 9421 request signatures. Stores built on
    agentsku-ucp reject unsigned agents; its public key is published in this agent's profile."""
    ucp_signing_kid: str = "asku-1"
    ucp_timeout_seconds: float = Field(default=8.0, gt=0)
    buyer_country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    """UCP buyer context country sent with searches, e.g. GE."""

    cors_max_age: int = 600
    trusted_proxy_hops: int = Field(default=1, ge=0)
    """Reverse proxies (Nginx) in front of the API; the client IP is read from X-Forwarded-For."""

    @field_validator("gemini_api_key", "ucp_signing_key_pem", "buyer_country", mode="before")
    @classmethod
    def _blank_is_unset(cls, value: object) -> object:
        """Treat empty or blank values (e.g. `VAR=` in compose) as not configured."""
        return None if isinstance(value, str) and not value.strip() else value


@cache
def get_settings() -> Settings:
    """Settings, loaded once."""
    return Settings()
