"""manage_cart: the shopper's cart at a store that serves UCP carts."""

from typing import Any, Literal

from pydantic import BaseModel, Field

from ..domain.models import Capability, Cart
from ..ports import ToolSpec
from ..schemas import CartEvent
from .context import TurnContext
from .registry import Requires, Tool


class ManageCartArgs(BaseModel):
    """Arguments of manage_cart."""

    action: Literal["view", "add", "set"] = Field(
        default="view",
        description="view the cart; add quantity of a variant; set a variant's quantity (0 removes).",
    )
    variant_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=512,
        description="The variant to add or set: the size variant the shopper chose.",
    )
    quantity: int = Field(default=1, ge=0, le=20)


def cart_brief(cart: Cart) -> dict[str, Any]:
    """The cart as the model reads it, without its link."""
    return {
        "lines": [
            {
                "variant_id": line.variant_id,
                "title": line.title,
                "quantity": line.quantity,
                "unit_price_minor": line.unit_price_minor,
            }
            for line in cart.lines
        ],
        "total_minor": cart.total_minor,
        "currency": cart.currency,
        "checkout_button_shown": cart.continue_url is not None,
    }


class ManageCart(Tool):
    """manage_cart: view the shopper's cart, add to it or change it, shown as a cart card."""

    name = "manage_cart"
    requires = Requires(capabilities=frozenset({Capability.CART}), ports=frozenset({"cart"}))

    def bind(self, ctx: TurnContext) -> ToolSpec:
        """Bind to `ctx`."""
        carts = ctx.ports.cart
        assert carts is not None  # noqa: S101
        store, tenant, thread = (
            ctx.merchant.store_domain,
            ctx.merchant.publishable_key,
            ctx.thread.id,
        )

        async def handler(args: BaseModel) -> dict[str, Any]:
            assert isinstance(args, ManageCartArgs)  # noqa: S101
            if args.action == "view":
                cart = await carts.view(store, tenant, thread)
            elif args.variant_id is None:
                return {"error": "Pass the variant_id of the product size to add or change."}
            else:
                quantity = args.quantity
                if args.action == "add":
                    if quantity < 1:
                        return {"error": "Add at least 1."}
                    current = await carts.view(store, tenant, thread)
                    quantity += next(
                        (
                            line.quantity
                            for line in (current.lines if current else ())
                            if line.variant_id == args.variant_id
                        ),
                        0,
                    )
                cart = await carts.set_quantity(store, tenant, thread, args.variant_id, quantity)
            if cart is None:
                return {"lines": [], "note": "The cart is empty."}
            ctx.emit(CartEvent.from_cart(cart))
            return cart_brief(cart)

        return ToolSpec(
            name=self.name,
            description="View the shopper's cart at this store, add a product variant to it or"
            " change a variant's quantity (0 removes it). The cart is shown with a checkout button.",
            args_model=ManageCartArgs,
            handler=handler,
            status_label="Updating your cart...",
            instructions="When the shopper wants to add something to the cart, change it or see"
            " it, call manage_cart with the variant id of the size they chose (from the product"
            " results); ask for the size first if they haven't chosen one.",
        )
