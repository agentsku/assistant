import { CheckIcon, MinusIcon } from "../components/icons";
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
		<Card.Root as="section" className="p-3.5 text-sm">
			<p className="text-[11px] font-semibold uppercase tracking-wide text-muted">
				{card.brand} {card.model}
			</p>
			<p className="mt-1 flex items-center gap-2 font-semibold text-fg">
				<span className={`size-2.5 rounded-full ${DOT[card.sentiment]}`} aria-hidden />
				{t.sentiment[card.sentiment]}
				{card.reviewCountText && (
					<span className="font-normal text-xs text-muted">· {card.reviewCountText}</span>
				)}
			</p>
			{(card.pros.length > 0 || card.cons.length > 0) && (
				<div className="mt-3 grid gap-3 @md:grid-cols-2">
					<Points title={t.pros} items={card.pros} tone="pro" />
					<Points title={t.cons} items={card.cons} tone="con" />
				</div>
			)}
			<Card.Sources sources={card.sources} />
		</Card.Root>
	);
}

/** A titled list with a check for each pro and a dash for each con; nothing when it is empty. */
function Points({ title, items, tone }: { title: string; items: string[]; tone: "pro" | "con" }) {
	if (items.length === 0) return null;
	const Icon = tone === "pro" ? CheckIcon : MinusIcon;
	return (
		<div>
			<p className="mb-1.5 text-xs font-semibold text-muted">{title}</p>
			<ul className="space-y-1.5">
				{items.map((item) => (
					<li key={item} className="flex gap-2 leading-snug text-fg-2">
						<span
							className={`mt-0.5 grid size-4 shrink-0 place-items-center rounded-full ${tone === "pro" ? "bg-emerald-500/15 text-emerald-600" : "bg-rose-500/15 text-rose-600"}`}
						>
							<Icon width={11} height={11} strokeWidth={3} />
						</span>
						{item}
					</li>
				))}
			</ul>
		</div>
	);
}
