"""Quick replies: what the shopper might say next, chosen from what the turn did.

They are codes, not text: the widget shows each in the shopper's language and sends that text
when tapped, so no model output ever becomes a button.
"""

from collections.abc import Collection
from typing import Literal

type Suggestion = Literal["show_more", "fit", "reviews", "human"]

MAX_SUGGESTIONS = 3


def suggestions(
    *, showed_products: bool, more_results: bool, tools: Collection[str], failed: bool
) -> list[Suggestion]:
    """The quick replies after a turn, most useful first, at most MAX_SUGGESTIONS.

    After a failure, only a person, when the store offers one; after products, more of them and
    the questions buyers ask most (fit and reviews), when the tools to answer them are offered.
    """
    if failed:
        return ["human"] if "request_human" in tools else []
    out: list[Suggestion] = []
    if more_results and "show_more" in tools:
        out.append("show_more")
    if showed_products:
        if "research_model_sizing" in tools:
            out.append("fit")
        if "research_reviews" in tools:
            out.append("reviews")
    return out[:MAX_SUGGESTIONS]
