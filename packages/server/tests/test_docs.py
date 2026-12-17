"""The README's Configuration section documents every setting and agent-file key."""

from pathlib import Path

from pydantic import BaseModel

from agentsku_assistant.domain.models import MerchantConfig
from agentsku_assistant.settings import Settings

README = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8")
CONFIGURATION = README[README.index("## Configuration") : README.index("## Checks")]


def keys(model: type[BaseModel], prefix: str = "") -> list[str]:
    """Dotted agent-file keys, descending into nested settings models (not per-tool maps)."""
    found: list[str] = []
    for name, field in model.model_fields.items():
        annotation = field.annotation
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            found.extend(keys(annotation, f"{prefix}{name}."))
        else:
            found.append(f"{prefix}{name}")
    return found


def test_every_environment_variable_is_documented() -> None:
    missing = [
        f"ASKU_{name.upper()}"
        for name in Settings.model_fields
        if f"`ASKU_{name.upper()}`" not in CONFIGURATION
    ]
    assert not missing, f"undocumented settings: {missing}"


def test_every_agent_key_is_documented() -> None:
    documented = {"support": ("support.label", "support.url"), "tools": ("tools.<name>.",)}
    missing = [
        key
        for key in keys(MerchantConfig)
        if not any(f"`{doc}" in CONFIGURATION for doc in documented.get(key, (f"{key}`",)))
    ]
    assert not missing, f"undocumented agent keys: {missing}"
