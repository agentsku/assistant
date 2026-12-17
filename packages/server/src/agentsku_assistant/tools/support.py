"""Support tools: get_support_answer from the merchant's own policies, and request_human."""

from typing import Any

from pydantic import BaseModel, Field

from ..domain.policies import rank_policy_passages, safe_https_url
from ..ports import ToolSpec
from ..schemas import SupportEscalationEvent
from .context import TurnContext
from .registry import Requires, Tool


def _escalate(ctx: TurnContext) -> bool:
    """Emit the human-support button; False when the tenant has no safe support URL."""
    support = ctx.merchant.support
    url = safe_https_url(str(support.url)) if support else None
    if support is None or url is None:
        return False
    ctx.emit(SupportEscalationEvent(label=support.label, url=url))
    return True


class SupportArgs(BaseModel):
    """Arguments of get_support_answer."""

    question: str = Field(min_length=1, max_length=500)


class GetSupportAnswer(Tool):
    """get_support_answer: passages from llms.txt and policy pages relevant to the question."""

    name = "get_support_answer"
    requires = Requires(ports=frozenset({"support"}))

    def bind(self, ctx: TurnContext) -> ToolSpec:
        """Bind to `ctx`."""
        support = ctx.ports.support
        assert support is not None  # noqa: S101

        async def handler(args: BaseModel) -> dict[str, Any]:
            assert isinstance(args, SupportArgs)  # noqa: S101
            docs = await support.documents(ctx.merchant)
            passages = rank_policy_passages(docs, args.question)
            escalation = _escalate(ctx)
            return {
                "passages": [{"title": p.title, "url": p.url, "text": p.text} for p in passages],
                "human_support_offered": escalation,
                "note": "" if passages else "No policy text covers this; offer human support.",
            }

        return ToolSpec(
            name=self.name,
            description="Find the store's own policy text on shipping, returns, customs,"
            " payment, sizing policy or orders.",
            args_model=SupportArgs,
            handler=handler,
            status_label="Checking store policies...",
            instructions="For shipping, returns, customs, payment, order or policy questions,"
            " call get_support_answer and answer only from the passages it returns, citing them.",
            cites_sources=True,
        )


class RequestHumanArgs(BaseModel):
    """Arguments of request_human."""

    reason: str = Field(default="", max_length=200)


class RequestHuman(Tool):
    """request_human: show the merchant's human-support button."""

    name = "request_human"

    def applies(self, ctx: TurnContext) -> bool:
        """When the tenant configured a support contact."""
        return ctx.merchant.support is not None

    def bind(self, ctx: TurnContext) -> ToolSpec:
        """Bind to `ctx`."""

        async def handler(args: BaseModel) -> dict[str, Any]:
            return {"button_shown": _escalate(ctx)}

        return ToolSpec(
            name=self.name,
            description="Show the shopper a button to contact a human at the store.",
            args_model=RequestHumanArgs,
            handler=handler,
            instructions="If the shopper is frustrated, asks for a person, or you cannot help,"
            " call request_human: it shows a button to contact the store's team.",
        )
