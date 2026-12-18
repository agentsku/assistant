import { describe, expect, it, vi } from "vitest";
import { HttpTransport, KEY_HEADER } from "../src/api/client";

const variant = { productId: "p1", variantId: "p1-43", storeDomain: "shop.example", quantity: 1 };

function transport() {
	const fetchImpl = vi.fn(async () => Response.json({ url: "https://shop.example/cart/1" }));
	return { fetchImpl, http: new HttpTransport("https://api.test", "pk_test_shop", fetchImpl) };
}

describe("HttpTransport.checkout", () => {
	it("sends the conversation's thread so products share one basket", async () => {
		const { fetchImpl, http } = transport();
		expect(await http.checkout(variant, "thread-0001")).toBe("https://shop.example/cart/1");
		const [url, init] = fetchImpl.mock.calls[0] as unknown as [string, RequestInit];
		expect(url).toBe("https://api.test/v1/checkout");
		expect((init.headers as Record<string, string>)[KEY_HEADER]).toBe("pk_test_shop");
		expect(JSON.parse(String(init.body))).toEqual({ ...variant, threadId: "thread-0001" });
	});

	it("leaves the thread out before the server named one", async () => {
		const { fetchImpl, http } = transport();
		await http.checkout(variant, null);
		const [, init] = fetchImpl.mock.calls[0] as unknown as [string, RequestInit];
		expect(JSON.parse(String(init.body))).toEqual(variant);
	});
});

describe("HttpTransport.feedback", () => {
	it("posts the rating of one reply", async () => {
		const fetchImpl = vi.fn(async () => new Response(null, { status: 204 }));
		const http = new HttpTransport("https://api.test", "pk_test_shop", fetchImpl);
		await http.feedback("thread-0001", "turn-00001", "up");
		const [url, init] = fetchImpl.mock.calls[0] as unknown as [string, RequestInit];
		expect(url).toBe("https://api.test/v1/feedback");
		expect(JSON.parse(String(init.body))).toEqual({
			threadId: "thread-0001",
			turnId: "turn-00001",
			rating: "up",
		});
	});
});
