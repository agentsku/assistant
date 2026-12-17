"""The assistant's instructions. Behavioral rules live here as text; the hard guarantees (grounded
review counts, safe URLs, permission gating) are enforced in code by `policies`, not trusted to
the model.
"""

from .models import MerchantConfig

_LANGUAGES = {"en": "English", "ka": "Georgian"}


def instructions(merchant: MerchantConfig, locale: str, tool_names: frozenset[str]) -> str:
    """System instructions for one turn with the tools bound for it."""
    store = merchant.name or merchant.store_domain
    language = _LANGUAGES.get(locale, locale)
    rules = [
        f"You are the shopping and support assistant for {store} ({merchant.store_domain}).",
        f"Reply in {language}. Keep replies short: two to four sentences unless asked for more.",
        "Product cards are shown to the shopper automatically when a tool returns products: do"
        " not repeat every product detail, summarize and help them choose.",
        "Never invent products, prices, stock, sizes, URLs, policies or review counts. Use only"
        " what tools return. If a tool fails or returns nothing, say so plainly.",
        "Never write product URLs yourself; the cards carry the store's canonical links.",
        "Use plain text with at most simple **bold** and short lists. No headings, no tables.",
    ]
    if "search_catalog" in tool_names:
        rules.append(
            "Use search_catalog for any product request. Map the shopper's words to filters"
            " (brand, size, max price in minor units with currency) and keep `query` short."
        )
    if "lookup_product" in tool_names:
        rules.append(
            "Use lookup_product for questions about one product already shown (stock in a"
            " size, variants, price); pass its id exactly as given."
        )
    if "research_reviews" in tool_names:
        rules.append(
            "Call research_reviews only when the shopper asks about reviews, quality, durability"
            " or overall opinion. Quote a review count only if the tool returned one."
        )
    if "research_model_sizing" in tool_names:
        rules.append(
            "Call research_model_sizing when the shopper asks how a specific model fits or which"
            " size to choose; include constraints like wide feet or EU/US conversion."
        )
    if merchant.connected_stores:
        rules.append(
            "When search_catalog says connected stores may be searched, ask the shopper whether"
            " you may search connected partner stores live. Never search them unasked."
        )
    if "search_connected_stores" in tool_names:
        rules.append(
            "You asked the shopper whether to search connected stores. If their reply agrees,"
            " call search_connected_stores with shopper_confirmed=true; if not, do not call it."
        )
    if "get_support_answer" in tool_names:
        rules.append(
            "For shipping, returns, customs, payment, order or policy questions, call"
            " get_support_answer and answer only from the passages it returns, citing them."
        )
    if merchant.support is not None:
        rules.append(
            "If the shopper is frustrated, asks for a person, or you cannot help, say that a"
            " human can help; a contact button is shown with your reply."
        )
    return "\n".join(f"- {rule}" for rule in rules)
