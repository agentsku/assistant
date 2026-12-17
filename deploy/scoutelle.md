# Running the assistant inside Scoutelle

For the first deployment the assistant is one more container in Scoutelle's compose stack. It is
reached through Scoutelle's own Nginx at `https://scoutelle.com/assistant/`, shares Scoutelle's
Redis (its own database number; every key is also prefixed `asku:`), and presents Scoutelle's
existing UCP profile to stores, as `scoutelle-agent` does. Nothing else is deployed.

```
shopper ─► scoutelle web (Nginx :443) ─┬─ /api/*        ─► backend
                                       └─ /assistant/*  ─► assistant:8000 ─► Gemini, UCP stores
                                                                   └─► redis (db 1)
```

## 1. The image

Build it from this repository's root (`docker build -t agentsku-assistant .`), or let CI publish
it to `ghcr.io/<owner>/<repo>:edge` and pull that.

## 2. Add the service to Scoutelle's `compose.yaml`

```yaml
  assistant:
    image: "ghcr.io/OWNER/REPO:${ASSISTANT_VERSION:-edge}"
    <<: *hardened
    env_file:
      - path: ./assistant.env
        required: true
    environment:
      ASKU_REDIS_URL: redis://redis:6379/1
      ASKU_TENANTS_FILE: /config/tenants.json
      ASKU_TRUSTED_PROXY_HOPS: "1"
      ASKU_UCP_AGENT_PROFILE_URL: https://scoutelle.com/.well-known/ucp
    volumes:
      - ./assistant-tenants.json:/config/tenants.json:ro,z
    restart: unless-stopped
    depends_on:
      redis:
        condition: service_healthy
```

The image runs as a non-root user on port 8000, so Scoutelle's `*hardened` settings
(`no-new-privileges`, all capabilities dropped) apply unchanged.

`assistant.env` (keep it out of git):

```bash
# Gemini on Vertex AI (billed to the GCP project, so trial and startup credits apply)...
ASKU_GCP_PROJECT=your-project
ASKU_GCP_LOCATION=global
GOOGLE_APPLICATION_CREDENTIALS=/config/gcp-key.json   # only off Google Cloud; mount the file too
# ...or, for a first test, an AI Studio key instead:
# ASKU_GEMINI_API_KEY=...
ASKU_BUYER_COUNTRY=GE
```

`assistant-tenants.json`: one tenant for Scoutelle (see `packages/server/tenants.example.json`), with
`"store_domain": "scoutelle.com"` and `"allowed_origins": ["https://scoutelle.com"]`.

## 3. Route `/assistant/` in Scoutelle's Nginx

Add to the `server` block that serves the site. The trailing slashes strip the `/assistant`
prefix; the chat stream must not be buffered.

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
Nginx saw it (with `ASKU_TRUSTED_PROXY_HOPS=1`). If Scoutelle is behind Cloudflare, use
`$http_cf_connecting_ip` instead.

## 4. Embed it on the storefront

```html
<script src="/assistant/widget/loader.js" data-key="pk_live_scoutelle" async></script>
```

The loader works out the API (`/assistant`) from its own URL, so no other attribute is needed.
Everything is same-origin, so no CORS setup is required.

## 5. Check

```bash
docker compose up -d assistant
curl https://scoutelle.com/assistant/v1/health                       # {"status":"ok"}
curl -I https://scoutelle.com/assistant/widget/loader.js             # 200, max-age=300
```

Then open the site, click the launcher and send a message. An `error` event in the stream usually
means Gemini isn't configured or the model id isn't available; see
`docker compose logs assistant`.
