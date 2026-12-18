"""What a store supports over UCP."""

from pydantic import BaseModel, Field

from .base import UCP_VERSION


class Capability:
    """UCP capability names the built-in tools and checkout strategies bind to. Plugins may bind
    to any other capability or extension name a store's profile advertises.
    """

    CATALOG = "dev.ucp.shopping.catalog"
    CHECKOUT = "dev.ucp.shopping.checkout"
    CART = "dev.ucp.shopping.cart"
    ASK = "dev.ucp.common.ask"


class StoreCapabilities(BaseModel, frozen=True, extra="forbid"):
    """The capabilities (and extensions) negotiated with a store's `/.well-known/ucp` profile,
    by name, with the version both sides agreed on. Empty when discovery failed.
    """

    versions: dict[str, str] = Field(default_factory=dict)

    @classmethod
    def of(cls, *names: str, version: str = UCP_VERSION) -> StoreCapabilities:
        """Capabilities `names`, all at `version`."""
        return cls(versions=dict.fromkeys(names, version))

    def supports(self, *names: str) -> bool:
        """True when every capability in `names` was negotiated."""
        return all(name in self.versions for name in names)

    def version(self, name: str) -> str | None:
        """The negotiated version of `name`, or None when the store doesn't offer it."""
        return self.versions.get(name)
