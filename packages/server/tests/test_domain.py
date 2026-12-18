from agentsku_assistant.domain import keys
from agentsku_assistant.domain.models import (
    GroundedSnippet,
    PolicyDocument,
    ReviewSummary,
    Source,
    Thread,
    Turn,
)
from agentsku_assistant.domain.policies import (
    detect_locale,
    enforce_grounding,
    rank_policy_passages,
    review_count_is_grounded,
    safe_https_url,
    same_site,
)
from agentsku_assistant.domain.prompts import GUARDRAILS, instructions
from agentsku_assistant.schemas import ProductCard, ProductCardsEvent, encode_sse
from agentsku_assistant.testing import merchant, product

SRC = Source(title="RunRepeat", url="https://runrepeat.com/x")


def snip(text: str, source: Source = SRC) -> GroundedSnippet:
    return GroundedSnippet(text=text, source=source)


def test_safe_https_url_rejects_unsafe_schemes() -> None:
    assert safe_https_url("https://shop.example/p/1") == "https://shop.example/p/1"
    for bad in (
        "javascript:alert(1)",
        "data:text/html,<b>x</b>",
        "http://shop.example/",
        "//shop.example/x",
        "https://user:pw@shop.example/",
        "https:///nohost",
        None,
        42,
    ):
        assert safe_https_url(bad) is None


def test_same_site_accepts_subdomains_only() -> None:
    assert same_site("https://www.shop.example/a", "shop.example")
    assert same_site("https://shop.example/a", "www.shop.example")
    assert not same_site("https://evilshop.example/a", "shop.example")


def test_review_count_must_appear_verbatim_in_a_snippet() -> None:
    assert review_count_is_grounded("~420 reviews on RunRepeat", [snip("about 420 reviews")])
    assert review_count_is_grounded("1,200 reviews", [snip("over 1200 ratings")])
    assert not review_count_is_grounded("500 reviews", [snip("about 420 reviews")])
    assert not review_count_is_grounded("many reviews", [snip("420")])
    assert not review_count_is_grounded(None, [snip("420")])


def test_enforce_grounding_drops_invented_counts_and_sources() -> None:
    summary = ReviewSummary(
        brand="NB",
        model="530",
        sentiment="positive",
        review_count_text="9,999 reviews",
        sources=(SRC, Source(title="Invented", url="https://nowhere.example")),
    )
    out = enforce_grounding(summary, [snip("420 reviews")])
    assert out.review_count_text is None
    assert out.sources == (SRC,)


def test_enforce_grounding_falls_back_to_cited_sources() -> None:
    summary = ReviewSummary(brand="NB", model="530", sentiment="mixed")
    assert enforce_grounding(summary, [snip("a"), snip("b")]).sources == (SRC,)


def test_detect_locale() -> None:
    assert detect_locale("გამარჯობა, მინდა ბოტასები", None, "en") == "ka"
    assert detect_locale("hello", "auto", "en") == "en"
    assert detect_locale("hello", "ka", "en") == "ka"


def test_rank_policy_passages_prefers_overlap() -> None:
    docs = [
        PolicyDocument(title="Returns", url="https://s/r", text="Returns within 14 days."),
        PolicyDocument(title="Shipping", url="https://s/s", text="Shipping to Georgia: 7 days."),
    ]
    top = rank_policy_passages(docs, "how long is shipping to georgia?")
    assert top[0].title == "Shipping"
    assert rank_policy_passages(docs, "zzz") == []


def test_thread_window() -> None:
    thread = Thread(
        id="t", tenant="pk", turns=[Turn(role="user", content=str(i)) for i in range(5)]
    )
    assert [t.content for t in thread.window(2)] == ["3", "4"]
    assert thread.window(0) == []


def test_keys_are_prefixed_and_normalized() -> None:
    assert (
        keys.research("reviews", "New Balance", "530 v2")
        == "asku:research:reviews:new-balance:530-v2"
    )
    assert keys.ucp_profile("Shop.Example") == "asku:ucp:profile:shop.example"


