import { useWidget } from "../context";
import type { CardOf } from "../protocol";
import { Sources } from "./Sources";

const TONE: Record<string, string> = {
	true_to_size: "bg-emerald-600 text-white",
	runs_small: "bg-amber-500 text-black",
	runs_large: "bg-amber-500 text-black",
	unknown: "bg-line text-fg",
};

export function SizeAdviceCard({ card }: { card: CardOf<"size_advice"> }) {
	const { t } = useWidget();
	return (
		<section className="rounded-asku border border-line bg-raised p-3 text-sm">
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
			<Sources sources={card.sources} />
		</section>
	);
}
