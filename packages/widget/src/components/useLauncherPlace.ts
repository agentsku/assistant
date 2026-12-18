import { useCallback, useEffect, useState } from "react";
import { clampBottom, type LauncherPlace, readPlace, savePlace } from "../place";

/** The launcher's place: the saved one, else the tenant's side and offset; kept inside the viewport
 *  as it resizes, and saved when the shopper moves it. */
export function useLauncherPlace(
	key: string,
	side: LauncherPlace["side"],
): [LauncherPlace, (place: LauncherPlace) => void] {
	const [place, setPlace] = useState<LauncherPlace>(() => readPlace(key) ?? { side, bottom: null });

	useEffect(() => {
		const onResize = () =>
			setPlace((current) => {
				if (current.bottom === null) return current;
				const bottom = clampBottom(current.bottom);
				return bottom === current.bottom ? current : { ...current, bottom };
			});
		window.addEventListener("resize", onResize);
		return () => window.removeEventListener("resize", onResize);
	}, []);

	const move = useCallback(
		(next: LauncherPlace) => {
			setPlace(next);
			savePlace(key, next);
		},
		[key],
	);
	return [place, move];
}