def test_product_card_uses_cheapest_in_stock_variant_and_discount() -> None:
    card = ProductCard.from_product(product())
    assert card.variant_id == "p1-42"
    assert card.price == 12000
    assert card.discount_pct == 20
    assert card.sizes == ["42", "43"]
    assert [(v.size, v.variant_id) for v in card.size_variants] == [
        ("42", "p1-42"),
        ("43", "p1-43"),
    ]
    assert card.url == "https://shop.example/p/p1"


def test_product_card_strips_unsafe_urls() -> None:
    p = product().model_copy(update={"url": "javascript:alert(1)", "image_url": "http://x/y.png"})
    card = ProductCard.from_product(p)
    assert card.url is None
    assert card.image_url is None


def test_sse_frames_are_camel_case() -> None:
    frame = encode_sse(ProductCardsEvent(items=[ProductCard.from_product(product())])).decode()
    assert frame.startswith("event: product_cards\ndata: ")
    assert '"variantId":"p1-42"' in frame
    assert '"sizeVariants":[{"size":"42","variantId":"p1-42"}' in frame
    assert '"type"' not in frame
    assert frame.endswith("\n\n")


def test_instructions_follow_bound_tools() -> None:
    text = instructions(merchant(), "ka", {"search_catalog": "Use search_catalog for products."})
    assert text.startswith("You are the shopping and support assistant for Shop (shop.example).")
    assert "Georgian" in text
    assert "Use search_catalog for products." in text
    assert "research_reviews" not in text


def test_instructions_put_guardrails_before_agent_rules() -> None:
    tenant = merchant(
        prompt={
            "persona": "You are Scout at {store}, on {domain}.",
            "style": "",
            "instructions": ["Mention free shipping over 200 GEL."],
        }
    )
    text = instructions(tenant, "en", {"a": "Tool rule.", "b": ""}, ["Loyalty tier: gold."])
    lines = text.splitlines()
    assert lines[0] == "You are Scout at Shop, on shop.example."
    assert lines[1] == "- Reply in English."
    assert lines.index("- Tool rule.") > lines.index(f"- {GUARDRAILS[-1]}")
    assert lines[-2:] == ["- Loyalty tier: gold.", "- Mention free shipping over 200 GEL."]
    assert "- " not in lines  # empty tool rules are dropped


def test_agent_config_rejects_unknown_keys() -> None:
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match="persona_typo"):
        merchant(prompt={"persona_typo": "x"})
    with pytest.raises(ValidationError, match="colour"):
        merchant(widget={"appearance": {"colour": "red"}})


def test_widget_settings_are_validated_on_save() -> None:
    import pytest
    from pydantic import ValidationError

    from agentsku_assistant.domain.models import WidgetSettings

    ok = WidgetSettings.model_validate(
        {
            "appearance": {"mode": "light", "accent": "#00A870", "offset_bottom": 90},
            "branding": {"logo_url": "https://shop.example/logo.svg"},
            "content": {
                "starter_prompts": ["Find sneakers"],
                "locales": {"ka": {"greeting": "გამარჯობა!", "starter_prompts": ["სპორტული"]}},
            },
        }
    )
    assert ok.appearance.accent == "#00A870"
    assert ok.content.locales["ka"].starter_prompts == ("სპორტული",)
    for bad in (
        {"appearance": {"accent": "red; x"}},
        {"appearance": {"offset_bottom": 999}},
        {"branding": {"logo_url": "javascript:alert(1)"}},
        {"branding": {"launcher_icon_url": "http://insecure.example/i.png"}},
        {"content": {"greeting": "x" * 161}},
        {"content": {"starter_prompts": ["a", "b", "c", "d", "e"]}},
        {"content": {"locales": {"Georgian": {"greeting": "Hi"}}}},
        {"content": {"locales": {"ka": {"greeting": "x" * 161}}}},
    ):
        with pytest.raises(ValidationError):
            WidgetSettings.model_validate(bad)


