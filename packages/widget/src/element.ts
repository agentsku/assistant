import { createElement, createRef } from "react";
import { createRoot, type Root } from "react-dom/client";
import { HttpTransport } from "./api/client";
import { type EmbedOptions, resolveConfig, type WidgetConfig } from "./config";
import type { PublicConfig } from "./protocol";
import { adaptForShadow, adoptStyles } from "./shadow";
import { applyVars, prefersDark, themeVars } from "./theme";
import { type Emit, Widget, type WidgetController } from "./Widget";
import css from "./widget.css?inline";

export const TAG = "agentsku-assistant";

let shadowCss: string | null = null;
/** The widget stylesheet, adapted for shadow roots once per page. */
export function widgetCss(): string {
	shadowCss ??= adaptForShadow(css);
	return shadowCss;
}

/**
 * <agentsku-assistant>: the widget as a Web Component. Styles live in its (closed) shadow root; it
 * talks to the page only through cancelable `asku:*` CustomEvents and its controller methods.
 */
export class AgentSKUElement extends HTMLElement {
	private root: Root | null = null;
	private shadow: ShadowRoot | null = null;
	private container: HTMLDivElement | null = null;
	private controller = createRef<WidgetController>();
	private pending: ((c: WidgetController) => void)[] = [];
	config: WidgetConfig | null = null;

	/**
	 * Render for `embed` with the tenant's settings: `remote` when the loader already fetched them,
	 * else fetched here. Returns false (and renders nothing) when the key isn't enabled for this site.
	 */
	async mount(embed: EmbedOptions, remote: PublicConfig | null = null): Promise<boolean> {
		const settings = remote ?? (await new HttpTransport(embed.apiBase, embed.key).config());
		if (!settings) return false;
		this.render(resolveConfig(embed, settings));
		return true;
	}

	/** Run `fn` with the controller as soon as the widget has rendered. */
	withController(fn: (c: WidgetController) => void): void {
		if (this.controller.current) fn(this.controller.current);
		else this.pending.push(fn);
	}

	/** The shadow root, also when it is closed (for tests and tooling inside this bundle). */
	get surface(): ShadowRoot | null {
		return this.shadow;
	}

	private render(config: WidgetConfig): void {
		this.config = config;
		if (!this.shadow) {
			this.shadow = this.attachShadow({ mode: "closed" });
			adoptStyles(this.shadow, widgetCss());
			this.container = document.createElement("div");
			this.shadow.append(this.container);
		}
		this.root ??= createRoot(this.container as HTMLDivElement);
		applyVars(this, themeVars(config, prefersDark(config.appearance.mode)));
		const emit: Emit = (name, detail) =>
			this.dispatchEvent(
				new CustomEvent(`asku:${name}`, {
					detail,
					bubbles: true,
					composed: true,
					cancelable: true,
				}),
			);
		this.root.render(
			createElement(Widget, {
				config,
				transport: new HttpTransport(config.apiBase, config.key),
				emit,
				ref: (controller: WidgetController | null) => {
					(this.controller as { current: WidgetController | null }).current = controller;
					if (controller) for (const fn of this.pending.splice(0)) fn(controller);
				},
			}),
		);
	}

	connectedCallback(): void {
		if (!this.root && this.config) this.render(this.config);
	}

	/** Unmount only if still detached after a microtask, so moving the element keeps its state. */
	disconnectedCallback(): void {
		queueMicrotask(() => {
			if (this.isConnected) return;
			this.root?.unmount();
			this.root = null;
		});
	}
}

export function defineElement(): void {
	if (!customElements.get(TAG)) customElements.define(TAG, AgentSKUElement);
}
