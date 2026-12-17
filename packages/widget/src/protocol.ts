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
	sizes: string[];
	sizeVariants: { size: string; variantId: string }[];
	badges: string[];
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

export type ServerEvent =
	| { type: "status"; label: string }
	| { type: "text_delta"; delta: string }
	| { type: "product_cards"; items: ProductCard[] }
	| ({ type: "size_advice" } & SizeAdvice)
	| ({ type: "review_summary" } & ReviewSummary)
	| ({ type: "support_escalation" } & SupportEscalation)
	| { type: "error"; code: string; message: string; retryable: boolean }
	| { type: "done"; threadId: string; usage: Record<string, number> };

export type CardEvent = Extract<
	ServerEvent,
	{ type: "product_cards" | "size_advice" | "review_summary" | "support_escalation" }
>;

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
	content: { greeting: string; starterPrompts: string[] };
	support: SourceLink | null;
}

/** What a host page receives on add-to-cart: the opaque UCP ids, never a URL to build. */
export interface VariantRef {
	productId: string;
	variantId: string;
	storeDomain: string;
	quantity: number;
}
