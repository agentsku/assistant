# agentsku-assistant (server)

The AgentSKU Assistant API: a store-agnostic AI shopping and support agent for any storefront that
serves the Universal Commerce Protocol (`UCP 2026-08-25`) at `/.well-known/ucp`. Python 3.15,
FastAPI, PydanticAI, Redis 8, streamed to the widget over Server-Sent Events.

## Run it

```bash
uv sync
cp tenants.example.json tenants.json   # one entry per merchant publishable key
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
├── schemas.py       typed SSE events and request bodies (camelCase wire)
├── tools/           capability-driven plugin registry + tools
├── middleware/      access guards (key, Origin, rate limit) and the tool execution chain
├── orchestrator.py  ChatService: one message in, one ordered event stream out
├── checkout.py      CheckoutService: strategy selection with fallback
├── adapters/        agentsku-ucp, Redis, Gemini grounding, PydanticAI, HTTP policy pages, tenant file
├── container.py     composition root
└── api/             FastAPI inbound adapter
```

The core never imports adapters, frameworks or SDKs; `tests/test_layers.py` enforces it on the AST.

### Tools

| Tool | Bound when | Does |
|---|---|---|
| `search_catalog` | store advertises `dev.ucp.shopping.catalog` | UCP search, size/brand/price filtering, emits `product_cards` |
| `lookup_product` | catalog | live variants, stock and store extension metadata |
| `research_reviews` | research port configured | grounded review consensus; review counts kept only if quoted verbatim by a source; cached 30 days |
| `research_model_sizing` | research port configured | store fit data first, then grounded fit search; cached 30 days when unconstrained |
| `search_connected_stores` | only the turn after a zero-hit search offered it | parallel UCP search across vetted stores, 3.5 s per store |
| `get_support_answer` | support port configured | ranked passages from `llms.txt` and policy pages, plus the human-support button |
| `request_human` | tenant has a support contact | shows the human-support button |

Tool handlers run inside a chain: telemetry → status event → error normalization → timeout. A
failing tool never breaks the stream; the model gets a short error to explain.

## HTTP API

| Method & path | Auth | Purpose |
|---|---|---|
| `POST /v1/chat/stream` | `X-AgentSKU-Key` + allowed `Origin` | SSE: `status`, `text_delta`, `product_cards`, `size_advice`, `review_summary`, `support_escalation`, `error`, `done` |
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