def test_agent_text_is_trimmed_and_links_are_https_only() -> None:
    import pytest
    from pydantic import ValidationError

    tenant = merchant(
        prompt={"style": "  Be brief.\n", "instructions": ["Rule one.\n"]},
        widget={"content": {"greeting": " Hi! ", "starter_prompts": [" Find shoes "]}},
        support={"label": " Help ", "url": "https://shop.example/help"},
    )
    assert tenant.prompt.style == "Be brief."
    assert tenant.prompt.instructions == ("Rule one.",)
    assert tenant.widget.content.greeting == "Hi!"
    assert tenant.widget.content.starter_prompts == ("Find shoes",)
    assert tenant.support is not None
    assert (tenant.support.label, tenant.support.url) == ("Help", "https://shop.example/help")
    for bad in (
        {"prompt": {"instructions": ["   "]}},
        {"support": {"url": "http://shop.example/help"}},
        {"support": {"url": "javascript:alert(1)"}},
    ):
        with pytest.raises(ValidationError):
            merchant(**bad)


def test_policy_cache_is_per_set_of_policy_pages() -> None:
    from agentsku_assistant.domain import keys

    a = keys.policy_docs("Shop.example", ["https://shop.example/returns"])
    assert a == keys.policy_docs("shop.example", ("https://shop.example/returns",))
    assert a != keys.policy_docs("shop.example", ["https://shop.example/shipping"])
    assert a != keys.policy_docs("shop.example")


def test_product_extensions_must_be_json() -> None:
    import pytest
    from pydantic import ValidationError

    assert product(extensions={"fit": {"verdict": "runs_small"}}).extensions["fit"]
    with pytest.raises(ValidationError):
        product(extensions={"when": object()})  # ty: ignore[invalid-argument-type]


def test_store_metadata_keeps_namespaced_data_within_the_result_rules() -> None:
    from agentsku_assistant.domain.policies import store_metadata

    raw = {
        "com.scoutelle.deal": {
            "customs_risk": "safe",
            "item_and_air_gel": {"min": 260.5, "max": 280},
            "labels": [{"code": "runs_small", "confidence": 78}, {"source": "https://x.test/r"}],
            "source_url": "https://evil.test",
            "note": "see ftp://files.test",
            "fee_minor": 12.5,
            "total_minor": 1200,
            "bad": float("nan"),
        },
        "internal_cost": 12,
        "com.example.empty": {"link": "https://x.test"},
        7: "not a key",
    }
    assert store_metadata(raw) == {
        "com.scoutelle.deal": {
            "customs_risk": "safe",
            "item_and_air_gel": {"min": 260.5, "max": 280},
            "labels": [{"code": "runs_small", "confidence": 78}],
            "total_minor": 1200,
        }
    }
    assert store_metadata(None) == {}
    assert store_metadata(["com.example.x"]) == {}


def test_store_metadata_is_bounded() -> None:
    import json

    from agentsku_assistant.domain.policies import STORE_METADATA_MAX_CHARS, store_metadata

    raw = {f"com.example.k{i}": "x" * 400 for i in range(30)}
    out = store_metadata(raw)
    assert 0 < len(out) < 30
    assert len(json.dumps(out, separators=(",", ":"))) <= STORE_METADATA_MAX_CHARS
    deep: dict = {"v": 1}
    for _ in range(10):
        deep = {"d": deep}
    assert store_metadata({"com.example.deep": deep}) == {}
    assert len(store_metadata({"com.example.s": "y" * 900})["com.example.s"]) == 500


def test_a_thread_remembers_the_latest_products_once() -> None:
    from agentsku_assistant.domain.models import MAX_SHOWN, ShownProduct, Thread

    thread = Thread(id="t", tenant="pk_test_a")
    thread.remember(ShownProduct(id=f"p{i}", store="shop.example", title="x") for i in range(14))
    thread.remember([ShownProduct(id="p5", store="shop.example", title="again")])
    assert len(thread.shown) == MAX_SHOWN
    assert thread.shown[0].id == "p2"
    assert thread.shown[-1] == ShownProduct(id="p5", store="shop.example", title="again")
    assert [p.id for p in thread.shown].count("p5") == 1
    assert Thread.model_validate({"id": "old", "tenant": "pk_test_a"}).shown == []


