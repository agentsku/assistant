/**
 * A fetch shim that emulates the AgentSKU API for the playground: /v1/config, /v1/checkout,
 * /v1/feedback and a
 * streamed /v1/chat/stream, so the real HttpTransport and SSE parser run end to end.
 */
import type { ProductCard, ServerEvent } from "../protocol";

/** Real product photos (Wikimedia Commons) of different aspect ratios, plus a broken URL. */
const WM = "https://thumb.wikimedia.org/wikipedia/commons/thumb";
const IMAGES: Record<string, string | null> = {
	"nb-530": `${WM}/f/f0/Reebok_Royal_Glide_Ripple_Clip_shoe.jpg/960px-Reebok_Royal_Glide_Ripple_Clip_shoe.jpg`,
	"nb-574": `${WM}/a/a6/Converse_Jack_Purcell_sneakers_on_white_canvas.jpg/960px-Converse_Jack_Purcell_sneakers_on_white_canvas.jpg`,
	"nb-990": `${WM}/a/a6/Sneaker.png/960px-Sneaker.png`,
	"nb-327": "https://upload.wikimedia.org/does-not-exist.jpg",
};

const shoe = (
	id: string,
	title: string,
	price: number,
	compare: number | null,
	sizes: string[],
): ProductCard => ({
	id,
	variantId: `${id}-${sizes[0]}`,
	storeDomain: "shop.example",
	url: `https://shop.example/products/${id}`,
	checkoutUrl: null,
	title,
	brand: "New Balance",
	price,
	compareAtPrice: compare,
	currency: "USD",
	discountPct: compare ? Math.round((100 * (compare - price)) / compare) : null,
	imageUrl: IMAGES[id] ?? null,
	sizes,
	sizeVariants: sizes.map((size) => ({ size, variantId: `${id}-${size}` })),
	badges: compare ? ["Verified deal"] : [],
});

function script(message: string): ServerEvent[] {
	const m = message.toLowerCase();
	if (/review|quality|sole/.test(m)) {
		return [
			{ type: "status", label: "Checking buyer reviews..." },
			{
				type: "review_summary",
				brand: "New Balance",
				model: "530",
				sentiment: "positive",
				reviewCountText: "~420 reviews on RunRepeat",
				pros: ["Comfortable all day", "Breathable mesh", "Retro look"],
				cons: ["Outsole wears fast on concrete"],
				sources: [
					{ title: "RunRepeat", url: "https://runrepeat.com/new-balance-530" },
					{ title: "Reddit r/Sneakers", url: "https://reddit.com/r/Sneakers" },
				],
			},
			{ type: "text_delta", delta: "Buyers mostly love the **530** for comfort. " },
			{
				type: "text_delta",
				delta:
					"The main complaint is sole durability:\n- fine for casual wear\n- less ideal for daily running",
			},
		];
	}
	if (/size|fit|run small|run large/.test(m)) {
		return [
			{ type: "status", label: "Checking sizing..." },
			{
				type: "size_advice",
				brand: "New Balance",
				model: "530",
				verdict: "runs_small",
				magnitude: "half_size",
				recommendedSize: "EU 43.5",
				notes: "Most wearers with standard-width feet size up half a size.",
				sources: [{ title: "Fit guide", url: "https://fit.example/nb-530" }],
			},
			{
				type: "text_delta",
				delta: "The 530 runs about **half a size small**, so EU 43.5 is the safer pick.",
			},
		];
	}
	if (/ship|return|georgia|customs/.test(m)) {
		return [
			{ type: "status", label: "Checking store policies..." },
			{
				type: "text_delta",
				delta:
					"Shipping to Georgia takes **7–10 days**. Customs duty applies to orders above 300 GEL.",
			},
			{ type: "support_escalation", label: "Talk to a human", url: "https://t.me/shop_support" },
		];
	}
	return [
		{ type: "status", label: "Searching store catalog..." },
		{
			type: "product_cards",
			items: ((items: ProductCard[]) =>
				new URLSearchParams(location.search).has("reverse") ? items.reverse() : items)([
				shoe("nb-530", "New Balance 530 White Silver Navy", 8999, 11999, ["42", "43", "44"]),
				shoe("nb-574", "New Balance 574 Core Grey", 9499, null, ["43"]),
				shoe("nb-990", "New Balance 990v6 Made in USA", 19999, 21999, ["41", "43", "45"]),
				shoe("nb-327", "New Balance 327 Moonbeam", 7999, null, ["43", "44"]),
			]),
		},
		{ type: "text_delta", delta: "I found **4 options** in EU 43. " },
		{ type: "text_delta", delta: "The 530 is the best deal right now at 25% off." },
	];
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

export function installMockApi(): void {
	const real = window.fetch.bind(window);
	window.fetch = async (input, init) => {
		const url = new URL(
			typeof input === "string" ? input : input instanceof URL ? input.href : input.url,
		);
		if (url.pathname === "/v1/config") {
			const page = new URLSearchParams(location.search);
			return Response.json({
				store: "shop.example",
				name: "Demo Shoes",
				locale: "en",
				appearance: {
					mode: page.get("mode") ?? "dark",
					accent: page.get("accent") ? `#${page.get("accent")}` : null,
					position: "bottom-right",
					offsetBottom: 20,
					mobileMode: "sheet",
				},
				branding: { logoUrl: null, launcherIconUrl: null, showPoweredBy: true },
				content: {
					greeting: "",
					starterPrompts: [
						"Find New Balance in EU 43 under $100",
						"Does the 530 run small?",
						"How does shipping to Georgia work?",
					],
				},
				support: { title: "Talk to a human", url: "https://t.me/shop_support" },
			});
		}
		if (url.pathname === "/v1/checkout") {
			const body = JSON.parse(String(init?.body ?? "{}")) as { variantId: string };
			return Response.json({
				url: `https://shop.example/cart/${body.variantId}`,
				strategy: "ucp_checkout",
			});
		}
		if (url.pathname === "/v1/feedback") return new Response(null, { status: 204 });
		if (url.pathname === "/v1/chat/stream") {
			const { message } = JSON.parse(String(init?.body ?? "{}")) as { message: string };
			const events = [
				...script(message),
				{ type: "done", threadId: "mock-thread-0001", usage: {} } as ServerEvent,
			];
			const encoder = new TextEncoder();
			const stream = new ReadableStream<Uint8Array>({
				async start(controller) {
					for (const { type, ...data } of events) {
						await sleep(type === "status" ? 250 : 120);
						controller.enqueue(encoder.encode(`event: ${type}\ndata: ${JSON.stringify(data)}\n\n`));
					}
					controller.close();
				},
			});
			return new Response(stream, { headers: { "content-type": "text/event-stream" } });
		}
		return real(input, init);
	};
}
