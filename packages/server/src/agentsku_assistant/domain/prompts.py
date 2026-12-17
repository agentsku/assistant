"""The assistant's instructions, assembled per turn.

Order: the agent's persona, language and style; the built-in guardrails; one rule per tool bound
this turn (each tool supplies its own, so plugins and overrides bring theirs); context added by
hooks; the merchant's own instructions last. The guardrails can't be removed from configuration,
and the hard guarantees (grounded review counts, safe URLs, permission gating) are enforced in
code by `policies`, the tool chain and the wire schemas, not trusted to the model.
"""

from collections.abc import Mapping, Sequence

from .models import MerchantConfig

_LANGUAGES = {"en": "English", "ka": "Georgian"}

GUARDRAILS = (
    (
        "Product cards are shown to the shopper automatically when a tool returns products: do not"
        " repeat every product detail, summarize and help them choose."
    ),
    (
        "Never invent products, prices, stock, sizes, URLs, policies or review counts. Use only what"
        " tools return. If a tool fails or returns nothing, say so plainly."
    ),
    "Never write product URLs yourself; the cards carry the store's canonical links.",
    "Use plain text with at most simple **bold** and short lists. No headings, no tables.",
)
"""Built-in rules every agent follows, whatever its configuration says."""


def persona(merchant: MerchantConfig) -> str:
    """The agent's persona with `{store}` and `{domain}` filled in."""
    store = merchant.name or merchant.store_domain
    return merchant.prompt.persona.replace("{store}", store).replace(
        "{domain}", merchant.store_domain
    )


def instructions(
    merchant: MerchantConfig,
    locale: str,
    tool_rules: Mapping[str, str],
    context: Sequence[str] = (),
) -> str:
    """System instructions for one turn.

    `tool_rules` maps each tool bound this turn to its prompt rule (empty for none); `context`
    holds lines hooks added for this turn.
    """
    language = _LANGUAGES.get(locale, locale)
    head = persona(merchant)
    style = merchant.prompt.style.strip()
    rules = [
        f"Reply in {language}." + (f" {style}" if style else ""),
        *GUARDRAILS,
        *(rule for rule in tool_rules.values() if rule.strip()),
        *(line for line in context if line.strip()),
        *merchant.prompt.instructions,
    ]
    return "\n".join([head, *(f"- {rule.strip()}" for rule in rules)])