def test_shown_products_name_other_stores() -> None:
    from agentsku_assistant.domain.models import ShownProduct
    from agentsku_assistant.domain.prompts import shown_products

    assert shown_products([], "shop.example") is None
    text = shown_products(
        [
            ShownProduct(id="p1", store="shop.example", title="Runner"),
            ShownProduct(id="x1", store="partner.example", title="Kayano"),
        ],
        "shop.example",
    )
    assert text is not None
    assert text.endswith("1. Runner (id p1); 2. Kayano (id x1, store partner.example)")


def test_search_briefs_carry_short_store_metadata_only() -> None:
    from pydantic import JsonValue

    from agentsku_assistant.tools.catalog import BRIEF_METADATA_MAX_CHARS, product_brief

    fit: dict[str, JsonValue] = {"verdict": "runs_small", "magnitude": "half_size"}
    long: dict[str, JsonValue] = {"notes": ["x" * 400] * 5}
    brief = product_brief(product(extensions={"dev.agentsku.fit": fit, "com.example.big": long}))
    assert brief["store_metadata"] == {"dev.agentsku.fit": fit}
    assert len(str(long)) > BRIEF_METADATA_MAX_CHARS
    assert "store_metadata" not in product_brief(product())


def test_products_that_ship_later_say_so() -> None:
    from agentsku_assistant.domain.models import ProductVariant
    from agentsku_assistant.schemas import ProductCard
    from agentsku_assistant.tools.catalog import product_brief

    def variant(vid: str, status: str | None, stock: bool = True) -> ProductVariant:
        return ProductVariant(
            id=vid, price_minor=100, currency="USD", in_stock=stock, availability=status
        )

    preorder = product().model_copy(
        update={
            "variants": (
                variant("a", "preorder"),
                variant("b", "in_stock"),
                variant("c", "discontinued", stock=False),
            )
        }
    )
    assert preorder.later_shipping() == ("preorder",)
    assert product_brief(preorder)["ships_later"] == ["preorder"]
    assert ProductCard.from_product(preorder).availability == "preorder"
    assert "ships_later" not in product_brief(product())
    assert ProductCard.from_product(product()).availability is None


def test_quick_replies_follow_what_the_turn_did() -> None:
    from agentsku_assistant.domain.suggestions import suggestions

    tools = {"show_more", "research_model_sizing", "research_reviews", "request_human"}
    assert suggestions(showed_products=True, more_results=True, tools=tools, failed=False) == [
        "show_more",
        "fit",
        "reviews",
    ]
    assert suggestions(showed_products=False, more_results=False, tools=tools, failed=False) == []
    assert suggestions(showed_products=True, more_results=False, tools=set(), failed=False) == []
    assert suggestions(showed_products=True, more_results=True, tools=tools, failed=True) == [
        "human"
    ]
    assert suggestions(showed_products=False, more_results=False, tools=set(), failed=True) == []


def test_rated_products_sort_best_first_and_show_their_rating() -> None:
    from agentsku_assistant.domain.models import ProductRating
    from agentsku_assistant.schemas import ProductCard
    from agentsku_assistant.tools.catalog import _sort, product_brief

    def rated(pid: str, value: float | None, count: int = 0):
        rating = ProductRating(value=value, scale_max=5, count=count) if value else None
        return product(pid).model_copy(
            update={"rating": rating, "image_urls": (f"https://shop.example/{pid}.webp",)}
        )

    items = [rated("a", 4.2, 10), rated("b", None), rated("c", 4.8, 3), rated("d", 4.8, 90)]
    assert [p.id for p in _sort(items, "rating")] == ["d", "c", "a", "b"]
    assert product_brief(items[3])["rating"] == {"out_of_five": 4.8, "count": 90}
    assert "rating" not in product_brief(items[1])
    card = ProductCard.from_product(items[3])
    assert (card.rating, card.rating_count) == (4.8, 90)
    assert card.image_urls == ["https://shop.example/d.webp"]
