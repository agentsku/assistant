import { useWidget } from "../context";
import type { CardOf } from "../protocol";
import { Card } from "./Card";

const TONE: Record<string, string> = {
	true_to_size: "bg-emerald-600 text-white",
	runs_small: "bg-amber-500 text-black",
	runs_large: "bg-amber-500 text-black",
	unknown: "bg-line text-fg",
};

/** How a model fits: the verdict, how much, and the size to pick, with sources. */
export function SizeAdviceCard({ card }: { card: CardOf<"size_advice"> }) {
	const { t } = useWidget();
	return (
		<Card.Root as="section" className="p-3 text-sm">
			<p className="text-xs text-muted">
				{card.brand} {card.model}
			</p>
			<div className="mt-1 flex flex-wrap items-center gap-2">
				<span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${TONE[card.verdict]}`}>
					{t.fit[card.verdict]}
				</span>
				{t.magnitude[card.magnitude] && (
					<span className="text-xs text-muted">{t.magnitude[card.magnitude]}</span>
				)}
			</div>
			{card.recommendedSize && (
				<p className="mt-2">
					{t.recommended}: <strong className="text-base">{card.recommendedSize}</strong>
				</p>
			)}
			{card.notes && <p className="mt-1 text-xs text-muted">{card.notes}</p>}
			<Card.Sources sources={card.sources} />
		</Card.Root>
	);
}
