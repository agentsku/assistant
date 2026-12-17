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
| [`assets`](assets) | Brand marks: `agentsku-mark.svg`, `agentsku-assistant-mark.svg` (the mark + an AI sparkle), `agentsku-assistant-icon.svg` |
| [`deploy`](deploy) | Local stack (`compose.yaml`) and [running inside Scoutelle](deploy/scoutelle.md) |

## Status (v1 milestones)

- [x] **M1 — Hexagonal core & UCP engine**: SSE endpoint, PydanticAI runtime behind `AgentRuntime`,
  capability-driven tool registry, agentsku-ucp adapter, Redis cache/threads/rate limits.
- [x] **M2 — Shadow DOM widget**: 3 KB loader with command queue, `<agentsku-assistant>` in the
  AgentSKU palette, card registry, desktop modal + mobile bottom sheet. SaaS model: the embed
  carries only a publishable key; tenant widget settings (`WidgetSettings`) are the dashboard's
  schema, served by `/v1/config`.
- [ ] **M3 — Scoutelle launch**: run as a container inside Scoutelle's stack and test with real
  shoppers; then decide on the standalone SaaS (dashboard, hosting).
- [ ] **M4 — AP2 & SaaS dashboard** (v2+)

## Quick start

```bash
cp packages/server/tenants.example.json packages/server/tenants.json   # allowed_origins: your test page
echo "ASKU_GEMINI_API_KEY=..." > packages/server/.env                 # or ASKU_GCP_PROJECT for Vertex AI
docker compose -f deploy/compose.yaml up --build                       # http://localhost:8000
```

Embed on a page: `<script src="http://localhost:8000/widget/loader.js" data-key="pk_..." async></script>`.

## Deploy

CI (`.github/workflows/ci.yml`) checks both packages and publishes one private image to
`ghcr.io/<repo>`. The first deployment is a container inside Scoutelle's compose stack, behind its
Nginx at `/assistant/`: see [deploy/scoutelle.md](deploy/scoutelle.md).
