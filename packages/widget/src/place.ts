/**
 * Where the shopper dragged the launcher, kept per publishable key in localStorage so the loader's
 * placeholder and the widget both paint it there. No React: the loader imports this.
 */

/** The launcher's side, and its bottom edge's distance from the viewport's bottom in px; a null
 *  bottom keeps the tenant's offset. */
export interface LauncherPlace {
	side: "left" | "right";
	bottom: number | null;
}

/** The launcher's size and its gap from the side it sits on, in px (`size-14`, `left-5`). */
export const LAUNCHER_SIZE = 56;
export const LAUNCHER_EDGE = 20;
/** The least room kept between a dragged launcher and the viewport's edge. */
export const LAUNCHER_MARGIN = 12;

export function placeKey(key: string): string {
	return `asku:launcher:${key}`;
}

/** `bottom`, kept inside the viewport. */
export function clampBottom(bottom: number): number {
	const max = Math.max(LAUNCHER_MARGIN, window.innerHeight - LAUNCHER_SIZE - LAUNCHER_MARGIN);
	return Math.round(Math.min(Math.max(bottom, LAUNCHER_MARGIN), max));
}

/** The saved place for `key`, or null when there is none or it is unreadable. */
export function readPlace(key: string): LauncherPlace | null {
	try {
		const value = JSON.parse(localStorage.getItem(placeKey(key)) ?? "null") as unknown;
		if (!value || typeof value !== "object") return null;
		const { side, bottom } = value as Record<string, unknown>;
		if ((side !== "left" && side !== "right") || typeof bottom !== "number") return null;
		return Number.isFinite(bottom) ? { side, bottom: clampBottom(bottom) } : null;
	} catch {
		return null;
	}
}

export function savePlace(key: string, place: LauncherPlace): void {
	try {
		localStorage.setItem(placeKey(key), JSON.stringify(place));
	} catch {
		// Storage can be full or blocked; the launcher still moves for this page.
	}
}
