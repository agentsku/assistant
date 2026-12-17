import type { EmbedOptions } from "./config";
import type { PublicConfig } from "./protocol";

/** The calls window.AgentSKU accepts before and after the widget loads. */
export type Method = "open" | "close" | "toggle" | "send" | "reset";

/**
 * A host listener. `event.preventDefault()` on product_click or add_to_cart tells the widget the
 * host handled it (SPA routing, its own cart), so the default navigation or checkout is skipped.
 */
export type Listener = (detail: unknown, event: { preventDefault(): void }) => void;

/** window.AgentSKU: a stub from the loader that queues calls, later bound to the real widget. */
export interface AgentSKUApi {
	open(): void;
	close(): void;
	toggle(): void;
	send(text: string): void;
	reset(): void;
	/** Subscribe to open, close, message_sent, product_click or add_to_cart; returns unsubscribe. */
	on(event: string, listener: Listener): () => void;
	/** Loader internals the widget bundle takes over. */
	_q: [Method, unknown[]][];
	_l: Record<string, Listener[]>;
	_boot: { embed: EmbedOptions; remote: PublicConfig | null; launcher: HTMLElement | null };
	_ready?: boolean;
}

declare global {
	interface Window {
		AgentSKU?: AgentSKUApi;
	}
}

export const METHODS: Method[] = ["open", "close", "toggle", "send", "reset"];

/** A queueing stub: every call is recorded until the widget binds the real implementation. */
export function createStub(boot: AgentSKUApi["_boot"]): AgentSKUApi {
	const api = { _q: [], _l: {}, _boot: boot } as unknown as AgentSKUApi;
	for (const method of METHODS) {
		(api as unknown as Record<string, unknown>)[method] = (...args: unknown[]) => {
			api._q.push([method, args]);
		};
	}
	api.on = (event, listener) => {
		const list = api._l[event] ?? [];
		api._l[event] = list;
		list.push(listener);
		return () => {
			const i = list.indexOf(listener);
			if (i !== -1) list.splice(i, 1);
		};
	};
	return api;
}
