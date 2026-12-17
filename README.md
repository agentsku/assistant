<p align="center"><img src="assets/agentsku-assistant-icon.svg" width="96" alt="AgentSKU Assistant"></p>

# AgentSKU Assistant

An embeddable, store-agnostic AI shopping and customer-support assistant for any storefront that
serves the Universal Commerce Protocol (`UCP 2026-08-25`) at `/.well-known/ucp`. One `<script>` tag
gives shoppers conversational product search, grounded review and sizing research, permission-gated
search across connected UCP stores, and policy-grounded support with human escalation.

| Path | What |
|---|---|
| [`packages/server`](packages/server) | Python 3.15 + FastAPI + PydanticAI hexagonal API, streamed over SSE ([README](packages/server/README.md)) |
| [`packages/widget`](packages/widget) | The one-line `<script>` embed: `loader.js` + Shadow DOM widget, configured from the dashboard ([README](packages/widget/README.md)) |
| [`Dockerfile`](Dockerfile) | One image: the API plus the built widget it serves at `/widget/` |
| [`assets`](assets) | Brand icon: `agentsku-assistant-icon.svg` (the AgentSKU Assistant mark on its disc) |
| [`deploy`](deploy) | Local stack (`compose.yaml`) and the [deployment guide](deploy/README.md) |

## How it works

```mermaid
flowchart LR
    subgraph page["Storefront page"]
        loader["loader.js<br/>data-key only"] -->|lazy| widget["&lt;agentsku-assistant&gt;<br/>Shadow DOM widget"]
    end
    subgraph api["Assistant API (one container)"]
        http["FastAPI<br/>key · Origin · rate limit"] --> chat["ChatService"]
        chat --> registry["Tool registry<br/>capability-gated"]
        chat --> hooks["Hooks"]
        registry --> chain["Tool chain"]
    end
    config[("agents/*.yaml")] -. settings .-> http
    plugins[["Plugins<br/>agentsku.plugins"]] -. tools + hooks .-> registry
    plugins -. hooks .-> hooks
    widget -->|"POST /v1/chat/stream"| http
    http -->|"SSE: text, cards, done"| widget
    chain -->|UCP catalog · checkout| stores[("UCP stores<br/>/.well-known/ucp")]
    chain -->|grounded research| gemini["Gemini"]
    chat --> redis[("Redis<br/>threads · cache · limits")]
```

One chat turn, as the widget sees it:

```mermaid
sequenceDiagram
    autonumber
    participant W as Widget
    participant A as API
    participant C as ChatService
    participant M as Model
    participant T as Tools
    participant S as UCP store
    W->>A: message + publishable key
    A->>A: tenant, Origin and rate checks
    A->>C: stream(agent, message)
    C->>S: negotiated capabilities (cached 1 h)
    C->>C: before_turn hooks, bind offered tools
    C->>M: instructions, history, tools
    M->>T: search_catalog(...)
    T->>S: UCP search
    T-->>W: status, product_cards
    T-->>M: product briefs (no URLs)
    M-->>W: text_delta ...
    C-->>W: done (thread id, usage)
    C->>C: after_turn hooks
```

## Status (v1 milestones)

- [x] **M1 — Hexagonal core & UCP engine**: SSE endpoint, PydanticAI runtime behind `AgentRuntime`,
  capability-driven tool registry, agentsku-ucp adapter, Redis cache/threads/rate limits.
- [x] **M2 — Shadow DOM widget**: 3 KB loader with command queue, `<agentsku-assistant>` in the
  AgentSKU palette, card registry, desktop modal + mobile bottom sheet. SaaS model: the embed
  carries only a publishable key; tenant widget settings (`WidgetSettings`) are the dashboard's
  schema, served by `/v1/config`.
- [ ] **M3 — First launch**: run as a container next to a UCP storefront and test with real
  shoppers; then decide on the standalone SaaS (dashboard, hosting).
- [ ] **M4 — AP2 & SaaS dashboard** (v2+)

## Quick start

```bash
cp -r packages/server/agents.example packages/server/agents             # allowed_origins: your test page
echo "ASKU_GEMINI_API_KEY=..." > packages/server/.env                 # or ASKU_GCP_PROJECT for Vertex AI
docker compose -f deploy/compose.yaml up --build                       # http://localhost:8000
```

Embed on a page: `<script src="http://localhost:8000/widget/loader.js" data-key="pk_..." async></script>`.

Every environment variable and agent-file key is documented in the server README's
[Configuration](packages/server/README.md#configuration) section.

## Deploy

CI (`.github/workflows/ci.yml`) checks both packages and publishes one private image to
`ghcr.io/<repo>`. It runs as a container next to the storefront, behind its reverse proxy at
`/assistant/`: see [deploy/README.md](deploy/README.md). Each deployment brings its own agent YAML
files, and anything merchant-specific belongs in a plugin, never in the core.
