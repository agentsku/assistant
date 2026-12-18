/**
 * The AgentSKU palette as :host CSS custom properties.
 *
 * Dark is the default: Deep Slate canvas, Night Surface tiles, Midnight Ink header, Ice White and
 * Mist text, Cool Silver metadata, and the Electric Cyan → Emerald Mint gradient kept for the few
 * key highlights (launcher, send, add to cart, discounts). On light backgrounds the gradient uses
 * its deeper ends so it doesn't wash out. A merchant accent from the dashboard replaces the gradient
 * with one solid color; text on it is chosen by WCAG contrast. Positive, caution and negative are
 * the status colors (sentiment, pros and cons, errors), each readable as text on its mode's surface.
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
		positive: "#34D399",
		caution: "#FBBF24",
		negative: "#FB7185",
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
		positive: "#047857",
		caution: "#B45309",
		negative: "#BE123C",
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

/**
 * The launcher: by default the AgentSKU avatar look (a Midnight Ink disc, the neon gradient
 * Assistant mark, a faint cyan glow at the brand's 15% opacity) in both modes, since the disc is
 * its own dark background. A merchant accent fills the disc instead, with a contrast-picked mark.
 */
export function launcher(accent: string | null): {
	background: string;
	mark: string;
	fg: string;
	shadow: string;
} {
	if (accent) {
		const on = onColor(accent);
		return {
			background: accent,
			mark: on,
			fg: on,
			shadow: "0 10px 15px -3px rgb(0 0 0 / 0.3), 0 4px 6px -4px rgb(0 0 0 / 0.3)",
		};
	}
	const p = PALETTE.dark;
	return {
		background: p.header,
		mark: `linear-gradient(${ANGLE}, ${p.start}, ${p.end})`,
		fg: p.fg2,
		shadow:
			"0 0 0 1px rgb(0 242 254 / 0.22), 0 10px 28px -6px rgb(0 242 254 / 0.15), 0 8px 12px -6px rgb(0 0 0 / 0.35)",
	};
}

/** Every theme token for `config` as CSS custom properties. */
export function themeVars(config: WidgetConfig, dark: boolean): Record<string, string> {
	const p = dark ? PALETTE.dark : PALETTE.light;
	const { fill, on } = brand(config.appearance.accent, dark);
	const accent = config.appearance.accent ?? p.start;
	const button = launcher(config.appearance.accent);
	return {
		"--asku-launcher-bg": button.background,
		"--asku-launcher-mark": button.mark,
		"--asku-launcher-fg": button.fg,
		"--asku-launcher-shadow": button.shadow,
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
		"--asku-positive": p.positive,
		"--asku-caution": p.caution,
		"--asku-negative": p.negative,
		"--asku-scrim": "rgb(0 0 0 / 0.4)",
		// A wash of the accent for selected and hovered surfaces, and the panel's and cards' depth.
		"--asku-card": dark ? p.raised : p.surface,
		"--asku-accent-soft": `color-mix(in srgb, ${accent} ${dark ? 16 : 9}%, ${p.surface})`,
		"--asku-shadow-panel": dark
			? "0 0 0 1px rgb(255 255 255 / 0.06), 0 28px 70px -12px rgb(0 0 0 / 0.65)"
			: "0 0 0 1px rgb(11 15 25 / 0.06), 0 28px 70px -18px rgb(11 15 25 / 0.32), 0 8px 24px -12px rgb(11 15 25 / 0.12)",
		"--asku-shadow-card": dark
			? "0 0 0 1px rgb(255 255 255 / 0.06)"
			: "0 0 0 1px rgb(11 15 25 / 0.06), 0 6px 18px -12px rgb(11 15 25 / 0.25)",
		"--asku-offset-bottom": config.appearance.offsetBottom,
		"color-scheme": dark ? "dark" : "light",
	};
}

/** Apply `vars` to an element's inline style. */
export function applyVars(el: HTMLElement, vars: Record<string, string>): void {
	for (const [name, value] of Object.entries(vars)) el.style.setProperty(name, value);
}
