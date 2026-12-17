/**
 * The AgentSKU palette as :host CSS custom properties.
 *
 * Dark is the default: Deep Slate canvas, Night Surface tiles, Midnight Ink header, Ice White and
 * Mist text, Cool Silver metadata, and the Electric Cyan → Emerald Mint gradient kept for the few
 * key highlights (launcher, send, add to cart, discounts). On light backgrounds the gradient uses
 * its deeper ends so it doesn't wash out. A merchant accent from the dashboard replaces the gradient
 * with one solid color; text on it is chosen by WCAG contrast.
 */
import { contrast, type Mode, onColor, type WidgetConfig } from "./config";

/** The gradient runs cyan → mint, rising ~18° left to right. */
const ANGLE = "72deg";

export const PALETTE = {
	dark: {
		start: "#00F2FE",
		end: "#00F5A0",
		surface: "#0B0F19",
		header: "#060911",
		raised: "#101626",
		fg: "#FFFFFF",
		fg2: "#E6EDF7",
		muted: "#94A3B8",
		line: "rgb(148 163 184 / 0.16)",
	},
	light: {
		start: "#0096B4",
		end: "#00A870",
		surface: "#FFFFFF",
		header: "#F7F9FC",
		raised: "#F3F6FA",
		fg: "#0B0F19",
		fg2: "#1E293B",
		muted: "#526077",
		line: "rgb(11 15 25 / 0.10)",
	},
} as const;

/** True for dark mode, or auto mode on a dark-preferring system. */
export function prefersDark(mode: Mode): boolean {
	if (mode !== "auto") return mode === "dark";
	return typeof matchMedia === "function" && matchMedia("(prefers-color-scheme: dark)").matches;
}

/** The launcher/CTA fill and the text on it. Shared with the loader so the swap is invisible. */
export function brand(accent: string | null, dark: boolean): { fill: string; on: string } {
	if (accent) return { fill: accent, on: onColor(accent) };
	const p = dark ? PALETTE.dark : PALETTE.light;
	return { fill: `linear-gradient(${ANGLE}, ${p.start}, ${p.end})`, on: onColor(p.start) };
}

/** Every theme token for `config` as CSS custom properties. */
export function themeVars(config: WidgetConfig, dark: boolean): Record<string, string> {
	const p = dark ? PALETTE.dark : PALETTE.light;
	const { fill, on } = brand(config.appearance.accent, dark);
	const accent = config.appearance.accent ?? p.start;
	return {
		"--asku-brand": fill,
		"--asku-on-brand": on,
		"--asku-accent": accent,
		"--asku-on-accent": onColor(accent),
		"--asku-accent-text":
			contrast(accent, p.surface) >= 4.5 ? accent : `color-mix(in srgb, ${accent} 55%, ${p.fg})`,
		"--asku-surface": p.surface,
		"--asku-header": p.header,
		"--asku-raised": p.raised,
		"--asku-fg": p.fg,
		"--asku-fg-2": p.fg2,
		"--asku-muted": p.muted,
		"--asku-line": p.line,
		"--asku-offset-bottom": config.appearance.offsetBottom,
		"color-scheme": dark ? "dark" : "light",
	};
}

/** Apply `vars` to an element's inline style. */
export function applyVars(el: HTMLElement, vars: Record<string, string>): void {
	for (const [name, value] of Object.entries(vars)) el.style.setProperty(name, value);
}
