import { type ReactNode, useState } from "react";
import { safeUrl } from "../config";

/**
 * A card image from the server: https only, lazy, sent without a referrer, and replaced by
 * `fallback` (nothing by default) when it is missing, unsafe or fails to load.
 */
export function CardImage({
	src,
	className,
	fallback = null,
}: {
	src: string | null;
	className: string;
	fallback?: ReactNode;
}) {
	const [broken, setBroken] = useState(false);
	const url = broken ? null : safeUrl(src);
	if (!url) return fallback;
	return (
		<img
			src={url}
			alt=""
			loading="lazy"
			decoding="async"
			referrerPolicy="no-referrer"
			onError={() => setBroken(true)}
			className={className}
		/>
	);
}

/** Short labels such as "Verified deal", as small pills. */
export function Badges({ items }: { items: string[] }) {
	if (items.length === 0) return null;
	return (
		<ul className="flex flex-wrap gap-1">
			{items.map((b) => (
				<li key={b} className="rounded-full border border-line px-2 py-0.5 text-[11px]">
					{b}
				</li>
			))}
		</ul>
	);
}
