# AgentSKU Assistant widget

The shopper-facing half of AgentSKU Assistant: a Shadow DOM shopping assistant for any UCP
storefront, embedded with one line and configured entirely from the AgentSKU dashboard.

## Embed

```html
<script src="https://shop.example/assistant/widget/loader.js" data-key="pk_live_..." async></script>
```

That's all a merchant adds. The API serves the widget files, so the loader finds the API from its
own URL (`…/widget/loader.js` → `…`); `data-api` overrides it. `loader.js` (≈3 KB gz) fetches the tenant's widget settings from
`GET /v1/config` (allowed only from the tenant's origins), paints the launcher, exposes a queueing
`window.AgentSKU` and lazy-loads the widget bundle (≈81 KB gz, React included) on hover, focus,
click or idle. If the key isn't enabled for the site, nothing renders.

Appearance (dark / light / auto, an optional brand accent, position, mobile mode), branding (logo,
launcher icon, "Powered by") and content (greeting, starter prompts) are the tenant's
`WidgetSettings` on the server; see `packages/server/README.md`.

### Default look

The launcher is the AgentSKU Assistant mark (the AgentSKU mark with an AI sparkle) in the
cyan → mint gradient on a Midnight Ink disc, as on the AgentSKU avatar. The mark is one SVG served at
`/widget/assistant-mark.svg` and drawn with a CSS mask, so it takes any fill: with a merchant accent
the disc becomes the accent and the mark white or ink by contrast. A `launcher_icon_url` replaces it.

The AgentSKU palette: Deep Slate canvas, Night Surface tiles, Midnight Ink header, Ice White / Mist
text, Cool Silver metadata, and the Electric Cyan → Emerald Mint gradient on the launcher, send,
add-to-cart and discount badges. Light mode uses the deeper `#0096B4 → #00A870` gradient. A
merchant accent replaces the gradient with one solid color; text on it is chosen by WCAG contrast.

### Integrating with the host page

```js
AgentSKU.open();                          // also close(), toggle(), reset()
AgentSKU.send("Do the 530s run small?");

// On a product page: "does this run small?" then means this product. Ids only (letters, digits,
// _ . : / -); add storeDomain for a partner store's product, and pass null to clear it.
AgentSKU.setContext({ productId: "runner-530", variantId: "runner-530-43" });

// Take over the default action: SPA routing, or the store's own cart.
AgentSKU.on("product_click", ({ product }, event) => {
  event.preventDefault();
  router.navigate(new URL(product.url).pathname);
});
AgentSKU.on("add_to_cart", ({ variant }, event) => {
  event.preventDefault();
  cart.add(variant.variantId, variant.quantity);
});
// Buttons on generic cards from server plugins, e.g. { kind: "host", name: "book_fitting" }.
AgentSKU.on("card_action", ({ card, action }, event) => {
  if (action.name === "book_fitting") {
    event.preventDefault();
    booking.open(card.id);
  }
});
```

Events: `open`, `close`, `message_sent`, `product_click`, `add_to_cart`, `card_action`. They also
bubble from `<agentsku-assistant>` as cancelable `asku:*` DOM events. Without a handler, "View"
opens the store's canonical product URL, "Add to cart" asks the API for the best checkout handoff,
and a card action follows its link (`link`) or sends its text as the shopper's message
(`message`); `host` actions do nothing unless the host handles them.

### Generic cards

```mermaid
flowchart LR
    sse["SSE stream"] --> parser{"event type in<br/>EVENT_TYPES?"}
    parser -- no --> drop["dropped"]
    parser -- yes --> reducer["chat reducer"]
    reducer -->|"type in CARD_TYPES"| registry["cards/registry.ts"]
    registry --> renderer["ProductCards · SizeAdvice · Review ·<br/>Support · GenericCard"]
    renderer -->|"button click"| host{"host card_action<br/>preventDefault()?"}
    host -- yes --> handled["host handles it"]
    host -- no --> default["open https link<br/>or send message"]
```

The server's `card` event (title, subtitle, image, badges, label/value fields, body, up to three
actions, sources) lets any server tool, including plugins, show structured results without a
widget release. Its text goes through `RichText` and its URLs through `safeUrl`, like every other
card.

## Develop

```bash
pnpm install
pnpm dev          # playground at :3000 with a mock API: ?open&ask=..., ?mode=light, ?accent=e11d48, ?lang=ka
                  # or a real server: ?live&api=http://localhost:8000&key=pk_test_local
pnpm verify       # biome + tsc + vitest
pnpm build        # dist/embed: loader.js, widget.[hash].js (+ .gz); fails over the size budgets
                  # (the root Dockerfile runs this and the API serves the files at /widget/)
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
├── cards/             Card parts (Card.Root, Card.Media...), the registry, and one card per event
└── components/        Panel (modal / bottom sheet), Thread, Composer, RichText...
```
