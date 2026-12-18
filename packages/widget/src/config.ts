/**
 * Configuration. The embed carries only the publishable key (and, for development, the API origin);
 * everything else is the tenant's widget settings from the AgentSKU dashboard, served by
 * GET /v1/config. The server validates settings on save; they are checked again here so a bad
 * response can never inject markup, script URLs or CSS.
 */

import type { PageContext, PublicConfig } from "./protocol";

export type Mode = "dark" | "light" | "auto";
export type Position = "bottom-right" | "bottom-left";
export type MobileMode = "sheet" | "fullscreen";

/** What the <script> tag says. */
export interface EmbedOptions {
	key: string;
	apiBase: string;
}

export interface WidgetConfig extends EmbedOptions {
	store: string;
	name: string;
	locale: string;
	appearance: {
		mode: Mode;
		/** A solid brand color replacing the AgentSKU gradient, or null for the default palette. */
		accent: string | null;
		position: Position;
		offsetBottom: string;
		mobileMode: MobileMode;
	};
	branding: {
		logoUrl: string | null;
		launcherIconUrl: string | null;
		showPoweredBy: boolean;
	};
	content: LocalizedContent & {
		/** The greeting and prompts in other languages, by ISO 639 code. */
		locales: Record<string, LocalizedContent>;
	};
	supportUrl: string | null;
}

export const DEFAULT_API = "https://api.agentsku.dev";

/** `url` if it is an absolute https:// URL without credentials, else null. */
export function safeUrl(url: unknown): string | null {
	if (typeof url !== "string" || url.length > 2048) return null;
	try {
		const parsed = new URL(url);
		if (parsed.protocol !== "https:" || parsed.username || parsed.password) return null;
		return parsed.href;
	} catch {
		return null;
	}
}

/** `url` if it is https://, or http:// on localhost (for local API development), else null. */
export function safeApiBase(url: unknown): string | null {
	if (typeof url !== "string") return null;
	try {
		const parsed = new URL(url);
		const local = ["localhost", "127.0.0.1"].includes(parsed.hostname);
		if (parsed.protocol !== "https:" && !(local && parsed.protocol === "http:")) return null;
		return parsed.origin + parsed.pathname.replace(/\/+$/, "");
	} catch {
		return null;
	}
}

/** The AgentSKU Assistant mark, served next to the widget (a mask shape; color comes from CSS). */
export function markUrl(apiBase: string): string {
	return `${apiBase}/widget/assistant-mark.svg`;
}

/**
 * The embed options a <script data-key> tag declares. The API is `data-api` when given; otherwise
 * it is where the loader itself is served from (`…/widget/loader.js` → `…`), since the API serves
 * the widget; otherwise the AgentSKU API.
 */
