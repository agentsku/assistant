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
			className="inline-flex items-center gap-2 rounded-asku border border-accent-text px-3 py-2 text-sm font-medium text-accent-text hover:bg-accent hover:text-on-accent"
		>
			{card.label}
			<ExternalIcon />
		</a>
	);
}
