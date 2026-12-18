import { button } from "../components/button";
import { ExternalIcon } from "../components/icons";
import { RichText } from "../components/RichText";
import { safeUrl } from "../config";
import { useWidget } from "../context";
import type { CardAction, CardOf } from "../protocol";
import { Card } from "./Card";

const ACTION = button({ intent: "soft", size: "sm" });

/**
 * The generic card: title, image, badges, label/value rows, body text and up to three actions.
 * Any server tool can emit it, so new tools need no widget release. Text is rendered by RichText
 * (React elements, never HTML) and every URL passes safeUrl.
 */
export function GenericCard({ card }: { card: CardOf<"card"> }) {
	return (
		<Card.Root className="text-sm">
			<Card.Media src={card.imageUrl} />
			<Card.Body>
				<Card.Heading eyebrow={card.subtitle} title={card.title} />
				<Card.Badges items={card.badges} />
				<Card.Fields fields={card.fields} />
				{card.body && <RichText text={card.body} />}
				{card.actions.length > 0 && (
					<Card.Actions>
						{card.actions.map((action) => (
							<GenericAction key={`${action.kind}:${action.label}`} card={card} action={action} />
						))}
					</Card.Actions>
				)}
				<Card.Sources sources={card.sources} />
			</Card.Body>
		</Card.Root>
	);
}

/**
 * One action. A link opens in a new tab unless the host handles it; a message or host action is
 * reported to the host first.
 */
function GenericAction({ card, action }: { card: CardOf<"card">; action: CardAction }) {
	const { actions } = useWidget();
	if (action.kind !== "link") {
		return (
			<button type="button" onClick={() => actions.runAction(card, action)} className={ACTION}>
				{action.label}
			</button>
		);
	}
	const url = safeUrl(action.url);
	if (!url) return null;
	return (
		<a
			href={url}
			target="_blank"
			rel="noopener noreferrer nofollow"
			onClick={(e) => {
				if (!actions.runAction(card, action)) e.preventDefault();
			}}
			className={ACTION}
		>
			{action.label}
			<ExternalIcon />
		</a>
	);
}
