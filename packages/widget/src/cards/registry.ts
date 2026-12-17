import type { ComponentType } from "react";
import type { CardOf, CardType } from "../protocol";
import { GenericCardView } from "./GenericCard";
import { ProductCards } from "./ProductCards";
import { ReviewCard } from "./ReviewCard";
import { SizeAdviceCard } from "./SizeAdviceCard";
import { SupportCard } from "./SupportCard";

/** A renderer for every type in `CARD_TYPES` (protocol.ts); missing one is a type error. */
export type CardRenderers = { [T in CardType]: ComponentType<{ card: CardOf<T> }> };

export const defaultRenderers: CardRenderers = {
	product_cards: ProductCards,
	size_advice: SizeAdviceCard,
	review_summary: ReviewCard,
	support_escalation: SupportCard,
	card: GenericCardView,
};
