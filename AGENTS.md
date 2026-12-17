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
