"""ask_store: questions the store answers itself, over UCP Ask."""

from typing import Any

from pydantic import BaseModel, Field

from ..domain.models import Capability
from ..ports import ToolSpec
from .context import TurnContext
from .registry import Requires, Tool


class AskStoreArgs(BaseModel):
    """Arguments of ask_store."""

    question: str = Field(min_length=1, max_length=500, description="The shopper's question.")
    product_id: str | None = Field(
        default=None, max_length=512, description="The product the question is about, if any."
    )


class AskStore(Tool):
    """ask_store: the store's own answer to a question about it, its products or services."""

    name = "ask_store"
    requires = Requires(capabilities=frozenset({Capability.ASK}), ports=frozenset({"ask"}))

    def bind(self, ctx: TurnContext) -> ToolSpec:
        """Bind to `ctx`."""
        ask = ctx.ports.ask
        assert ask is not None  # noqa: S101
        store = ctx.merchant.store_domain

        async def handler(args: BaseModel) -> dict[str, Any]:
            assert isinstance(args, AskStoreArgs)  # noqa: S101
            answer = await ask.ask(
                store,
                args.question,
                product_id=args.product_id,
                conversation_id=ctx.thread.store_conversations.get(store),
                buyer=ctx.buyer,
            )
            if answer.conversation_id:
                ctx.thread.store_conversations[store] = answer.conversation_id
            return {"store_answer": answer.text}

        return ToolSpec(
            name=self.name,
            description="Ask the store itself a question about the store, its products or its"
            " services that the other tools don't answer. Read-only.",
            args_model=AskStoreArgs,
            handler=handler,
            status_label="Asking the store...",
            instructions="For questions only the store can answer (details of its products,"
            " services, how it does things), call ask_store and answer from what it returns;"
            " pass product_id when the question is about one product.",
        )
