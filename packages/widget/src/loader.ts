/**
 * loader.js: the only script a merchant embeds, with just their publishable key.
 *
 * It fetches the tenant's widget settings (edited in the AgentSKU dashboard), then paints the
 * launcher in its own shadow root with the right fill and position. The launcher is fixed-position,
 * so painting it after that small request shifts no layout and never touches LCP. It exposes a
 * queueing window.AgentSKU, hands the settings to the widget bundle (no second request) and
 * lazy-loads that bundle on hover, focus, click or browser idle. No React; must stay under 5 KB gz.
 */
import { createStub } from "./boot";
import { embedOptions, resolveConfig } from "./config";
import type { PublicConfig } from "./protocol";
import { adoptStyles } from "./shadow";
import { brand, prefersDark } from "./theme";

declare const __WIDGET_FILE__: string;

const ICON =
	'<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12Z"/><path d="M8.5 11h.01M12 11h.01M15.5 11h.01"/></svg>';

async function boot(): Promise<void> {
	if (window.AgentSKU?._boot) return;
	const script = document.currentScript as HTMLScriptElement | null;
	const scriptSrc = script?.src || location.href;
	const embed = embedOptions(script?.dataset ?? {});
	const api = createStub({ embed, remote: null, launcher: null });
	window.AgentSKU = api;
	if (!embed.key) {
		console.warn("[AgentSKU] missing data-key");
		return;
	}

	let remote: PublicConfig;
	try {
		const response = await fetch(
			`${embed.apiBase}/v1/config?key=${encodeURIComponent(embed.key)}`,
			{ credentials: "omit" },
		);
		if (!response.ok) throw new Error(`HTTP ${response.status}`);
		remote = (await response.json()) as PublicConfig;
	} catch (error) {
		console.warn("[AgentSKU] not enabled for this site:", error);
		return;
	}
	api._boot.remote = remote;
	const config = resolveConfig(embed, remote);
	const fill = brand(config.appearance.accent, prefersDark(config.appearance.mode));

	const host = document.createElement("agentsku-launcher");
	const shadow = host.attachShadow({ mode: "closed" });
	const side = config.appearance.position === "bottom-left" ? "left" : "right";
	adoptStyles(
		shadow,
		`:host{all:initial}button{position:fixed;${side}:20px;bottom:calc(${config.appearance.offsetBottom} + env(safe-area-inset-bottom));z-index:2147483000;width:56px;height:56px;border:0;border-radius:50%;padding:0;display:grid;place-items:center;overflow:hidden;cursor:pointer;background:${fill.fill};color:${fill.on};box-shadow:0 10px 15px -3px rgb(0 0 0/.3),0 4px 6px -4px rgb(0 0 0/.3)}img{width:100%;height:100%;object-fit:cover}`,
	);
	const button = document.createElement("button");
	button.type = "button";
	button.setAttribute("aria-label", "Open shopping assistant");
	const icon = config.branding.launcherIconUrl;
	if (icon) {
		const img = document.createElement("img");
		img.src = icon;
		img.alt = "";
		button.append(img);
	} else {
		button.innerHTML = ICON;
	}
	shadow.append(button);
	api._boot.launcher = host;

	let loading = false;
	const load = () => {
		if (loading) return;
		loading = true;
		const el = document.createElement("script");
		el.src = new URL(__WIDGET_FILE__, scriptSrc).href;
		el.async = true;
		el.crossOrigin = "anonymous";
		document.head.append(el);
	};
	button.addEventListener("click", () => {
		api.open();
		load();
	});
	button.addEventListener("pointerenter", load, { once: true });
	button.addEventListener("focus", load, { once: true });

	const idle = () =>
		"requestIdleCallback" in window
			? requestIdleCallback(load, { timeout: 4000 })
			: setTimeout(load, 2500);
	if (document.readyState === "complete") idle();
	else addEventListener("load", idle, { once: true });

	const mount = () => document.body.append(host);
	if (document.body) mount();
	else addEventListener("DOMContentLoaded", mount, { once: true });
}

void boot();
