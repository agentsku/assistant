# Deploying the assistant

The image (built from the repository root with `docker build -t agentsku-assistant .`, or
published by CI to `ghcr.io/<owner>/<repo>`) serves the API and the widget on port 8000 as a
non-root user. It needs Redis (a shared instance is fine: every key is prefixed `asku:`) and a
directory of agent files. [`compose.yaml`](compose.yaml) is a complete local stack.

```
shopper ─► your site (reverse proxy :443) ─┬─ /*            ─► your storefront
                                           └─ /assistant/*  ─► assistant:8000 ─► Gemini, UCP stores
                                                                      └─► redis
```

## 1. Configuration

Agents: mount a directory of YAML agent files (see
[`packages/server/agents.example`](../packages/server/agents.example)) and point
`ASKU_AGENTS_PATH` at it. Merchant-specific tools or hooks belong in a plugin package installed
into the image and enabled with `ASKU_PLUGINS`, never in the core.

Environment (keep it out of git):

```bash
# Gemini on Vertex AI (billed to the GCP project, so trial and startup credits apply)...
ASKU_GCP_PROJECT=your-project
ASKU_GCP_LOCATION=global
GOOGLE_APPLICATION_CREDENTIALS=/config/gcp-key.json   # only off Google Cloud; mount the file too
# ...or, for a first test, an AI Studio key instead:
# ASKU_GEMINI_API_KEY=...
# ASKU_BUYER_COUNTRY=GE                               # buyer country sent with UCP searches
```

Also set `ASKU_UCP_AGENT_PROFILE_URL` to where this agent's UCP profile is publicly reachable, and
`ASKU_TRUSTED_PROXY_HOPS` to the number of proxies in front of the API. Every setting is listed in the server README's
[Configuration](../packages/server/README.md#configuration) section.

For production also set `ASKU_ENVIRONMENT=production`, and to see what the assistant does,
`ASKU_TRACING=true` with `OTEL_EXPORTER_OTLP_ENDPOINT` and `ASKU_SENTRY_DSN`. Route traffic only to
replicas whose `/v1/ready` answers `200`; `/v1/health` (the image's `HEALTHCHECK`) only says the
process is up, which is the right signal for restarts.

## 2. Route `/assistant/` in the reverse proxy

The trailing slashes strip the `/assistant` prefix; the chat stream must not be buffered.

```nginx
location = /assistant/v1/chat/stream {
    proxy_pass http://assistant:8000/v1/chat/stream;
    proxy_http_version 1.1;
    proxy_set_header Connection "";
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_buffering off;
    proxy_cache off;
    gzip off;
    proxy_read_timeout 120s;
}

location /assistant/ {
    proxy_pass http://assistant:8000/;
    proxy_http_version 1.1;
    proxy_set_header Connection "";
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $remote_addr;
}
```

`X-Forwarded-For $remote_addr` gives the API exactly one trusted hop, the shopper's address as
Nginx saw it (with `ASKU_TRUSTED_PROXY_HOPS=1`). Behind Cloudflare, use
`$http_cf_connecting_ip` instead.

## 3. Embed it on the storefront

```html
<script src="/assistant/widget/loader.js" data-key="pk_live_..." async></script>
```

The loader works out the API (`/assistant`) from its own URL, so no other attribute is needed, and
everything is same-origin, so no CORS setup is required.

## 4. Check

```bash
curl https://shop.example/assistant/v1/health                     # {"status":"ok"}
curl -I https://shop.example/assistant/widget/loader.js           # 200, max-age=300
```

An `error` event in the chat stream usually means Gemini isn't configured or the model id isn't
available; check the container's logs.
