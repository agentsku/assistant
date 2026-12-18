import { useSyncExternalStore } from "react";

function subscribe(notify: () => void): () => void {
	window.addEventListener("resize", notify);
	return () => window.removeEventListener("resize", notify);
}

/** The viewport's height in px, kept in sync as the window resizes. */
export function useViewportHeight(): number {
	return useSyncExternalStore(
		subscribe,
		() => window.innerHeight,
		() => 0,
	);
}
