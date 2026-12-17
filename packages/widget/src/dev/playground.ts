import { createStub } from "../boot";
import { safeApiBase } from "../config";
import { installMockApi } from "./mock-api";

/**
 * Playground: ?live&api=http://localhost:8000&key=pk_test_local talks to a real server; otherwise a
 * mock API streams SSE. ?mode=light|dark|auto, ?accent=ff5500 and ?lang=ka set the mock tenant's
 * settings; ?open and ?ask=... drive the widget for screenshots.
 */
const params = new URLSearchParams(location.search);
const live = params.has("live");
if (!live) installMockApi();
const lang = params.get("lang");
if (lang) document.documentElement.lang = lang;

window.AgentSKU = createStub({
	embed: {
		key: params.get("key") ?? "pk_test_local",
		apiBase:
			safeApiBase(params.get("api")) ??
			(live ? "http://localhost:8000" : "https://api.agentsku.dev"),
	},
	remote: null,
	launcher: null,
});
window.AgentSKU.on("product_click", (detail, event) => {
	console.info("[host] product_click", detail);
	event.preventDefault();
});

await import("../embed");
if (params.has("open")) window.AgentSKU.open();
const ask = params.get("ask");
if (ask) window.AgentSKU.send(ask);
