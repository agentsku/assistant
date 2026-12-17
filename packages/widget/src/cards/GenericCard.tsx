import { ExternalIcon } from "../components/icons";
import { RichText } from "../components/RichText";
import { safeUrl } from "../config";
import { useWidget } from "../context";
import type { CardOf } from "../protocol";
import { Badges, CardImage } from "./parts";
import { Sources } from "./Sources";

const BUTTON =
	"inline-flex items-center gap-1.5 rounded-asku border border-accent-text px-3 py-1.5 text-xs font-medium text-accent-text hover:bg-accent hover:text-on-accent focus-visible:outline-2 focus-visible:outline-accent";

/**
 * The generic card: title, image, badges, label/value rows, body text and up to three actions.
 * Any server tool can emit it, so new tools need no widget release. Text is rendered by RichText
 * (React elements, never HTML) and every URL passes safeUrl.
 */
export function GenericCardView({ card }: { card: CardOf<"card"> }) {
	const { actions } = useWidget();
	return (
		<article className="overflow-hidden rounded-asku border border-line bg-raised text-sm">
			<CardImage src={card.imageUrl} className="h-36 w-full object-cover" />
			<div className="flex flex-col gap-2 p-3">
				<div>
					{card.subtitle && <p className="text-xs text-muted">{card.subtitle}</p>}
					<h3 className="font-semibold leading-snug">{card.title}</h3>
				</div>
				<Badges items={card.badges} />
				{card.fields.length > 0 && (
					<dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
						{card.fields.map((f) => (
							<div key={`${f.label}:${f.value}`} className="contents">
								<dt className="text-muted">{f.label}</dt>
								<dd className="wrap-break-word">{f.value}</dd>
							</div>
						))}
					</dl>
				)}
				{card.body && <RichText text={card.body} />}
				{card.actions.length > 0 && (
					<div className="flex flex-wrap gap-2 pt-1">
						{card.actions.map((action) => {
							const key = `${action.kind}:${action.label}`;
							if (action.kind !== "link") {
								return (
									<button
										key={key}
										type="button"
										onClick={() => actions.runAction(card, action)}
										className={BUTTON}
									>
										{action.label}
									</button>
								);
							}
							const url = safeUrl(action.url);
							if (!url) return null;
							return (
								<a
									key={key}
									href={url}
									target="_blank"
									rel="noopener noreferrer nofollow"
									onClick={(e) => {
										if (!actions.runAction(card, action)) e.preventDefault();
									}}
									className={BUTTON}
								>
									{action.label}
									<ExternalIcon />
								</a>
							);
						})}
					</div>
				)}
				<Sources sources={card.sources} />
			</div>
		</article>
	);
}
