"""search_connected_stores: live search across vetted UCP stores, only with the shopper's consent."""

import asyncio
import logging
from typing import Any

from pydantic import BaseModel, Field

from ..domain.models import CatalogQuery, Product
from ..ports import ToolSpec
from ..schemas import ProductCard, ProductCardsEvent
from .catalog import policies_brief, product_brief, run_search
from .context import TurnContext
from .registry import Tool

log = logging.getLogger(__name__)


class SearchConnectedArgs(BaseModel):
    """Arguments of search_connected_stores."""

    shopper_confirmed: bool = Field(
        description="True only if the shopper's latest message agreed to the search."
    )
    size: str | None = Field(default=None, description="Size the shopper needs, if any.")


class SearchConnectedStores(Tool):
    """Parallel UCP search across the tenant's connected stores, each under its own timeout."""

    name = "search_connected_stores"

    def __init__(self, per_store_timeout: float = 3.5, per_store_limit: int = 3) -> None:
        """Give each store `per_store_timeout` seconds and keep its best `per_store_limit` hits."""
        self._timeout = per_store_timeout
        self._limit = per_store_limit

    def applies(self, ctx: TurnContext) -> bool:
        """Only in the turn right after the shopper was asked, and only with stores configured."""
        return ctx.consent_query is not None and bool(ctx.merchant.connected_stores)

    def bind(self, ctx: TurnContext) -> ToolSpec:
        """Bind to `ctx`."""
        query_text = ctx.consent_query or ""

        async def handler(args: BaseModel) -> dict[str, Any]:
            assert isinstance(args, SearchConnectedArgs)  # noqa: S101
            if not args.shopper_confirmed:
                return {"searched": False}
            query = CatalogQuery(query=query_text, size=args.size, limit=self._limit)
            found = await asyncio.gather(
                *(self._one(ctx, store, query) for store in ctx.merchant.connected_stores)
            )
            products = [p for batch in found if batch for p in batch]
            if products:
                ctx.emit(ProductCardsEvent(items=[ProductCard.from_product(p) for p in products]))
            return {
                "searched": True,
                "query": query_text,
                "stores_searched": len(ctx.merchant.connected_stores),
                "stores_answered": sum(1 for batch in found if batch is not None),
                "products": [product_brief(p) for p in products],
                **({"store_policies": terms} if (terms := policies_brief(products)) else {}),
            }

        return ToolSpec(
            name=self.name,
            description="Search connected partner stores live for what this store lacks. Call"
            " only after the shopper agreed.",
            args_model=SearchConnectedArgs,
            handler=handler,
            status_label="Checking connected UCP stores...",
            timeout_seconds=self._timeout + 2,
            instructions="You asked the shopper whether to search connected stores. If their"
            " reply agrees, call search_connected_stores with shopper_confirmed=true; if not, do"
            " not call it.",
        )

    async def _one(self, ctx: TurnContext, store: str, query: CatalogQuery) -> list[Product] | None:
        """Hits from one store, or None when it is slow or fails, so one bad store never fails
        the whole search.
        """
        try:
            async with asyncio.timeout(self._timeout):
                return (await run_search(ctx, store, query)).products
        except Exception as exc:  # noqa: BLE001
            log.warning("connected store %s failed: %s", store, exc)
            return None
