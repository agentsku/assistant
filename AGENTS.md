# AGENTS.md — conventions for agentsku-assistant

## Architecture (server)

- Hexagonal: the core (`domain/`, `ports.py`, `schemas.py`, `tools/`, `middleware/`,
  `orchestrator.py`, `checkout.py`) never imports adapters, `container`, `api`, frameworks, drivers
  or SDKs (`fastapi`, `redis`, `httpx2`, `ucp`, `google`, `pydantic_ai`). `domain/` imports only
  stdlib and pydantic. `tests/test_layers.py` enforces this.
- Concrete adapters are wired only in `container.py`.
- Store-agnostic: never build store URLs or branch on a merchant. Products are addressed by opaque
  UCP ids and the canonical `url` the store returns; every outbound link passes `safe_https_url`.
- New tools are plugins (`applies(ctx)` / `bind(ctx)`) registered in `tools.default_registry()`;
  UI events go through `ctx.emit`, the return value is for the model only (no URLs in it).
- Hard guarantees live in code, not prompts: grounded review counts (`enforce_grounding`), the
  connected-store permission gate, Origin allowlists, URL sanitization.
- New checkout paths (AP2) are `CheckoutStrategy` implementations added ahead of the others in
  `container.py`.
- Money is integer ISO 4217 minor units end to end, as in UCP.

## Style

- Python 3.15+, docstrings on public modules/classes/functions; rationale goes in docstrings, not
  `#` comments (tool directives like `# noqa` are fine).
- Run before finishing work (from `packages/server`):

  ```bash
  uv run ruff check . && uv run ruff format --check . && uv run ty check && uv run deptry src && uv run pytest
  ```

- Tests use in-memory fakes (`tests/fakes.py`), a real `MerchantApp` in-process for UCP, a
  `FunctionModel` for PydanticAI, and fakeredis. No network.

## Widget (`packages/widget`)

- SaaS model: the embed carries only `data-key` (and `data-api` for development). All appearance
  and content come from the tenant's `WidgetSettings` (server `domain/models.py`), which is the
  dashboard's schema; add a setting there first, then read it in `src/config.ts`. No client-side
  theming, no React package.
- Host integration is events only: `AgentSKU.on(name, (detail, event) => event.preventDefault())`
  lets a host take over `product_click` / `add_to_cart`.
- The AgentSKU palette lives in `src/theme.ts`; keep the cyan → mint gradient for the few key
  highlights (launcher, send, add to cart, discount) and use cyan/mint alone only as small accents.

- Budgets are enforced by `pnpm build`: `loader.js` ≤ 5 KB gz (no React imports), widget ≤ 100 KB gz.
- Never render merchant or model text as HTML; `RichText` builds React elements, every URL passes
  `safeUrl` (https only).
- New card types: add the event to `protocol.ts`, a renderer in `cards/`, and register it in
  `cards/registry.ts`; the SSE parser needs no change.
- Styles go through Tailwind classes using the `--asku-*` tokens in `widget.css`; nothing may style
  the host page.
- Run `pnpm verify` (biome, tsc, vitest) before finishing.
