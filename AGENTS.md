# AGENTS.md — conventions for agentsku-assistant

## Architecture (server)

- Hexagonal: the core (`domain/`, `ports.py`, `schemas/`, `tools/`, `middleware/`,
  `orchestrator/`, `checkout.py`) never imports adapters, `container`, `api`, frameworks, drivers
  or SDKs (`fastapi`, `redis`, `httpx2`, `ucp`, `google`, `pydantic_ai`, `researcher`).
  Web research is agentsku-researcher's `GroundedResearcher`, behind `ResearchPort`
  (`adapters/gemini_adapter.py`). `domain/` imports only
  stdlib and pydantic. `tests/test_layers.py` enforces this.
- Concrete adapters are wired only in `container.py`, one small builder per area (`_chat`,
  `_checkout`, ...) on shared `_Infrastructure`.
- One responsibility per module: HTTP routes are one router per area under `api/` (shared request
  helpers in `api/http.py`; an `AccessDenied` becomes the JSON refusal in one handler); a turn is
  `orchestrator/` (`ChatService` steps, `TurnStream` for the ordered events, `ThreadKeeper` for
  thread holds and persistence); models and wire schemas are packages split by area and
  re-exported, so import them from `domain.models` and `schemas`.
- Store-agnostic: never build store URLs or branch on a merchant. Products are addressed by opaque
  UCP ids and the canonical `url` the store returns; every outbound link passes `safe_https_url`.
- No merchant code or merchant config in this repository: a merchant is an agent YAML file in
  its own deployment plus, if needed, a plugin package. Agent settings live in
  `MerchantConfig` (`domain/models/merchant.py`, `extra="forbid"`); add a setting there first.
- New tools subclass `tools.Tool`, declare `requires` (UCP capability names from
  `domain.models.Capability` or the store's profile, and/or `Ports` fields), keep per-turn
  conditions in `applies(ctx)`, and carry their own prompt rule in `ToolSpec.instructions`.
  Built-ins go in `tools.default_registry()`; others come from `agentsku.plugins` entry points.
  Overrides need `register(..., replace=True)`. UI events go through `ctx.emit`, the return value
  is for the model only (no URLs in it). Prefer the generic `CardEvent` over a new card type.
- Every built-in tool must pass `testing.assert_tool_contract` (`tests/test_contract.py`).
- Cross-cutting behavior (analytics, CRM, per-turn context) is a `hooks.Hook`, not orchestrator
  code.
- Hard guarantees live in code, not prompts: grounded review counts (`enforce_grounding`), the
  connected-store permission gate, Origin allowlists, URL sanitization (https-only URL fields in
  `schemas/`), and the tool chain (event guard, result checks, timeouts) that wraps every tool.
- New checkout paths are `CheckoutStrategy` implementations added ahead of the others in
  `container.py`.
- Money is integer ISO 4217 minor units end to end, as in UCP.
- Shopper text (messages, replies, tool payloads) never goes into logs, metrics or error reports,
  and into traces only with `ASKU_TRACE_CONTENT`. Tracing and Sentry live in
  `adapters/telemetry.py`; the core uses no telemetry SDK. Failures of Redis, stores or hooks
  degrade a turn rather than fail it, except the rate limiter, which fails closed.

## Style

- Python 3.15+, docstrings on public modules/classes/functions; rationale goes in docstrings, not
  `#` comments (tool directives like `# noqa` are fine).
- Run before finishing work (from `packages/server`):

  ```bash
  uv run ruff check . && uv run ruff format --check . && uv run ty check && uv run deptry src && uv run pytest
  ```

- Tests use the in-memory fakes in `agentsku_assistant.testing` (shipped, so plugins use them
  too), a real `MerchantApp` in-process for UCP, a `FunctionModel` for PydanticAI, and fakeredis.
  No network. Behavior changes get a conversation eval in `packages/server/evals/`.

## Widget (`packages/widget`)

- SaaS model: the embed carries only `data-key` (and `data-api` for development). All appearance
  and content come from the tenant's `WidgetSettings` (server `domain/models/merchant.py`), which is the
  dashboard's schema; add a setting there first, then read it in `src/config.ts`. No client-side
  theming, no React package.
- Host integration is events only: `AgentSKU.on(name, (detail, event) => event.preventDefault())`
  lets a host take over `product_click` / `add_to_cart`.
- The AgentSKU palette lives in `src/theme.ts`; keep the cyan → mint gradient for the few key
  highlights (launcher, send, add to cart, discount) and use cyan/mint alone only as small accents.

- Budgets are enforced by `pnpm build`: `loader.js` ≤ 5 KB gz (no React imports), widget ≤ 100 KB gz.
- Never render merchant or model text as HTML; `RichText` builds React elements, every URL passes
  `safeUrl` (https only).
- Prefer the generic `card` event for new tool output. A new built-in card type needs the event in
  `ServerEvent` and `CARD_TYPES` (`protocol.ts`), which the SSE parser and reducer read, and a
  renderer in `cards/registry.ts` (a type error until added); `tests/test_wire_contract.py` checks
  `CARD_TYPES` against the server's events.
- Cards are assembled from the `Card` parts in `cards/Card.tsx` (`Card.Root`, `Card.Media`,
  `Card.Body`, `Card.Heading`, `Card.Badges`, `Card.Fields`, `Card.Actions`, `Card.Sources`); a card
  for an event is named after it (`review_summary` → `ReviewSummaryCard`). Name components after
  what they show, without `View`-style suffixes, and split a large one into named parts in its file.
- Styles go through Tailwind classes using the tokens in `widget.css` `@theme`; nothing may style
  the host page. The default color, type, radius and container scales are cleared, so use the
  semantic tokens (`bg-surface`, `text-negative`, `text-caption`, `rounded-asku`), never palette
  colors or arbitrary values a token covers; add a token first. Sizes are px, since rem follows the
  host page's root font size; `pnpm build` fails on rem outside media queries.
- Buttons and button-like links use the `button()` variants in `components/button.ts` (CVA), by
  intent and size; extra classes may only add layout, as classes aren't merged.
- Run `pnpm verify` (biome, tsc, vitest) before finishing.
