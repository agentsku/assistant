# syntax=docker/dockerfile:1
# One image: the FastAPI server plus the built widget it serves at /widget/.
# Build from the repository root: docker build -t agentsku-assistant .

FROM node:26.15.0-alpine3.25 AS widget
WORKDIR /widget
RUN npm install -g pnpm@12.29.0
COPY packages/widget/package.json packages/widget/pnpm-lock.yaml ./
RUN --mount=type=cache,target=/root/.local/share/pnpm/store pnpm install --frozen-lockfile
COPY packages/widget/ ./
RUN pnpm run build

FROM python:3.15.3-slim-trixie AS server
COPY --from=ghcr.io/astral-sh/uv:0.13.17 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY packages/server/pyproject.toml packages/server/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-install-project
COPY packages/server/README.md ./
COPY packages/server/src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-editable

# Stateless: conversations, caches and rate limits live in Redis.
FROM python:3.15.3-slim-trixie
RUN groupadd --gid 65532 asku && useradd --uid 65532 --gid 65532 --shell /usr/sbin/nologin --no-create-home asku
COPY --from=server --chown=65532:65532 /app/.venv /app/.venv
COPY --from=widget --chown=65532:65532 /widget/dist/embed /app/widget
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PORT=8000 ASKU_WIDGET_DIR=/app/widget
USER 65532:65532
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/v1/health', timeout=2)"]
ENTRYPOINT ["agentsku-assistant"]
