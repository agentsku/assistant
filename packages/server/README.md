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

## Configuration

Two layers: **environment variables** configure the service (one per deployment), and **agent
files** configure each agent (one per publishable key).

### Environment

Read from `ASKU_*` variables, and from `.env` in the working directory during development
([`.env.example`](.env.example)). Blank values (`ASKU_GCP_PROJECT=`) count as unset.

| Variable | Default | What it does |
|---|---|---|
| `ASKU_REDIS_URL` | `redis://localhost:6379/0` | Redis 8 for threads, caches and rate limits. Every key is prefixed `asku:`, so a shared instance is safe. |
| `ASKU_AGENTS_PATH` | `agents` | Directory of YAML agent files (see [Agent files](#agent-files)). Startup fails if it is missing or any file is invalid. |
| `ASKU_PLUGINS` | none | Comma-separated `agentsku.plugins` entry points to load, e.g. `acme,loyalty`. Installed plugins not listed here never run. |
| `ASKU_GCP_PROJECT` | none | Google Cloud project for Gemini on Vertex AI (production). Takes precedence over the API key and authenticates with Application Default Credentials. |
| `ASKU_GCP_LOCATION` | `global` | Vertex AI location. |
| `ASKU_GEMINI_API_KEY` | none | Gemini Developer API key (AI Studio), for development. Without this or a project, chat answers `503` and everything else works. |
| `ASKU_AGENT_MODEL` | `gemini-3.8-flash` | Model for the conversation and tool calls. |
| `ASKU_AGENT_FALLBACK_MODELS` | none | Comma-separated models tried in order when the agent model's API fails, e.g. `gemini-3.8-flash-lite`. A failure after the reply started streaming isn't retried. |
| `ASKU_RESEARCH_MODEL` | `gemini-3.8-flash` | Model for grounded review and sizing research. |
| `ASKU_AGENT_MAX_REQUESTS` | `8` | Model requests allowed per turn, bounding tool-call loops. |
| `ASKU_AGENT_MAX_TOOL_CALLS` | `12` | Tool calls allowed per turn. |
| `ASKU_AGENT_MAX_TOTAL_TOKENS` | `200000` | Input plus output tokens per turn, across every model request: the cap on one turn's cost. |
| `ASKU_TURN_TIMEOUT_SECONDS` | `60` | Deadline for a whole turn. Past it, or past a budget above, the stream ends with a `turn_limit` error. |
| `ASKU_UCP_AGENT_PROFILE_URL` | `https://api.agentsku.dev/.well-known/ucp` | This agent's public UCP profile URL; stores fetch it, so it must be reachable. |
| `ASKU_UCP_SIGNING_KEY_PEM` | none | EC P-256 or Ed25519 private key (PEM) for RFC 9421 request signatures; its public key is published in the profile. Stores built on agentsku-ucp reject unsigned agents. |
| `ASKU_UCP_SIGNING_KID` | `asku-1` | Key id for the signing key. |
| `ASKU_UCP_TIMEOUT_SECONDS` | `8.0` | Timeout for each UCP request. |
| `ASKU_BUYER_COUNTRY` | none | ISO country code (e.g. `GE`) sent as the buyer context with UCP catalog calls, for agents that set no `buyer_country`. |
| `ASKU_TRUSTED_PROXY_HOPS` | `1` | Reverse proxies in front of the API; the client IP for rate limits is read from `X-Forwarded-For` past this many hops. `0` uses the socket address. |
| `ASKU_CORS_MAX_AGE` | `600` | Seconds browsers may cache a CORS preflight. |
| `ASKU_SSE_HEARTBEAT_SECONDS` | `15.0` | Idle seconds before an SSE keep-alive comment, so proxies don't cut long tool calls. |
| `ASKU_WIDGET_DIR` | none (set in the image) | Built widget files served at `/widget/`. |
| `ASKU_ENVIRONMENT` | `development` | Deployment name reported with traces and errors (`production`, `staging`). |
| `ASKU_TRACING` | `false` | Export OpenTelemetry traces: HTTP requests, agent runs, model requests, tool calls, UCP calls and Redis. See [Observability](#observability). |
| `ASKU_TRACE_CONTENT` | `false` | Include prompts, replies and tool payloads in traces. Leave off in production: shopper messages are personal data. |
| `ASKU_SENTRY_DSN` | none | Sentry DSN for error reports. Request bodies, prompts, replies and stack variables are never collected. |
| `ASKU_ADMIN_TOKEN` | none | Bearer token for `GET /internal/v1/feedback?key=…` (a tenant's thumbs up/down: counts and the latest 100, ids and ratings only). Unset turns the endpoint off. |
| `OTEL_EXPORTER_OTLP_ENDPOINT` (and other standard `OTEL_*`) | `http://localhost:4318` | Where traces go when `ASKU_TRACING` is on, e.g. a collector, Grafana Tempo, Honeycomb or Logfire; `OTEL_EXPORTER_OTLP_HEADERS` carries the backend's token. |
| `HOST` / `PORT` | `0.0.0.0` / `8000` | Listen address for `agentsku-assistant`. |
| `LOG_LEVEL` | `INFO` | Python log level. |
| `GOOGLE_APPLICATION_CREDENTIALS` | none | Service-account key file for Vertex AI when not running on Google Cloud. |
| `ASKU_EVAL_LIVE` | none | `1` runs the conversation evals against the configured Gemini model (tests only). |

### Agent files

One YAML file per agent in `ASKU_AGENTS_PATH`, merged over `_defaults.yaml` and any
`extends: _<base>` (see [Agents](#agents)). Only `publishable_key` and `store_domain` are required;
unknown keys are errors, text is trimmed, and every URL must be https.
[`agents.example/_defaults.yaml`](agents.example/_defaults.yaml) lists every key with its default.

| Key | Default | What it does |
|---|---|---|
| `publishable_key` | required | `pk_live_…` or `pk_test_…`: what the embed's `data-key` sends. Unique across files. |
| `store_domain` | required | The UCP store (`https://<store_domain>/.well-known/ucp`). |
| `name` | `""` | Shown in the widget header and used as `{store}` in the persona; falls back to the domain. |
| `allowed_origins` | `[]` | Exact origins (`scheme://host[:port]`) the widget may run on. Others get `403`. |
| `connected_stores` | `[]` | Vetted UCP stores searched live, only after the shopper agrees, when this store has nothing. |
| `support.label` / `support.url` | none | The human-support button (label at most 60 characters, https URL). Enables `request_human`. |
| `policy_urls` | `[]` | Policy pages on the store's site read besides `/llms.txt`. |
| `default_locale` | `en` | Reply language when the shopper's isn't detected (Georgian script switches to `ka`). |
| `buyer_country` | `ASKU_BUYER_COUNTRY` | ISO country code (e.g. `GE`) of this store's shoppers, sent to the store with every catalog call together with the reply language. |
| `rate_limit_per_minute` | `30` | Chat messages per key and client IP per minute. |
| `enrichment` | `false` | Run products through the enrichment port, when one is configured. |
| `extends` | `_defaults` | Base file (stem) to merge under this one. |
| `prompt.persona` | `You are the shopping and support assistant for {store} ({domain}).` | First line of the system prompt; `{store}` and `{domain}` are filled in. At most 600 characters. |
| `prompt.style` | `Keep replies short: …` | Added after the reply-language rule. |
| `prompt.instructions` | `[]` | Up to 30 extra rules, after the built-in guardrails and tool rules. |
| `tools.<name>.enabled` | built-ins on, plugins off | Turn a tool on or off for this agent. It is still offered only when the store's capabilities and the ports allow it. |
| `tools.<name>.description` | the tool's own | What the model sees instead of the tool's description. |
| `tools.<name>.instructions` | the tool's own | Replaces the tool's rule in the system prompt; `""` removes it. |
| `tools.<name>.options` | `{}` | Tool-specific settings, read by the tool. |
| `widget.appearance.mode` | `dark` | `dark`, `light` or `auto`. |
| `widget.appearance.accent` | none | `#rrggbb` replacing the AgentSKU gradient; text on it is picked by contrast. |
| `widget.appearance.position` | `bottom-right` | Or `bottom-left`. |
| `widget.appearance.offset_bottom` | `20` | Pixels above the viewport bottom (0–240), to clear sticky bars. |
| `widget.appearance.mobile_mode` | `sheet` | Or `fullscreen`. |
| `widget.branding.logo_url` | none | Header logo. |
| `widget.branding.launcher_icon_url` | none | Replaces the launcher mark. |
| `widget.branding.show_powered_by` | `true` | The "Powered by AgentSKU" line. |
| `widget.content.greeting` | built-in | First message (at most 160 characters). |
| `widget.content.starter_prompts` | `[]` | Up to 4 suggested questions (each at most 120 characters). |
| `widget.content.locales` | `{}` | The greeting and starter prompts in other languages, keyed by ISO 639 code (`en`, `ka`), each with its own `greeting` and `starter_prompts`. The widget shows the set for the page's `lang` and falls back to the ones above, which are in `default_locale`. At most 10 languages. |

## Observability

- **Request ids.** Every response carries `X-Request-ID` (a well-formed incoming one is kept, so a
  proxy's id flows through). It is the agent run's `run_id`, so one id finds a turn in logs and
  traces.
- **Traces** (`ASKU_TRACING=true`, OTLP over HTTP). One trace per request: the FastAPI request,
  the PydanticAI agent run (tagged with the thread as `conversation_id`, the tenant and store),
  each model request with token usage, each tool call, every UCP call, and Redis. Prompts and
  replies are left out unless `ASKU_TRACE_CONTENT=true`. Health, readiness and widget files are
  not traced.
- **Errors** (`ASKU_SENTRY_DSN`). Sentry's defaults collect prompts and replies, HTTP bodies,
  user info and stack variables; all are turned off (`SENTRY_DATA_COLLECTION` in
  `adapters/telemetry.py`).
- **Billing labels.** On Vertex AI every model request is labelled `asku_tenant` and
  `asku_store`, so Google Cloud billing breaks cost down per tenant.

### Limits and failure behavior

| When | What happens |
|---|---|
| A turn passes `ASKU_TURN_TIMEOUT_SECONDS` or its token, request or tool-call budget | The stream ends with an `error` event `turn_limit` (retryable after a timeout, not after a budget) and `done`. |
| A store's UCP discovery fails | Its tools aren't offered; the store is skipped for 60 s across replicas, and the UCP client's circuit breaker opens after 5 failures for 30 s. |
| Redis is down for the rate limiter | Chat and checkout answer `503 unavailable`: unmetered requests would spend the model budget. |
| Redis is down for threads | The turn is answered without history and isn't saved. |
| Redis is down for the cache | Reads are misses and writes are skipped: slower turns, not failed ones. |
| No Gemini configured | `/v1/chat/stream` answers `503`; everything else works and `/v1/ready` reports `"chat": false`. |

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
| `show_more` | `dev.ucp.shopping.catalog` | the next page of the latest search, offered while the store has more results |
| `manage_cart` | `dev.ucp.shopping.cart` + cart port | view the shopper's store cart, add to it or change it; emits a `cart` card with a checkout link; the same cart the add-to-cart button continues |
| `lookup_product` | `dev.ucp.shopping.catalog` | live variants, stock and store extension metadata |
| `research_reviews` | research port | grounded review consensus; review counts kept only if quoted verbatim by a source; cached 30 days |
| `research_model_sizing` | research port | store fit data first (product metadata `dev.agentsku.fit`: `{"verdict": "runs_small", "magnitude": "half_size"}`), then grounded fit search; cached 30 days when unconstrained |
| `search_connected_stores` | the turn after a zero-hit search offered it | parallel UCP search across vetted stores, 3.5 s per store |
| `ask_store` | `dev.ucp.common.ask` + ask port | the store's own answer to a question (UCP Ask), continuing the same conversation on follow-ups; links replaced |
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

Checkout strategies declare `requires` the same way and are tried in order: `ucp_cart` needs
`dev.ucp.shopping.cart`, `ucp_checkout` needs `dev.ucp.shopping.checkout`, `url_redirect` nothing.
The cart and checkout strategies keep one basket per shopper (tenant and thread, which the widget
sends) and store: adding a product adds it to the open cart or checkout instead of opening another,
and a basket the store has closed is replaced.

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
| `GET /v1/health` | none | liveness: the process is serving |
| `GET /v1/ready` | none | readiness: Redis answers and agents are loaded (`200`, else `503` with each check); `chat` says whether a model is configured |
| `GET /widget/{loader.js,widget.[hash].js}` | none | the embeddable widget (`ASKU_WIDGET_DIR`, set in the image); loader cached 5 min, bundle immutable |
| `GET /.well-known/ucp` | none | this agent's UCP profile (publishes the signing key when configured) |

Amounts on the wire are integer ISO 4217 minor units, as in UCP.

## Redis keys

| Key | TTL |
|---|---|
| `asku:ucp:profile:{domain}` | 1 h |
| `asku:ucp:unreachable:{domain}` | 60 s (a store whose discovery just failed is skipped) |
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