export function embedOptions(dataset: DOMStringMap, scriptSrc?: string): EmbedOptions {
	const served = scriptSrc?.match(/^(.*)\/widget\/loader\.js(?:[?#].*)?$/)?.[1];
	return {
		key: (dataset.key ?? "").trim().slice(0, 128),
		apiBase: safeApiBase(dataset.api) ?? safeApiBase(served) ?? DEFAULT_API,
	};
}

const HEX = /^#[0-9a-f]{6}$/i;
const LOCALE = /^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$/;

function oneOf<T extends string>(value: unknown, allowed: readonly T[], fallback: T): T {
	return allowed.includes(value as T) ? (value as T) : fallback;
}

function text(value: unknown, max: number): string {
	return typeof value === "string" ? value.trim().slice(0, max) : "";
}

/** The greeting and starter prompts in one language. */
export interface LocalizedContent {
	greeting: string;
	starterPrompts: string[];
}

/** One language's greeting and starter prompts, each value checked. */
function localized(value: unknown): LocalizedContent {
	const c = (value && typeof value === "object" ? value : {}) as Partial<
		Record<keyof LocalizedContent, unknown>
	>;
	return {
		greeting: text(c.greeting, 160),
		starterPrompts: Array.isArray(c.starterPrompts)
			? c.starterPrompts
					.filter((p): p is string => typeof p === "string" && p.trim() !== "")
					.slice(0, 4)
					.map((p) => p.trim().slice(0, 120))
			: [],
	};
}

/** The widget config: embed options plus the tenant's settings, each value checked. */
export function resolveConfig(embed: EmbedOptions, remote: PublicConfig | null): WidgetConfig {
	const a = remote?.appearance;
	const b = remote?.branding;
	const c = remote?.content;
	const offset = Number(a?.offsetBottom);
	return {
		...embed,
		store: text(remote?.store, 253).toLowerCase(),
		name: text(remote?.name, 60),
		locale: typeof remote?.locale === "string" && LOCALE.test(remote.locale) ? remote.locale : "en",
		appearance: {
			mode: oneOf(a?.mode, ["dark", "light", "auto"], "dark"),
			accent: typeof a?.accent === "string" && HEX.test(a.accent) ? a.accent : null,
			position: oneOf(a?.position, ["bottom-right", "bottom-left"], "bottom-right"),
			offsetBottom: `${Number.isFinite(offset) && a?.offsetBottom !== undefined ? Math.min(Math.max(offset, 0), 240) : 20}px`,
			mobileMode: oneOf(a?.mobileMode, ["sheet", "fullscreen"], "sheet"),
		},
		branding: {
			logoUrl: safeUrl(b?.logoUrl),
			launcherIconUrl: safeUrl(b?.launcherIconUrl),
			showPoweredBy: b?.showPoweredBy !== false,
		},
		content: {
			...localized(c),
			locales: Object.fromEntries(
				Object.entries(c?.locales && typeof c.locales === "object" ? c.locales : {})
					.filter(([code]) => /^[a-z]{2,3}$/.test(code))
					.slice(0, 10)
					.map(([code, value]) => [code, localized(value)]),
			),
		},
		supportUrl: safeUrl(remote?.support?.url),
	};
}

/** [r, g, b] in 0–255 for a #rgb or #rrggbb color, or null for anything else. */
export function parseRgb(value: string): [number, number, number] | null {
	const hex = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(value.trim())?.[1];
	if (!hex) return null;
	const full = hex.length === 3 ? [...hex].map((ch) => ch + ch).join("") : hex;
	return [0, 2, 4].map((i) => Number.parseInt(full.slice(i, i + 2), 16)) as [
		number,
		number,
		number,
	];
}

/** WCAG relative luminance of an sRGB color. */
export function luminance([r, g, b]: [number, number, number]): number {
	const lin = (ch: number) => {
		const s = ch / 255;
		return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
	};
	return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
}

/** WCAG contrast ratio between two colors; 1 when either can't be parsed. */
export function contrast(a: string, b: string): number {
	const ra = parseRgb(a);
	const rb = parseRgb(b);
	if (!ra || !rb) return 1;
	const [hi, lo] = [luminance(ra), luminance(rb)].sort((x, y) => y - x) as [number, number];
	return (hi + 0.05) / (lo + 0.05);
}

export const ICE_WHITE = "#ffffff";
export const MIDNIGHT_INK = "#060911";

/** The text color with the higher contrast on `background`: Ice White or Midnight Ink. */
export function onColor(background: string): string {
	return contrast(background, ICE_WHITE) >= contrast(background, MIDNIGHT_INK)
		? ICE_WHITE
		: MIDNIGHT_INK;
}

const PAGE_ID = /^[A-Za-z0-9_.:/-]{1,256}$/;
const STORE = /^[a-z0-9.-]{1,253}$/;

/** A host's setContext argument as the server accepts it: id-shaped strings only, else dropped. */
export function pageContext(raw: unknown): PageContext | null {
	if (!raw || typeof raw !== "object") return null;
	const { productId, variantId, storeDomain } = raw as Record<string, unknown>;
	const id = (v: unknown) => (typeof v === "string" && PAGE_ID.test(v) ? v : null);
	const page: PageContext = {
		productId: id(productId),
		variantId: id(variantId),
		storeDomain: typeof storeDomain === "string" && STORE.test(storeDomain) ? storeDomain : null,
	};
	return page.productId ? page : null;
}
