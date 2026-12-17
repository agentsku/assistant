"""TenantDirectory from a JSON file. v1 has no database: tenants are configuration, versioned and
deployed with the service, until the v2 merchant dashboard moves them to PostgreSQL.
"""

import json
from collections.abc import Iterable
from pathlib import Path

from pydantic import TypeAdapter

from ..domain.models import MerchantConfig

_TENANTS = TypeAdapter(list[MerchantConfig])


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
    def from_file(cls, path: Path) -> StaticTenantDirectory:
        """Tenants from a JSON array of MerchantConfig objects."""
        return cls(_TENANTS.validate_python(json.loads(path.read_text(encoding="utf-8"))))

    async def get(self, publishable_key: str) -> MerchantConfig | None:
        """The tenant, or None."""
        return self._by_key.get(publishable_key)
