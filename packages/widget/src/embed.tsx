/**
 * widget.[hash].js: lazy-loaded by loader.js. Defines <agentsku-assistant>, mounts it with the
 * settings the loader fetched, swaps out the placeholder launcher, binds window.AgentSKU to the real
 * controller and replays the calls queued before it loaded.
 */
import { createStub, METHODS, type Method } from "./boot";
import { embedOptions, pageContext } from "./config";
import { AgentSKUElement, defineElement, TAG } from "./element";

const EVENTS = ["open", "close", "message_sent", "product_click", "add_to_cart", "card_action"];

export async function start(): Promise<AgentSKUElement | null> {
	defineElement();
	const api =
		window.AgentSKU ??
		createStub({
			embed: embedOptions(
				(document.currentScript as HTMLScriptElement | null)?.dataset ?? {},
				(document.currentScript as HTMLScriptElement | null)?.src,
			),
			remote: null,
			launcher: null,
		});
	window.AgentSKU = api;
	const existing = document.querySelector(TAG);
	if (existing instanceof AgentSKUElement) return existing;

	const element = document.createElement(TAG) as AgentSKUElement;
	for (const name of EVENTS) {
		element.addEventListener(`asku:${name}`, (event) => {
			const detail = (event as CustomEvent).detail;
			for (const listener of [...(api._l[name] ?? [])]) {
				try {
					listener(detail, event);
				} catch (error) {
					console.error("[AgentSKU] listener failed", error);
				}
			}
		});
	}
	document.body.append(element);
	if (!(await element.mount(api._boot.embed, api._boot.remote))) {
		element.remove();
		console.warn("[AgentSKU] not enabled for this site");
		return null;
	}

	element.withController(() => {
		api._boot.launcher?.remove();
		const call = (method: Method, args: unknown[]) =>
			element.withController((controller) =>
				method === "send"
					? controller.send(String(args[0] ?? ""))
					: method === "setContext"
						? controller.setContext(pageContext(args[0]))
						: controller[method](),
			);
		for (const method of METHODS) {
			(api as unknown as Record<string, unknown>)[method] = (...args: unknown[]) =>
				call(method, args);
		}
		for (const [method, args] of api._q.splice(0)) call(method, args);
		api._ready = true;
	});
	return element;
}

void start();
