"""AskPort over UCP Ask (`dev.ucp.common.ask`): questions a store answers itself."""

from typing import Any

from ucp.client import UCPClient
from ucp.core.errors import UCPError

from ..domain.models import BuyerContext, StoreAnswer
from ..domain.policies import without_links
from ..ports import PortError

ANSWER_MAX_CHARS = 2_000
"""The longest store answer the model is given."""


def to_answer(document: dict[str, Any]) -> StoreAnswer:
    """The store's answer in an Ask response: its plain text, links replaced (links go to the
    shopper in cards, never to the model), and the conversation id to continue it."""
    answer = document.get("answer")
    text = answer.get("plain") if isinstance(answer, dict) else None
    if not isinstance(text, str) or not text.strip():
        raise PortError("the store returned no answer", retryable=False)
    conversation = document.get("conversation")
    conversation_id = conversation.get("id") if isinstance(conversation, dict) else None
    return StoreAnswer(
        text=without_links(text)[:ANSWER_MAX_CHARS],
        conversation_id=conversation_id if isinstance(conversation_id, str) else None,
    )


class UCPAskAdapter:
    """AskPort for stores that negotiated Ask."""

    def __init__(self, client: UCPClient) -> None:
        """Ask stores through `client`."""
        self._client = client

    async def ask(
        self,
        store: str,
        question: str,
        *,
        product_id: str | None = None,
        conversation_id: str | None = None,
        buyer: BuyerContext | None = None,
    ) -> StoreAnswer:
        """The store's answer, grounded in `product_id` and continuing `conversation_id`."""
        request: dict[str, Any] = {}
        if product_id:
            request["ids"] = [product_id]
        if conversation_id:
            request["conversation"] = {"id": conversation_id}
        context = {
            key: value
            for key, value in (
                ("language", buyer.language if buyer else None),
                ("address_country", buyer.country if buyer else None),
            )
            if value
        }
        if context:
            request["context"] = context
        try:
            session = await self._client.connect(store)
            response = await session.business.ask(question, **request)
        except UCPError as exc:
            raise PortError(f"{store} ask failed: {exc}") from exc
        return to_answer(response.data)
