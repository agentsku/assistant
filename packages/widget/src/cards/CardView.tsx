import type { ComponentType } from "react";
import { useWidget } from "../context";
import type { CardEvent } from "../protocol";

/** Dispatch a card event to its registered renderer; unknown types render nothing. */
export function CardView({ card }: { card: CardEvent }) {
	const { renderers } = useWidget();
	const Renderer = renderers[card.type] as ComponentType<{ card: CardEvent }> | undefined;
	return Renderer ? <Renderer card={card} /> : null;
}
