import type { ComponentType } from "react";
import type { CardOf, CardType } from "../protocol";
import { CartCard } from "./CartCard";
import { GenericCard } from "./GenericCard";
import { ProductCards } from "./ProductCards";
import { ReviewSummaryCard } from "./ReviewSummaryCard";
import { SizeAdviceCard } from "./SizeAdviceCard";
import { SupportCard } from "./SupportCard";

/** A renderer for every type in `CARD_TYPES` (protocol.ts); missing one is a type error. */
export type CardRenderers = { [T in CardType]: ComponentType<{ card: CardOf<T> }> };

export const defaultRenderers: CardRenderers = {
	product_cards: ProductCards,
	cart: CartCard,
	size_advice: SizeAdviceCard,
	review_summary: ReviewSummaryCard,
	support_escalation: SupportCard,
	card: GenericCard,
};
