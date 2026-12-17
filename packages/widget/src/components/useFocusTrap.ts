import { type RefObject, useEffect } from "react";

const FOCUSABLE =
	'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

/** The element focused inside `root`'s tree, looking through shadow roots. */
function activeIn(root: Node): Element | null {
	const tree = root.getRootNode() as Document | ShadowRoot;
	return tree.activeElement ?? null;
}

/**
 * Keep Tab and Shift+Tab cycling inside `ref` while `active`, as a modal dialog must
 * (aria-modal="true"): focus never escapes to the page behind the mobile sheet.
 */
export function useFocusTrap(ref: RefObject<HTMLElement | null>, active: boolean): void {
	useEffect(() => {
		const container = ref.current;
		if (!active || !container) return;
		const onKeyDown = (event: KeyboardEvent) => {
			if (event.key !== "Tab") return;
			const items = [...container.querySelectorAll<HTMLElement>(FOCUSABLE)].filter(
				(el) => !el.hasAttribute("inert") && el.getAttribute("aria-hidden") !== "true",
			);
			const first = items[0];
			const last = items.at(-1);
			if (!first || !last) {
				event.preventDefault();
				return;
			}
			const current = activeIn(container);
			if (event.shiftKey && (current === first || !container.contains(current))) {
				event.preventDefault();
				last.focus();
			} else if (!event.shiftKey && (current === last || !container.contains(current))) {
				event.preventDefault();
				first.focus();
			}
		};
		container.addEventListener("keydown", onKeyDown);
		return () => container.removeEventListener("keydown", onKeyDown);
	}, [ref, active]);
}
