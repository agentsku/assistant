# agentsku-assistant (server)

The AgentSKU Assistant API: a store-agnostic AI shopping and support agent for any storefront that
serves the Universal Commerce Protocol (`UCP 2026-08-25`) at `/.well-known/ucp`. Python 3.15,
FastAPI, PydanticAI, Redis 8, streamed to the widget over Server-Sent Events.

It is a framework as much as a service: each agent is a YAML file, commerce tools bind to the UCP
capabilities a store negotiates, and plugins add or override tools and hooks without touching the
core (see [Extending](#extending)).

## Run it

```bash
uv sync
cp -r agents.example agents            # one YAML file per agent (publishable key)
cp .env.example .env                   # ASKU_GEMINI_API_KEY (dev) or ASKU_GCP_PROJECT (Vertex AI)
uv run agentsku-assistant              # http://localhost:8000
```

Or the container stack (the API with the built widget, plus Redis) from the repository root:

```bash
docker compose -f deploy/compose.yaml up --build      # http://localhost:8000
```

Gemini runs on Vertex AI when `ASKU_GCP_PROJECT` is set (Application Default Credentials; credits
apply), else on the Gemini Developer API with `ASKU_GEMINI_API_KEY`. Without either, the service still starts: health, config, checkout and the agent profile
work, and `/v1/chat/stream` answers `503`.

## Checks

```bash
uv run ruff check . && uv run ruff format --check . && uv run ty check && uv run deptry src && uv run pytest
```

## Architecture (hexagonal)

```
src/agentsku_assistant/
├── domain/          pure models, policies (URL safety, grounding, permission gate, locale), prompts, Redis keys
├── ports.py         CatalogPort, CheckoutStrategy, ResearchPort, SupportPort, CachePort, ThreadStore,
│                    RateLimiter, TenantDirectory, EnrichmentPort, AgentRuntime (the LLM port)
├── schemas.py       typed SSE events and request bodies (camelCase wire, https-only URL fields)
├── tools/           capability-driven plugin registry (`Tool`, `Requires`) + built-in tools
├── middleware/      access guards (key, Origin, rate limit) and the tool execution chain
├── hooks.py         lifecycle hooks: before_turn, after_tool, after_turn, on_checkout
├── plugins.py       the plugin contract (`agentsku.plugins` entry points → `setup(Extensions)`)
├── orchestrator.py  ChatService: one message in, one ordered event stream out
├── checkout.py      CheckoutService: strategy selection by capability, with fallback
├── testing/         the test kit: fakes, ToolHarness, the tool contract, conversation evals
├── adapters/        agentsku-ucp, Redis, Gemini grounding, PydanticAI, HTTP policy pages, YAML agents
├── container.py     composition root
└── api/             FastAPI inbound adapter
```

The core never imports adapters, frameworks or SDKs; `tests/test_layers.py` enforces it on the AST.

```mermaid
flowchart TB
    subgraph inbound["Inbound adapter"]
        api["api/ (FastAPI)"]
    end
    subgraph core["Core: no frameworks, drivers or SDKs"]
        direction TB
        orchestrator["orchestrator.py · checkout.py"]
        tools["tools/ · middleware/ · hooks.py"]
        domain["domain/ (stdlib + pydantic only)"]
        ports["ports.py (Protocols)"]
        orchestrator --> tools --> ports
        orchestrator --> domain
        tools --> domain
    end
    subgraph outbound["Outbound adapters (adapters/)"]
        ucp["UCP catalog + checkout"]
        redis["Redis"]
        gemini["Gemini research"]
        pai["PydanticAI runtime"]
        yaml["YAML agents"]
    end
    container["container.py<br/>composition root + plugins"]
    api --> orchestrator
    container -. wires .-> core
    container -. builds .-> outbound
    outbound -. implement .-> ports
```

### Tools

Each tool declares what it `requires`: UCP capabilities the store negotiated (commerce tools) or
configured ports (agent tools). The registry offers it only when those hold, the agent hasn't
disabled it, and its per-turn `applies` check passes.

| Tool | Requires | Does |
|---|---|---|
| `search_catalog` | `dev.ucp.shopping.catalog` | UCP search, size/brand/price filtering, emits `product_cards` |
| `lookup_product` | `dev.ucp.shopping.catalog` | live variants, stock and store extension metadata |
| `research_reviews` | research port | grounded review consensus; review counts kept only if quoted verbatim by a source; cached 30 days |
| `research_model_sizing` | research port | store fit data first, then grounded fit search; cached 30 days when unconstrained |
| `search_connected_stores` | the turn after a zero-hit search offered it | parallel UCP search across vetted stores, 3.5 s per store |
| `get_support_answer` | support port | ranked passages from `llms.txt` and policy pages, plus the human-support button |
| `request_human` | a support contact | shows the human-support button |

```mermaid
flowchart LR
    plugin["Tool plugin"] --> enabled{"enabled for<br/>this agent?"}
    enabled -- no --> skip["not offered<br/>(reason logged)"]
    enabled -- yes --> caps{"store negotiated<br/>required UCP<br/>capabilities?"}
    caps -- no --> skip
    caps -- yes --> ports{"required ports<br/>configured?"}
    ports -- no --> skip
    ports -- yes --> applies{"applies(ctx)<br/>this turn?"}
    applies -- no --> skip
    applies -- yes --> bind["bind(ctx) + agent's<br/>description and rule"]
```

Checkout strategies declare `requires` the same way: `ucp_checkout` needs
`dev.ucp.shopping.checkout`, `url_redirect` nothing.

```mermaid
flowchart LR
    model(["Model calls a tool"]) --> h["hooks<br/>after_tool"] --> t["telemetry"] --> s["status<br/>event"] --> e["error<br/>normalization"] --> r["result checks<br/>JSON ≤ 32 000"] --> to["timeout"] --> handler["tool handler"]
    handler -. "ctx.emit (status + card events only)" .-> sse(["SSE to widget"])
```

Tool handlers run inside a chain: hooks → telemetry → status event → error normalization → result
checks (JSON only, at most 32 000 characters) → timeout. Tools emit through a guarded sink that
accepts card and status events only, never reply text, `error` or `done`. A failing tool never
breaks the stream; the model gets a short error to explain. These guarantees hold for plugin tools
too.

## HTTP API

| Method & path | Auth | Purpose |
|---|---|---|
| `POST /v1/chat/stream` | `X-AgentSKU-Key` + allowed `Origin` | SSE: `status`, `text_delta`, `product_cards`, `size_advice`, `review_summary`, `support_escalation`, `card`, `error`, `done` |
| `POST /v1/checkout` | key + origin | `{storeDomain, productId, variantId, quantity}` → `{url, strategy}` (UCP checkout session, else product page) |
| `GET /v1/config?key=` | origin (or Referer origin for same-origin requests) | the tenant's `WidgetSettings` (appearance, branding, content) plus name, locale, support link: the widget's only config source |
| `GET /v1/health` | none | liveness |
| `GET /widget/{loader.js,widget.[hash].js}` | none | the embeddable widget (`ASKU_WIDGET_DIR`, set in the image); loader cached 5 min, bundle immutable |
| `GET /.well-known/ucp` | none | this agent's UCP profile (publishes the signing key when configured) |

Amounts on the wire are integer ISO 4217 minor units, as in UCP.

### Tenant widget settings

`MerchantConfig.widget` (`WidgetSettings`) is everything the SaaS dashboard edits, validated on save:

- `appearance`: `mode` (`dark` default, `light`, `auto`), `accent` (`#rrggbb` replacing the
  AgentSKU gradient, or null), `position`, `offset_bottom` (0–240 px), `mobile_mode`
- `branding`: `logo_url`, `launcher_icon_url` (https only), `show_powered_by`
- `content`: `greeting` (≤160), `starter_prompts` (≤4 × 120)

## Redis keys

| Key | TTL |
|---|---|
| `asku:ucp:profile:{domain}` | 1 h |
| `asku:research:{reviews\|sizing}:{brand}:{model}` | 30 d |
| `asku:thread:{tenant}:{thread_id}` | 24 h |
| `asku:ratelimit:{pk}:{ip}` | 1 min |
| `asku:policy:{domain}` | 1 h |

## Extending

### Agents

Each agent (one publishable key) is a YAML file in `ASKU_AGENTS_PATH` (default `agents/`; see
[`agents.example/`](agents.example)). Files are merged over `_defaults.yaml` and any
`extends: _<base>` chain: maps merge deeply, lists and plain values replace. Files starting with
`_` are bases, never agents. The merged result is validated as `MerchantConfig` and unknown keys
are errors, so a typo fails at startup with the file name.

```yaml
publishable_key: pk_live_acme
store_domain: acme.example
name: Acme
allowed_origins: [https://acme.example]
prompt:
  persona: You are Ace, the running-shoe expert at {store}.
  instructions: [Prices are in GEL; mention free shipping over 200 GEL.]
tools:
  research_reviews: {enabled: false}
  search_catalog: {description: Search Acme's running catalog.}
  acme_fitting: {enabled: true, options: {city: Tbilisi}}   # a plugin tool
widget:
  content: {greeting: Looking for a specific size?}
```

```mermaid
flowchart LR
    builtin["Built-in defaults<br/>(MerchantConfig)"] --> defaults["_defaults.yaml"] --> base["_partner.yaml<br/>(extends)"] --> agent["acme.yaml"] --> valid{"validate<br/>extra = forbid"}
    valid -- ok --> config["MerchantConfig<br/>pk_live_acme"]
    valid -- error --> fail["startup fails,<br/>naming the file"]
```

The prompt is assembled in a fixed order: persona, language and style, the built-in guardrails
(which configuration can't remove), each bound tool's rule, hook context, then the agent's own
`instructions`.

### Plugins

A plugin is an installed package with an `agentsku.plugins` entry point; only those named in
`ASKU_PLUGINS` (comma-separated) are loaded.

```toml
[project.entry-points."agentsku.plugins"]
acme = "acme_agent:setup"
```

```python
from pydantic import BaseModel

from agentsku_assistant.domain.models import Capability
from agentsku_assistant.hooks import Hook, TurnStart
from agentsku_assistant.plugins import Extensions
from agentsku_assistant.ports import ToolSpec
from agentsku_assistant.schemas import CardEvent
from agentsku_assistant.tools import Requires, Tool, TurnContext


class NoArgs(BaseModel):
    pass


class Fitting(Tool):
    name = "acme_fitting"
    requires = Requires(capabilities=frozenset({Capability.CATALOG}))
    enabled_by_default = False  # agents opt in under `tools:`

    def bind(self, ctx: TurnContext) -> ToolSpec:
        city = ctx.merchant.tool(self.name).options.get("city", "")

        async def handler(args):
            ctx.emit(
                CardEvent(
                    title="In-store fitting",
                    subtitle=str(city),
                    actions=[{"kind": "host", "label": "Book", "name": "book_fitting"}],
                )
            )
            return {"next_slot": "Saturday 11:00"}

        return ToolSpec(
            self.name,
            "Find the next in-store fitting slot.",
            NoArgs,
            handler,
            instructions="Offer acme_fitting when the shopper is unsure of their size.",
        )


class Loyalty(Hook):
    name = "acme-loyalty"

    async def before_turn(self, turn: TurnStart) -> None:
        if turn.merchant.publishable_key == "pk_live_acme":
            turn.add_context("The shopper is a gold loyalty member.")


def setup(ext: Extensions) -> None:
    ext.tools.register(Fitting())
    ext.hooks.add(Loyalty())
```

- **New tools** subclass `Tool`, declare `requires`, and send UI through `ctx.emit`; the return
  value is for the model only (no URLs). A `CardEvent` renders in the widget with no widget
  change; its buttons open https links, send a message, or reach the host page as `card_action`.
- **Overrides** are explicit: `ext.tools.register(MySearch(), replace=True)` takes the place of
  `search_catalog`. They apply process-wide; for one tenant only, add a new tool instead.
- **Hooks** override only the methods they need: `before_turn` (add prompt context, or `answer`
  without the model), `after_tool`, `after_turn`, `on_checkout`. Each call has a 2 s budget, and a
  failing hook is logged and skipped.

### Test kit and evals

`agentsku_assistant.testing` is for the assistant's own tests and for plugins: in-memory fakes for
every port, a `ToolHarness` that runs one tool through the real registry and chain, and
`assert_tool_contract`, which every built-in tool passes (snake_case name, description, JSON
results without URLs unless the spec sets `cites_sources`, integer `*_minor` money, only renderable events).

```python
harness = ToolHarness()
harness.enable("acme_fitting")
await assert_tool_contract(Fitting(), harness, {})
```

Conversation evals in [`evals/`](evals) are YAML scenarios: agent settings, a catalog, and turns
with expectations (tools offered and called, events sent, reply text, prompt contents, and no
invented prices). In CI each turn's `script` and `reply` stand in for the model; with a live model
the same checks judge the model's own choices:

```bash
uv run pytest tests/test_evals.py                       # scripted, deterministic
ASKU_EVAL_LIVE=1 uv run pytest tests/test_evals.py      # against the configured Gemini model
```
