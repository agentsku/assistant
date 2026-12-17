"""TenantDirectory from a directory of YAML agent files. v1 has no database: agents are configuration,
versioned and deployed with the service, until the v2 merchant dashboard moves them to
PostgreSQL.

The usual layout is a directory of YAML files, one agent per file:

    agents/
      _defaults.yaml     # shared base, merged under every agent
      acme.yaml          # one agent = one publishable key
      _partner-base.yaml # files starting with "_" are bases, never agents themselves

An agent file may name a base with `extends: <file stem>`; bases may extend other bases, and
`_defaults` is the implied root. Maps merge deeply, everything else (lists included) replaces
what the base set, and the merged result is validated as a `MerchantConfig`, rejecting unknown
keys.
"""

from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from ..domain.merge import deep_merge
from ..domain.models import MerchantConfig

DEFAULTS = "_defaults"
_SUFFIXES = (".yaml", ".yml")


class AgentConfigError(ValueError):
    """An agent configuration file is missing, unreadable or invalid."""


def _read_yaml(path: Path) -> dict[str, Any]:
    """The mapping in YAML file `path` (empty for an empty file)."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise AgentConfigError(f"{path.name}: invalid YAML: {exc}") from exc
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise AgentConfigError(f"{path.name}: expected a mapping at the top level")
    return data


class AgentFiles:
    """The YAML files of an agents directory, resolved into merged agent configs."""

    def __init__(self, directory: Path) -> None:
        """Read every `*.yaml` / `*.yml` file in `directory`."""
        if not directory.is_dir():
            raise AgentConfigError(f"{directory} is not a directory")
        self._raw: dict[str, dict[str, Any]] = {}
        for path in sorted(directory.iterdir()):
            if path.suffix in _SUFFIXES and path.is_file():
                if path.stem in self._raw:
                    raise AgentConfigError(f"{path.stem} is defined twice (.yaml and .yml)")
                self._raw[path.stem] = _read_yaml(path)

    @property
    def agent_names(self) -> list[str]:
        """Stems of the files that define agents (those not starting with "_")."""
        return [name for name in self._raw if not name.startswith("_")]

    def resolve(self, name: str, seen: tuple[str, ...] = ()) -> dict[str, Any]:
        """Agent `name` merged over its `extends` chain, without `extends`; `seen` holds the files
        already on the chain, to detect cycles."""
        if name in seen:
            raise AgentConfigError(f"extends cycle: {' -> '.join([*seen, name])}")
        if name not in self._raw:
            if name == DEFAULTS:
                return {}
            raise AgentConfigError(f"{seen[-1] if seen else name}: no agent file {name!r}")
        own = dict(self._raw[name])
        parent = own.pop("extends", None if name == DEFAULTS else DEFAULTS)
        if parent is not None and not isinstance(parent, str):
            raise AgentConfigError(f"{name}: extends must be a file name")
        base = self.resolve(parent, (*seen, name)) if parent else {}
        return deep_merge(base, own)

    def configs(self) -> list[MerchantConfig]:
        """Every agent, merged and validated."""
        configs: list[MerchantConfig] = []
        for name in self.agent_names:
            try:
                configs.append(MerchantConfig.model_validate(self.resolve(name)))
            except ValidationError as exc:
                raise AgentConfigError(f"{name}: {exc}") from exc
        return configs


def load_agents(directory: Path) -> list[MerchantConfig]:
    """Every agent in `directory`, merged and validated."""
    return AgentFiles(directory).configs()


class StaticTenantDirectory:
    """Tenants held in memory, by publishable key."""

    def __init__(self, tenants: Iterable[MerchantConfig]) -> None:
        """Serve `tenants`; publishable keys must be unique."""
        self._by_key: dict[str, MerchantConfig] = {}
        for tenant in tenants:
            if tenant.publishable_key in self._by_key:
                raise ValueError(f"duplicate publishable key {tenant.publishable_key}")
            self._by_key[tenant.publishable_key] = tenant

    @classmethod
    def from_directory(cls, directory: Path) -> StaticTenantDirectory:
        """Tenants from a directory of YAML agent files (see `load_agents`)."""
        return cls(load_agents(directory))

    def __len__(self) -> int:
        """The number of tenants."""
        return len(self._by_key)

    async def get(self, publishable_key: str) -> MerchantConfig | None:
        """The tenant, or None."""
        return self._by_key.get(publishable_key)
