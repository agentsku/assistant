"""Agents as YAML files: merged over `_defaults.yaml` and `extends` bases, strictly validated."""

from pathlib import Path

import pytest

from agentsku_assistant.adapters.tenants import (
    AgentConfigError,
    AgentFiles,
    StaticTenantDirectory,
    load_agents,
)
from agentsku_assistant.domain.merge import deep_merge
from agentsku_assistant.settings import Settings

AGENT = """
publishable_key: pk_test_{name}
store_domain: {name}.example
allowed_origins: [https://{name}.example]
"""


def write(directory: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        (directory / name).write_text(text, encoding="utf-8")
    return directory


def test_deep_merge_merges_maps_and_replaces_lists() -> None:
    base = {"a": {"x": 1, "y": [1, 2]}, "b": 1}
    assert deep_merge(base, {"a": {"y": [3]}, "c": 2}) == {"a": {"x": 1, "y": [3]}, "b": 1, "c": 2}
    assert base["a"]["y"] == [1, 2]


def test_agents_merge_over_defaults_and_bases(tmp_path: Path) -> None:
    write(
        tmp_path,
        {
            "_defaults.yaml": """
rate_limit_per_minute: 20
prompt: {style: Be brief.}
widget:
  appearance: {mode: light}
  content: {starter_prompts: [Find sneakers, Track my order]}
""",
            "_partner.yaml": "connected_stores: [partner.example]\nprompt: {instructions: [Be kind.]}",
            "acme.yaml": AGENT.format(name="acme")
            + """
extends: _partner
prompt: {persona: "You are Ace at {store}."}
widget:
  appearance: {position: bottom-left}
  content: {starter_prompts: [Show me deals]}
tools:
  research_reviews: {enabled: false}
""",
            "plain.yml": AGENT.format(name="plain"),
            "notes.txt": "ignored",
        },
    )
    acme, plain = load_agents(tmp_path)
    assert acme.publishable_key == "pk_test_acme"
    assert acme.rate_limit_per_minute == 20
    assert acme.connected_stores == ("partner.example",)
    assert acme.prompt.persona == "You are Ace at {store}."
    assert acme.prompt.style == "Be brief."
    assert acme.prompt.instructions == ("Be kind.",)
    assert acme.widget.appearance.mode == "light"
    assert acme.widget.appearance.position == "bottom-left"
    assert acme.widget.content.starter_prompts == ("Show me deals",)
    assert acme.tool("research_reviews").enabled is False
    assert acme.tool("search_catalog").enabled is None
    assert plain.connected_stores == ()
    assert plain.widget.content.starter_prompts == ("Find sneakers", "Track my order")


@pytest.mark.parametrize(
    ("files", "message"),
    [
        ({"a.yaml": AGENT.format(name="a") + "promt: {}"}, r"(?s)a: .*promt"),
        ({"a.yaml": AGENT.format(name="a") + "extends: _nope"}, "a: no agent file '_nope'"),
        (
            {"_x.yaml": "extends: _y", "_y.yaml": "extends: _x", "a.yaml": "extends: _x"},
            "extends cycle: a -> _x -> _y -> _x",
        ),
        ({"a.yaml": "- not a mapping"}, "a.yaml: expected a mapping"),
        ({"a.yaml": "key: [unclosed"}, "a.yaml: invalid YAML"),
        ({"a.yaml": "x: 1", "a.yml": "x: 2"}, "defined twice"),
    ],
)
def test_bad_agent_files_fail_with_the_file_name(
    tmp_path: Path, files: dict[str, str], message: str
) -> None:
    with pytest.raises(AgentConfigError, match=message):
        load_agents(write(tmp_path, files))


def test_bases_are_not_agents(tmp_path: Path) -> None:
    files = AgentFiles(write(tmp_path, {"_defaults.yaml": "", "_base.yaml": "", "a.yaml": ""}))
    assert files.agent_names == ["a"]


def test_agents_path_must_be_a_directory(tmp_path: Path) -> None:
    (tmp_path / "tenants.json").write_text("[]")
    for path in (tmp_path / "tenants.json", tmp_path / "missing"):
        with pytest.raises(AgentConfigError, match="is not a directory"):
            load_agents(path)


def test_duplicate_keys_across_files_are_rejected(tmp_path: Path) -> None:
    write(tmp_path, {"a.yaml": AGENT.format(name="a"), "b.yaml": AGENT.format(name="a")})
    with pytest.raises(ValueError, match="duplicate publishable key"):
        StaticTenantDirectory.from_directory(tmp_path)


def test_shipped_example_agents_are_valid() -> None:
    root = Path(__file__).parents[1]
    agents = load_agents(root / "agents.example")
    assert agents
    assert all(a.publishable_key.startswith("pk_test_") for a in agents)


def test_settings_paths_and_plugins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ASKU_AGENTS_PATH", "/config/agents")
    monkeypatch.setenv("ASKU_PLUGINS", "acme, loyalty")
    settings = Settings(_env_file=None)
    assert settings.agents_path == Path("/config/agents")
    assert settings.plugins == ["acme", "loyalty"]
    assert Settings(_env_file=None, agents_path=Path("x")).agents_path == Path("x")
