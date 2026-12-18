import type { AssistantTransport, ChatInput } from "../src/api/client";
import type { ProductCard, PublicConfig, ServerEvent, VariantRef } from "../src/protocol";

export function card(overrides: Partial<ProductCard> = {}): ProductCard {
	return {
		id: "p1",
		variantId: "p1-42",
		storeDomain: "shop.example",
		url: "https://shop.example/p/p1",
		checkoutUrl: null,
		title: "Runner 530",
		brand: "New Balance",
		price: 12000,
		compareAtPrice: 15000,
		currency: "USD",
		discountPct: 20,
		imageUrl: "https://shop.example/img/p1.webp",
		sizes: ["42", "43"],
		sizeVariants: [
			{ size: "42", variantId: "p1-42" },
			{ size: "43", variantId: "p1-43" },
		],
		badges: [],
		...overrides,
	};
}

/** A transport that replays scripted events per message and records every call. */
export class FakeTransport implements AssistantTransport {
	inputs: ChatInput[] = [];
	checkouts: VariantRef[] = [];
	fail: Error | null = null;
	gate: Promise<void> | null = null;

	constructor(
		public script: ServerEvent[] = [
			{ type: "status", label: "Searching store catalog..." },
			{ type: "product_cards", items: [card()] },
			{ type: "text_delta", delta: "Found **one** " },
			{ type: "text_delta", delta: "option." },
			{ type: "done", threadId: "thread-1", usage: {} },
		],
		public remote: PublicConfig | null = null,
	) {}

	async chat(input: ChatInput, onEvent: (e: ServerEvent) => void, signal: AbortSignal) {
		this.inputs.push(input);
		if (this.fail) throw this.fail;
		for (const event of this.script) {
			if (this.gate && event.type === "text_delta") await this.gate;
			if (signal.aborted) throw new DOMException("aborted", "AbortError");
			onEvent(event);
		}
	}

	threads: (string | null | undefined)[] = [];
	ratings: [string, string, string][] = [];

	async feedback(threadId: string, turnId: string, rating: "up" | "down") {
		this.ratings.push([threadId, turnId, rating]);
	}

	async checkout(variant: VariantRef, threadId?: string | null) {
		this.threads.push(threadId);
		this.checkouts.push(variant);
		return `https://shop.example/checkout/${variant.variantId}`;
	}

	async config() {
		return this.remote;
	}
}

/** Tenant widget settings as GET /v1/config returns them. */
export function remote(overrides: Partial<PublicConfig> = {}): PublicConfig {
	return {
		store: "Shop.Example",
		name: "Demo Shoes",
		locale: "en",
		appearance: {
			mode: "dark",
			accent: null,
			position: "bottom-right",
			offsetBottom: 20,
			mobileMode: "sheet",
		},
		branding: { logoUrl: null, launcherIconUrl: null, showPoweredBy: true },
		content: { greeting: "", starterPrompts: [] },
		support: { title: "Talk to a human", url: "https://t.me/help" },
		...overrides,
	};
}
