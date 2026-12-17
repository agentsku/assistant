import { useSyncExternalStore } from "react";

/** Whether `query` matches, kept in sync with the viewport. */
export function useMediaQuery(query: string): boolean {
	return useSyncExternalStore(
		(notify) => {
			if (typeof matchMedia !== "function") return () => {};
			const list = matchMedia(query);
			list.addEventListener("change", notify);
			return () => list.removeEventListener("change", notify);
		},
		() => typeof matchMedia === "function" && matchMedia(query).matches,
		() => false,
	);
}
