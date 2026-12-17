/**
 * Tailwind v4 CSS adapted for a shadow root.
 *
 * Tailwind registers its internal variables with `@property`, which browsers ignore inside shadow
 * roots, so utilities like shadows, rings and transforms would lose their initial values. This moves
 * every `@property` initial value onto `:host` and retargets `:root` selectors to `:host`, so the
 * stylesheet works in isolation and never touches the merchant's page.
 */
export function adaptForShadow(css: string): string {
	const initial: string[] = [];
	const withoutProperties = css.replace(
		/@property\s+(--[\w-]+)\s*\{([^}]*)\}/g,
		(_, name, body) => {
			const value = /initial-value\s*:\s*([^;]*?)\s*(;|$)/.exec(body as string)?.[1];
			initial.push(`${name}:${value === undefined || value === "" ? " " : value}`);
			return "";
		},
	);
	const scoped = withoutProperties.replace(/:root\b/g, ":host");
	return initial.length ? `:host{${initial.join(";")}}\n${scoped}` : scoped;
}

/** A constructable stylesheet for `css`, or null where adoptedStyleSheets is unsupported. */
export function constructSheet(css: string): CSSStyleSheet | null {
	try {
		const sheet = new CSSStyleSheet();
		sheet.replaceSync(css);
		return sheet;
	} catch {
		return null;
	}
}

/**
 * Attach `css` to `root`: as an adopted stylesheet (CSP-friendly, no inline <style>) when the
 * browser supports it, else as a <style> element.
 */
export function adoptStyles(root: ShadowRoot, css: string): void {
	const sheet = "adoptedStyleSheets" in root ? constructSheet(css) : null;
	if (sheet) {
		root.adoptedStyleSheets = [...root.adoptedStyleSheets, sheet];
		return;
	}
	const style = document.createElement("style");
	style.textContent = css;
	root.prepend(style);
}
