import { button } from "../components/button";
import { ExternalIcon } from "../components/icons";
import { safeUrl } from "../config";
import type { CardOf } from "../protocol";

/** The merchant's human-support call to action. */
export function SupportCard({ card }: { card: CardOf<"support_escalation"> }) {
	const url = safeUrl(card.url);
	if (!url) return null;
	return (
		<a
			href={url}
			target="_blank"
			rel="noopener noreferrer"
			className={button({ intent: "soft", size: "lg" })}
		>
			{card.label}
			<ExternalIcon />
		</a>
	);
}
