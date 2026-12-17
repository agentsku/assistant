import { useWidget } from "../context";
import type { CardOf } from "../protocol";
import { Card } from "./Card";

const DOT: Record<string, string> = {
	positive: "bg-emerald-500",
	mixed: "bg-amber-500",
	negative: "bg-rose-500",
	unknown: "bg-line",
};

/** What buyers say about a model: the overall sentiment, then pros and cons, with sources. */
export function ReviewSummaryCard({ card }: { card: CardOf<"review_summary"> }) {
	const { t } = useWidget();
	return (
		<Card.Root as="section" className="p-3 text-sm">
			<p className="text-xs text-muted">
				{card.brand} {card.model}
			</p>
			<p className="mt-1 flex items-center gap-2 font-semibold">
				<span className={`size-2.5 rounded-full ${DOT[card.sentiment]}`} aria-hidden />
				{t.sentiment[card.sentiment]}
				{card.reviewCountText && (
					<span className="font-normal text-xs text-muted">· {card.reviewCountText}</span>
				)}
			</p>
			{(card.pros.length > 0 || card.cons.length > 0) && (
				<div className="mt-2 grid gap-2 @md:grid-cols-2">
					<Points title={t.pros} items={card.pros} />
					<Points title={t.cons} items={card.cons} />
				</div>
			)}
			<Card.Sources sources={card.sources} />
		</Card.Root>
	);
}

/** A titled bullet list; nothing when it is empty. */
function Points({ title, items }: { title: string; items: string[] }) {
	if (items.length === 0) return null;
	return (
		<div>
			<p className="text-xs font-medium text-muted">{title}</p>
			<ul className="list-disc ps-4">
				{items.map((item) => (
					<li key={item}>{item}</li>
				))}
			</ul>
		</div>
	);
}
