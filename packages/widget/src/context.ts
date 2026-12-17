import { createContext, useContext } from "react";
import type { CardRenderers } from "./cards/registry";
import type { WidgetConfig } from "./config";
import type { Strings } from "./i18n";
import type { CardAction, CardOf, ProductCard } from "./protocol";

export interface CardActions {
	/** Open a product: the host's onProductClick, else its canonical store URL. */
	openProduct(card: ProductCard): void;
	/** Buy a variant: the host's onAddToCart, else the server's checkout handoff. */
	addToCart(card: ProductCard, variantId: string): Promise<void>;
	/**
	 * Report a generic card's action to the host; unless it called preventDefault(), send a message
	 * action's text. Returns false when the host handled it, so a link isn't followed.
	 */
	runAction(card: CardOf<"card">, action: CardAction): boolean;
}

export interface WidgetContextValue {
	config: WidgetConfig;
	t: Strings;
	language: string;
	actions: CardActions;
	renderers: CardRenderers;
}

export const WidgetContext = createContext<WidgetContextValue | null>(null);

export function useWidget(): WidgetContextValue {
	const value = useContext(WidgetContext);
	if (!value) throw new Error("useWidget outside <WidgetContext>");
	return value;
}
