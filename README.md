# AgentSKU Assistant

An embeddable, store-agnostic AI shopping and customer-support assistant for any storefront that
serves the Universal Commerce Protocol (`UCP 2026-08-25`) at `/.well-known/ucp`. One `<script>` tag
gives shoppers conversational product search, grounded review and sizing research, permission-gated
search across connected UCP stores, and policy-grounded support with human escalation.

| Path | What |
|---|---|
| [`packages/server`](packages/server) | Python 3.15 + FastAPI + PydanticAI hexagonal API, streamed over SSE ([README](packages/server/README.md)) |
| `packages/widget` | React 19 Shadow DOM widget, `loader.js` facade and `@agentsku/react` (Milestone 2) |
| [`deploy`](deploy) | Nginx (unbuffered SSE, immutable widget caching) + Redis 8 reference stack |

## Status (v1 milestones)

- [x] **M1 — Hexagonal core & UCP engine**: SSE endpoint, PydanticAI runtime behind `AgentRuntime`,
  capability-driven tool registry, agentsku-ucp adapter, Redis cache/threads/rate limits, Nginx config.
- [ ] **M2 — Shadow DOM widget**
- [ ] **M3 — Config, security & Scoutelle launch**
- [ ] **M4 — AP2 & SaaS dashboard** (v2+)

## Quick start

```bash
cp packages/server/tenants.example.json packages/server/tenants.json
ASKU_GEMINI_API_KEY=... docker compose -f deploy/compose.yaml up --build   # Nginx on :8080
```
