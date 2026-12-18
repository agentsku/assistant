/**
 * The server's SSE contract (packages/server/src/agentsku_assistant/schemas.py), camelCase on the
 * wire. Amounts are integer ISO 4217 minor units; every URL was checked to be https:// server-side
 * and is checked again before use here.
 */

export interface SourceLink {
	title: string;
	url: string;
}

export interface ProductCard {
	id: string;
	variantId: string | null;
	storeDomain: string;
	url: string | null;
	checkoutUrl: string | null;
	title: string;
	brand: string;
	price: number | null;
	compareAtPrice: number | null;
	currency: string | null;
	discountPct: number | null;
	imageUrl: string | null;
	/** Every image, for a gallery; `imageUrl` is the first. Absent from older servers. */
	imageUrls?: string[];
	/** The average rating on a 1-5 scale, and how many ratings it averages. */
	rating?: number | null;
	ratingCount?: number | null;
	sizes: string[];
	sizeVariants: { size: string; variantId: string }[];
	badges: string[];
	/** How the shown variant ships when not from stock: "preorder", "backorder" or another
	 * status the store gave; null or absent when it is in stock. */
	availability?: string | null;
}

/** What the shopper is looking at on the host page, set with `AgentSKU.setContext`. */
export interface PageContext {
	productId?: string | null;
	variantId?: string | null;
	/** The product's store when it isn't the tenant's own. */
	storeDomain?: string | null;
}

export interface CartLine {
	variantId: string;
	title: string;
	quantity: number;
	unitPrice: number | null;
	currency: string | null;
}

/** The shopper's cart at a store, with a link to check out there. */
export interface Cart {
	storeDomain: string;
	lines: CartLine[];
	subtotal: number | null;
	total: number | null;
	currency: string | null;
	checkoutUrl: string | null;
}

export interface SizeAdvice {
	brand: string;
	model: string;
	verdict: "true_to_size" | "runs_small" | "runs_large" | "unknown";
	magnitude: "none" | "half_size" | "full_size";
	recommendedSize: string | null;
	notes: string;
	sources: SourceLink[];
}

export interface ReviewSummary {
	brand: string;
	model: string;
	sentiment: "positive" | "mixed" | "negative" | "unknown";
	reviewCountText: string | null;
	pros: string[];
	cons: string[];
	sources: SourceLink[];
}

export interface SupportEscalation {
	label: string;
	url: string;
}

/**
 * A button on a generic card. `link` opens `url`, `message` sends `message` as the shopper's next
 * message, `host` only reports `card_action` (by `name`) for the host page to handle. Every kind
 * reports `card_action` first; the host's preventDefault() skips the default.
 */
export interface CardAction {
	kind: "link" | "message" | "host";
	label: string;
	url: string | null;
	message: string | null;
	name: string | null;
}

/** The generic card any server tool can emit, rendered without knowing the tool. */
export interface GenericCard {
	id: string | null;
	title: string;
	subtitle: string;
	body: string;
	imageUrl: string | null;
	badges: string[];
	fields: { label: string; value: string }[];
	actions: CardAction[];
	sources: SourceLink[];
}

export type ServerEvent =
	| { type: "status"; label: string }
	| { type: "text_delta"; delta: string }
	| { type: "product_cards"; items: ProductCard[] }
	| ({ type: "cart" } & Cart)
	| ({ type: "size_advice" } & SizeAdvice)
	| ({ type: "review_summary" } & ReviewSummary)
	| ({ type: "support_escalation" } & SupportEscalation)
	| ({ type: "card" } & GenericCard)
	| { type: "error"; code: string; message: string; retryable: boolean }
	| {
			type: "done";
			threadId: string;
			usage: Record<string, number>;
			/** This turn's id, which feedback on the reply names. */
			turnId?: string | null;
			/** Quick replies as codes, shown in the shopper's language (see Strings.suggestions). */
			suggestions?: string[];
	  };

/**
 * Events rendered as cards, in one place: the SSE parser accepts them, the reducer adds them to the
 * reply, and `cards/registry.ts` must have a renderer for each (the type checker enforces it). A new
 * card type is added here and to `ServerEvent`; the server's tests check this list against its own.
 */
export const CARD_TYPES = [
	"product_cards",
	"cart",
	"size_advice",
	"review_summary",
	"support_escalation",
	"card",
] as const satisfies readonly ServerEvent["type"][];

export type CardType = (typeof CARD_TYPES)[number];
export type CardEvent = Extract<ServerEvent, { type: CardType }>;

/** Every event type the widget understands; the SSE parser drops anything else. */
export const EVENT_TYPES: ReadonlySet<string> = new Set<ServerEvent["type"]>([
	"status",
	"text_delta",
	"error",
	"done",
	...CARD_TYPES,
]);

/** True when `event` is rendered as a card. */
export function isCardEvent(event: ServerEvent): event is CardEvent {
	return (CARD_TYPES as readonly string[]).includes(event.type);
}

/** One card event by its type, e.g. CardOf<"card"> for a generic card. */
export type CardOf<T extends CardEvent["type"]> = Extract<CardEvent, { type: T }>;

/** GET /v1/config: the tenant's widget settings, edited in the AgentSKU dashboard. */
export interface PublicConfig {
	store: string;
	name: string;
	locale: string;
	appearance: {
		mode: "dark" | "light" | "auto";
		accent: string | null;
		position: "bottom-right" | "bottom-left";
		offsetBottom: number;
		mobileMode: "sheet" | "fullscreen";
	};
	branding: { logoUrl: string | null; launcherIconUrl: string | null; showPoweredBy: boolean };
	content: {
		greeting: string;
		starterPrompts: string[];
		/** The same text in other languages, by ISO 639 code. */
		locales?: Record<string, { greeting: string; starterPrompts: string[] }>;
	};
	support: SourceLink | null;
}

/** What a host page receives on add-to-cart: the opaque UCP ids, never a URL to build. */
export interface VariantRef {
	productId: string;
	variantId: string;
	storeDomain: string;
	quantity: number;
}
