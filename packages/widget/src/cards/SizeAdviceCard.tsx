import { useWidget } from "../context";
import type { CardOf } from "../protocol";
import { Card } from "./Card";

/** Where the marker sits on the small → large scale, in percent; null when the fit is unknown. */
function position(verdict: string, magnitude: string): number | null {
	const shift = magnitude === "full_size" ? 42 : magnitude === "half_size" ? 24 : 32;
	if (verdict === "true_to_size") return 50;
	if (verdict === "runs_small") return 50 - shift;
	if (verdict === "runs_large") return 50 + shift;
	return null;
}

/** How a model fits: the verdict on a small-to-large scale, the size to pick, and sources. */
export function SizeAdviceCard({ card }: { card: CardOf<"size_advice"> }) {
	const { t } = useWidget();
	const at = position(card.verdict, card.magnitude);
	return (
		<Card.Root as="section" className="p-3.5 text-sm">
			<p className="text-[11px] font-semibold uppercase tracking-wide text-muted">
				{card.brand} {card.model}
			</p>
			<p className="mt-1 font-semibold text-fg">
				{t.fit[card.verdict]}
				{t.magnitude[card.magnitude] && (
					<span className="font-normal text-muted"> · {t.magnitude[card.magnitude]}</span>
				)}
			</p>
			{at !== null && (
				<div className="mt-3" aria-hidden>
					<div className="relative h-1.5 rounded-full bg-line">
						<span className="absolute inset-y-0 start-1/2 w-px -translate-x-1/2 bg-muted/50" />
						<span
							className="absolute top-1/2 size-3.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-[var(--asku-surface)] bg-accent shadow-card"
							style={{ insetInlineStart: `${at}%` }}
						/>
					</div>
					<div className="mt-1.5 flex justify-between text-[11px] text-muted">
						<span>{t.scale.small}</span>
						<span>{t.scale.true}</span>
						<span>{t.scale.large}</span>
					</div>
				</div>
			)}
			{card.recommendedSize && (
				<div className="mt-3 flex items-center justify-between gap-3 rounded-xl bg-accent-soft px-3 py-2.5">
					<span className="text-xs font-medium text-fg-2">{t.recommended}</span>
					<strong className="text-lg leading-none text-accent-text tabular-nums">
						{card.recommendedSize}
					</strong>
				</div>
			)}
			{card.notes && <p className="mt-2.5 text-xs leading-relaxed text-muted">{card.notes}</p>}
			<Card.Sources sources={card.sources} />
		</Card.Root>
	);
}
