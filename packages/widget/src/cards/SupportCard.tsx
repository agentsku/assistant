import { ExternalIcon } from "../components/icons";
import { safeUrl } from "../config";
import type { CardOf } from "../protocol";
import { outlineAction } from "./Card";

/** The merchant's human-support call to action. */
export function SupportCard({ card }: { card: CardOf<"support_escalation"> }) {
	const url = safeUrl(card.url);
	if (!url) return null;
	return (
		<a
			href={url}
			target="_blank"
			rel="noopener noreferrer"
			className={`${outlineAction} gap-2 px-3 py-2 text-sm`}
		>
			{card.label}
			<ExternalIcon />
		</a>
	);
}
