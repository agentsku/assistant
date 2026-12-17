import { useWidget } from "../context";
import type { CardOf } from "../protocol";
import { Sources } from "./Sources";

const DOT: Record<string, string> = {
	positive: "bg-emerald-500",
	mixed: "bg-amber-500",
	negative: "bg-rose-500",
	unknown: "bg-line",
};

export function ReviewCard({ card }: { card: CardOf<"review_summary"> }) {
	const { t } = useWidget();
	return (
		<section className="rounded-asku border border-line bg-raised p-3 text-sm">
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
				<div className="mt-2 grid gap-2 @[28rem]:grid-cols-2">
					{card.pros.length > 0 && (
						<div>
							<p className="text-xs font-medium text-muted">{t.pros}</p>
							<ul className="list-disc ps-4">
								{card.pros.map((p) => (
									<li key={p}>{p}</li>
								))}
							</ul>
						</div>
					)}
					{card.cons.length > 0 && (
						<div>
							<p className="text-xs font-medium text-muted">{t.cons}</p>
							<ul className="list-disc ps-4">
								{card.cons.map((c) => (
									<li key={c}>{c}</li>
								))}
							</ul>
						</div>
					)}
				</div>
			)}
			<Sources sources={card.sources} />
		</section>
	);
}
