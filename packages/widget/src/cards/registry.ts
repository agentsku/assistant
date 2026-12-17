import type { ComponentType } from "react";
import type { CardEvent } from "../protocol";
import { ProductCards } from "./ProductCards";
import { ReviewCard } from "./ReviewCard";
import { SizeAdviceCard } from "./SizeAdviceCard";
import { SupportCard } from "./SupportCard";

export type CardType = CardEvent["type"];
export type CardOf<T extends CardType> = Extract<CardEvent, { type: T }>;

/** Renderers by SSE event type: adding a card type needs no change to the SSE parser. */
export type CardRenderers = { [T in CardType]: ComponentType<{ card: CardOf<T> }> };

export const defaultRenderers: CardRenderers = {
	product_cards: ProductCards,
	size_advice: SizeAdviceCard,
	review_summary: ReviewCard,
	support_escalation: SupportCard,
};
