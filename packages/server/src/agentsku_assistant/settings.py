"""Runtime settings, read from ASKU_* environment variables (and .env in development)."""

from functools import cache
from pathlib import Path
from typing import Annotated

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Service configuration."""

    model_config = SettingsConfigDict(
        env_prefix="ASKU_",
        env_file=".env",
        extra="ignore",
        use_attribute_docstrings=True,
    )

    redis_url: str = "redis://localhost:6379/0"
    """Redis 8; every key lives under `asku:`, so a shared instance is safe."""
    agents_path: Path = Path("agents")
    """A directory of YAML agent files, one per publishable key, merged over `_defaults.yaml`."""
    plugins: Annotated[list[str], NoDecode] = Field(default_factory=list)
    """Names of installed `agentsku.plugins` entry points to load, e.g. ["acme"]. Only listed
    plugins run, so installing a package never changes the agent by itself."""

    gemini_api_key: SecretStr | None = None
    """Gemini Developer API key (AI Studio). For development; the free tier may use prompts to
    improve Google's products, so production should use Vertex AI (`gcp_project`)."""
    gcp_project: str | None = None
    """Google Cloud project for Gemini on Vertex AI. Takes precedence over the API key; billed to
    the project, so trial and startup credits apply. Authenticates with Application Default
    Credentials (the VM's service account, or `gcloud auth application-default login`)."""
    gcp_location: str = "global"
    """Vertex AI location for Gemini requests."""
    agent_model: str = "gemini-3.8-flash"
    """Gemini model for the conversational agent: fast catalog triage and replies."""
    agent_fallback_models: Annotated[list[str], NoDecode] = Field(default_factory=list)
    """Gemini models tried in order when the agent model's API fails (an outage, a model
    retired), e.g. ["gemini-3.8-flash-lite"]. A failure after the reply started streaming isn't
    retried, so the shopper never sees two replies."""
    research_model: str = "gemini-3.8-flash"
    """Gemini model for grounded review and sizing research."""
    agent_max_requests: int = Field(default=8, gt=0)
    """Model requests allowed per turn, bounding tool-call loops."""
    agent_max_tool_calls: int = Field(default=12, gt=0)
    """Tool calls allowed per turn."""
    agent_max_total_tokens: int = Field(default=200_000, gt=0)
    """Input plus output tokens allowed per turn, across every model request; caps a turn's cost."""
    turn_timeout_seconds: float = Field(default=60.0, gt=0)
    """Deadline for a whole turn (every model request and tool call); then an `error` is sent."""

    ucp_agent_profile_url: str = "https://api.agentsku.dev/.well-known/ucp"
    """This agent's public UCP profile; stores fetch it, so it must be reachable."""
    ucp_signing_key_pem: SecretStr | None = None
    """EC P-256 or Ed25519 private key (PEM) for RFC 9421 request signatures. Stores built on
    agentsku-ucp reject unsigned agents; its public key is published in this agent's profile."""
    ucp_signing_kid: str = "asku-1"
    ucp_timeout_seconds: float = Field(default=8.0, gt=0)
    buyer_country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    """UCP buyer context country sent with searches, e.g. GE."""

    widget_dir: Path | None = None
    """Built widget files (loader.js, widget.[hash].js) to serve at /widget/. Set in the image."""

    cors_max_age: int = 600
    sse_heartbeat_seconds: float = Field(default=15.0, gt=0)
    """Idle seconds before an SSE keep-alive comment is sent during a chat turn."""
    trusted_proxy_hops: int = Field(default=1, ge=0)
    """Reverse proxies (Nginx) in front of the API; the client IP is read from X-Forwarded-For."""

    environment: str = "development"
    """Deployment name reported with traces and errors, e.g. production or staging."""
    tracing: bool = False
    """Export OpenTelemetry traces (agent runs, model requests, tool calls, UCP calls, HTTP and
    Redis). The exporter is configured by the standard OTEL_EXPORTER_OTLP_* variables."""
    trace_content: bool = False
    """Include prompts, replies and tool arguments and results in traces. Off in production:
    shopper messages are personal data."""
    sentry_dsn: SecretStr | None = None
    admin_token: SecretStr | None = None
    """Bearer token for the internal endpoints (reply feedback); unset turns them off (404)."""
    """Sentry DSN for error reports. Request bodies, prompts, replies and stack variables are
    never collected."""

    @property
    def gemini_configured(self) -> bool:
        """True when Gemini can be called, through Vertex AI or an API key."""
        return bool(self.gcp_project or self.gemini_api_key)

    @field_validator("plugins", "agent_fallback_models", mode="before")
    @classmethod
    def _comma_separated(cls, value: object) -> object:
        """Accept `ASKU_PLUGINS=acme,loyalty` (and other lists) comma-separated as well."""
        if isinstance(value, str):
            return [name.strip() for name in value.split(",") if name.strip()]
        return value

    @field_validator(
        "gemini_api_key",
        "gcp_project",
        "ucp_signing_key_pem",
        "buyer_country",
        "sentry_dsn",
        "admin_token",
        mode="before",
    )
    @classmethod
    def _blank_is_unset(cls, value: object) -> object:
        """Treat empty or blank values (e.g. `VAR=` in compose) as not configured."""
        return None if isinstance(value, str) and not value.strip() else value


@cache
def get_settings() -> Settings:
    """Settings, loaded once."""
    return Settings()
