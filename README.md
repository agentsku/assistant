# AgentSKU Assistant

An embeddable, store-agnostic AI shopping and customer-support assistant for any storefront that
serves the Universal Commerce Protocol (`UCP 2026-08-25`) at `/.well-known/ucp`. One `<script>` tag
gives shoppers conversational product search, grounded review and sizing research, permission-gated
search across connected UCP stores, and policy-grounded support with human escalation.

| Path | What |
|---|---|
| [`packages/server`](packages/server) | Python 3.15 + FastAPI + PydanticAI hexagonal API, streamed over SSE ([README](packages/server/README.md)) |
| [`packages/widget`](packages/widget) | The one-line `<script>` embed: `loader.js` + Shadow DOM widget, configured from the dashboard ([README](packages/widget/README.md)) |
| [`deploy`](deploy) | Nginx (unbuffered SSE, immutable widget caching) + Redis 8 reference stack |

## Status (v1 milestones)

- [x] **M1 — Hexagonal core & UCP engine**: SSE endpoint, PydanticAI runtime behind `AgentRuntime`,
  capability-driven tool registry, agentsku-ucp adapter, Redis cache/threads/rate limits, Nginx config.
- [x] **M2 — Shadow DOM widget**: 3 KB loader with command queue, `<agentsku-assistant>` in the
  AgentSKU palette, card registry, desktop modal + mobile bottom sheet. SaaS model: the embed
  carries only a publishable key; tenant widget settings (`WidgetSettings`) are the dashboard's
  schema, served by `/v1/config`.
- [ ] **M3 — Dashboard & Scoutelle launch**: merchant dashboard editing `WidgetSettings`, live
  deployment on Scoutelle.
- [ ] **M4 — AP2 & SaaS dashboard** (v2+)

## Quick start

```bash
(cd packages/widget && pnpm install && pnpm build)
cp packages/server/tenants.example.json packages/server/tenants.json
ASKU_GEMINI_API_KEY=... docker compose -f deploy/compose.yaml up --build   # Nginx on :8080
```
