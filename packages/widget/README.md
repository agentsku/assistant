# AgentSKU Assistant widget

The shopper-facing half of AgentSKU Assistant: a Shadow DOM shopping assistant for any UCP
storefront, embedded with one line and configured entirely from the AgentSKU dashboard.

## Embed

```html
<script src="https://cdn.agentsku.dev/loader.js" data-key="pk_live_scoutelle" async></script>
```

That's all a merchant adds. `loader.js` (≈3 KB gz) fetches the tenant's widget settings from
`GET /v1/config` (allowed only from the tenant's origins), paints the launcher, exposes a queueing
`window.AgentSKU` and lazy-loads the widget bundle (≈81 KB gz, React included) on hover, focus,
click or idle. If the key isn't enabled for the site, nothing renders.

Appearance (dark / light / auto, an optional brand accent, position, mobile mode), branding (logo,
launcher icon, "Powered by") and content (greeting, starter prompts) are the tenant's
`WidgetSettings` on the server; see `packages/server/README.md`.

### Default look

The AgentSKU palette: Deep Slate canvas, Night Surface tiles, Midnight Ink header, Ice White / Mist
text, Cool Silver metadata, and the Electric Cyan → Emerald Mint gradient on the launcher, send,
add-to-cart and discount badges. Light mode uses the deeper `#0096B4 → #00A870` gradient. A
merchant accent replaces the gradient with one solid color; text on it is chosen by WCAG contrast.

### Integrating with the host page

```js
AgentSKU.open();                          // also close(), toggle(), reset()
AgentSKU.send("Do the 530s run small?");

// Take over the default action: SPA routing, or the store's own cart.
AgentSKU.on("product_click", ({ product }, event) => {
  event.preventDefault();
  router.navigate(new URL(product.url).pathname);
});
AgentSKU.on("add_to_cart", ({ variant }, event) => {
  event.preventDefault();
  cart.add(variant.variantId, variant.quantity);
});
```

Events: `open`, `close`, `message_sent`, `product_click`, `add_to_cart`. They also bubble from
`<agentsku-assistant>` as cancelable `asku:*` DOM events. Without a handler, "View" opens the
store's canonical product URL and "Add to cart" asks the API for the best checkout handoff.

## Develop

```bash
pnpm install
pnpm dev          # playground at :3000 with a mock API: ?open&ask=..., ?mode=light, ?accent=e11d48, ?lang=ka
                  # or a real server: ?live&api=http://localhost:8000&key=pk_test_local
pnpm verify       # biome + tsc + vitest
pnpm build        # dist/embed: loader.js, widget.[hash].js (+ .gz); fails over the size budgets
```

## Layout

```
src/
├── loader.ts          <5 KB facade: config fetch, launcher, queueing window.AgentSKU, lazy load
├── embed.tsx          widget bundle entry: mounts the element, binds the API, replays the queue
├── element.ts         <agentsku-assistant> Web Component (closed shadow root, cancelable events)
├── Widget.tsx         launcher, panel, thread, composer, card actions
├── config.ts          embed options + tenant settings, re-validated; WCAG contrast
├── theme.ts           the AgentSKU palette → :host CSS custom properties
├── shadow.ts          Tailwind v4 @property → :host adaptation, adoptedStyleSheets
├── api/               HTTP transport and incremental SSE parser
├── state/             chat reducer and sessionStorage persistence
├── cards/             card registry + product, size, review, support cards
└── components/        Panel (modal / bottom sheet), Thread, Composer, RichText...
```
