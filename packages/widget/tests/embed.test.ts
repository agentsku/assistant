import { afterEach, describe, expect, it, vi } from "vitest";
import { createStub } from "../src/boot";

afterEach(() => {
	document.body.innerHTML = "";
	delete window.AgentSKU;
	vi.unstubAllGlobals();
	vi.resetModules();
});

describe("boot stub", () => {
	it("queues calls and listeners before the widget loads", () => {
		const api = createStub({
			embed: { key: "k", apiBase: "https://api.test" },
			remote: null,
			launcher: null,
		});
		api.open();
		api.send("hello");
		const listener = vi.fn();
		const off = api.on("open", listener);
		expect(api._q).toEqual([
			["open", []],
			["send", ["hello"]],
		]);
		expect(api._l.open).toEqual([listener]);
		off();
		expect(api._l.open).toEqual([]);
	});
});

describe("embed", () => {
	it("mounts the element, swaps the launcher and replays queued calls", async () => {
		const fetchMock = vi.fn(async (url: string) => {
			if (url.includes("/v1/config")) {
				return new Response(
					JSON.stringify({
						store: "shop.example",
						name: "Remote Shop",
						locale: "en",
						appearance: {
							mode: "dark",
							accent: "#ff0000",
							position: "bottom-right",
							offsetBottom: 20,
							mobileMode: "sheet",
						},
						branding: { logoUrl: null, launcherIconUrl: null, showPoweredBy: true },
						content: { greeting: "", starterPrompts: [] },
						support: null,
					}),
					{ status: 200, headers: { "content-type": "application/json" } },
				);
			}
			return new Response("{}", { status: 500 });
		});
		vi.stubGlobal("fetch", fetchMock);
		const launcher = document.createElement("agentsku-launcher");
		document.body.append(launcher);
		const api = createStub({
			embed: { key: "pk_test_shop", apiBase: "https://api.agentsku.dev" },
			remote: null,
			launcher,
		});
		const cancelled = vi.fn((_detail: unknown, event: { preventDefault(): void }) =>
			event.preventDefault(),
		);
		api.on("product_click", cancelled);
		const opened = vi.fn();
		api.on("open", opened);
		api.open();
		api.setContext({ productId: "runner-530" });
		expect(api._q.map(([method]) => method)).toEqual(["open", "setContext"]);
		window.AgentSKU = api;

		const { start } = await import("../src/embed");
		const element = await start();
		if (!element) throw new Error("not mounted");
		const shadow = () => element.surface;

		await vi.waitFor(() => expect(api._ready).toBe(true));
		expect(api._q).toEqual([]);
		expect(document.querySelector("agentsku-launcher")).toBeNull();
		expect(shadow()?.querySelector('[role="dialog"]')).toBeTruthy();
		expect(shadow()?.textContent).toContain("Remote Shop");
		expect(element.style.getPropertyValue("--asku-brand")).toBe("#ff0000");
		expect(element.shadowRoot).toBeNull();
		expect(opened).toHaveBeenCalledTimes(1);
		expect(fetchMock.mock.calls[0]?.[0]).toBe(
			"https://api.agentsku.dev/v1/config?key=pk_test_shop",
		);

		api.close();
		await vi.waitFor(() => expect(shadow()?.querySelector('[role="dialog"]')).toBeNull());
		expect(api._q).toEqual([]);

		const notCancelled = element.dispatchEvent(
			new CustomEvent("asku:product_click", { detail: {}, cancelable: true }),
		);
		expect(cancelled).toHaveBeenCalled();
		expect(notCancelled).toBe(false);
	});

	it("renders nothing when the key is not enabled for this site", async () => {
		vi.stubGlobal(
			"fetch",
			vi.fn(async () => new Response("{}", { status: 403 })),
		);
		window.AgentSKU = createStub({
			embed: { key: "pk_test_other", apiBase: "https://api.agentsku.dev" },
			remote: null,
			launcher: null,
		});
		const { start } = await import("../src/embed");
		expect(await start()).toBeNull();
		expect(document.querySelector("agentsku-assistant")).toBeNull();
	});
});
