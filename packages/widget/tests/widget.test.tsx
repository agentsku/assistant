import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createRef } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../src/api/client";
import { DEFAULT_API, resolveConfig } from "../src/config";
import type { PublicConfig } from "../src/protocol";
import { Widget, type WidgetController } from "../src/Widget";
import { card, FakeTransport, remote } from "./fakes";

afterEach(() => {
	cleanup();
	sessionStorage.clear();
	localStorage.clear();
});

const config = (extra: Partial<PublicConfig> = {}) =>
	resolveConfig({ key: "pk_test_shop", apiBase: DEFAULT_API }, remote(extra));

function setup(
	transport = new FakeTransport(),
	extra: Partial<PublicConfig> = {},
	handled: string[] = [],
) {
	const navigate = vi.fn();
	const emit = vi.fn((name: string) => !handled.includes(name));
	const ref = createRef<WidgetController>();
	const view = render(
		<Widget
			config={config(extra)}
			transport={transport}
			navigate={navigate}
			emit={emit}
			ref={ref}
			defaultOpen
		/>,
	);
	return { transport, navigate, emit, ref, view };
}

async function ask(text: string) {
	const box = screen.getByRole("textbox");
	fireEvent.change(box, { target: { value: text } });
	fireEvent.keyDown(box, { key: "Enter" });
	await screen.findByText("Runner 530");
}

describe("Widget", () => {
	it("streams a reply with product cards and formatted text", async () => {
		const { transport, emit } = setup();
		await ask("runners in 43");
		expect(transport.inputs[0]).toMatchObject({ message: "runners in 43", locale: "en" });
		expect(screen.getByText("one").tagName).toBe("STRONG");
		expect(screen.getByText("$120.00")).toBeTruthy();
		expect(screen.getByText("$150.00")).toBeTruthy();
		expect(emit).toHaveBeenCalledWith("message_sent", { text: "runners in 43" });
	});

	it("sends the thread id on follow-up messages", async () => {
		const { transport } = setup();
		await ask("first");
		await waitFor(() => expect(screen.getByLabelText("Send")).toBeTruthy());
		fireEvent.change(screen.getByRole("textbox"), { target: { value: "second" } });
		fireEvent.keyDown(screen.getByRole("textbox"), { key: "Enter" });
		await waitFor(() => expect(transport.inputs).toHaveLength(2));
		expect(transport.inputs[1]?.threadId).toBe("thread-1");
	});

	it("requires a size, then hands off to server checkout", async () => {
		const { transport, navigate, emit } = setup();
		await ask("runners");
		const add = screen.getByRole("button", { name: "Select size" }) as HTMLButtonElement;
		expect(add.disabled).toBe(true);
		fireEvent.click(screen.getByRole("button", { name: "43" }));
		fireEvent.click(screen.getByRole("button", { name: "Add to cart" }));
		await waitFor(() =>
			expect(navigate).toHaveBeenCalledWith("https://shop.example/checkout/p1-43"),
		);
		expect(transport.checkouts[0]).toEqual({
			productId: "p1",
			variantId: "p1-43",
			storeDomain: "shop.example",
			quantity: 1,
		});
		expect(transport.threads).toEqual(["thread-1"]);
		expect(emit).toHaveBeenCalledWith("add_to_cart", expect.objectContaining({ product: card() }));
	});

	it("skips default navigation and checkout when the host handles the event", async () => {
		const { navigate, transport, emit } = setup(undefined, {}, ["product_click", "add_to_cart"]);
		await ask("runners");
		fireEvent.click(screen.getByRole("button", { name: "View" }));
		expect(emit).toHaveBeenCalledWith("product_click", { product: card() });
		fireEvent.click(screen.getByRole("button", { name: "42" }));
		fireEvent.click(screen.getByRole("button", { name: "Add to cart" }));
		await waitFor(() =>
			expect(emit).toHaveBeenCalledWith(
				"add_to_cart",
				expect.objectContaining({ variant: expect.objectContaining({ variantId: "p1-42" }) }),
			),
		);
		expect(navigate).not.toHaveBeenCalled();
		expect(transport.checkouts).toEqual([]);
	});

	it("opens the canonical product URL by default", async () => {
		const { navigate } = setup();
		await ask("runners");
		fireEvent.click(screen.getByRole("button", { name: "View" }));
		expect(navigate).toHaveBeenCalledWith("https://shop.example/p/p1");
	});

	it("sends the page the shopper is on with each message", async () => {
		const { transport, ref } = setup();
		act(() => ref.current?.setContext({ productId: "runner-530", variantId: "runner-530-43" }));
		await ask("does this run small?");
		expect(transport.inputs[0]?.page).toEqual({
			productId: "runner-530",
			variantId: "runner-530-43",
		});
	});

	it("shows the cart with its total and a checkout link", async () => {
		const transport = new FakeTransport([
			{
				type: "cart",
				storeDomain: "shop.example",
				lines: [
					{
						variantId: "p1-43",
						title: "Runner 530 / 43",
						quantity: 2,
						unitPrice: 12000,
						currency: "USD",
					},
				],
				subtotal: 24000,
				total: 24000,
				currency: "USD",
				checkoutUrl: "https://shop.example/cart/1",
			},
			{ type: "done", threadId: "t", usage: {} },
		]);
		setup(transport);
		fireEvent.change(screen.getByRole("textbox"), { target: { value: "cart?" } });
		fireEvent.keyDown(screen.getByRole("textbox"), { key: "Enter" });
		expect(await screen.findByText("Your cart")).toBeTruthy();
		expect(screen.getByText("2 × $120.00")).toBeTruthy();
		expect(screen.getByText("$240.00")).toBeTruthy();
		expect(screen.getByRole("link", { name: "Check out" }).getAttribute("href")).toBe(
			"https://shop.example/cart/1",
		);
	});

	it("offers quick replies in the shopper's language and sends one when tapped", async () => {
		const transport = new FakeTransport([
			{ type: "text_delta", delta: "Here are two runners." },
			{
				type: "done",
				threadId: "thread-1",
				usage: {},
				suggestions: ["fit", "unknown", "show_more"],
			},
		]);
		setup(transport);
		fireEvent.change(screen.getByRole("textbox"), { target: { value: "runners" } });
		fireEvent.keyDown(screen.getByRole("textbox"), { key: "Enter" });
		const fit = await screen.findByRole("button", { name: "How does it fit?" });
		expect(screen.getByRole("button", { name: "Show more" })).toBeTruthy();
		fireEvent.click(fit);
		await waitFor(() => expect(transport.inputs[1]?.message).toBe("How does it fit?"));
	});

	it("records a thumbs up or down on a reply", async () => {
		const transport = new FakeTransport([
			{ type: "text_delta", delta: "It runs small." },
			{ type: "done", threadId: "thread-1", usage: {}, turnId: "turn-00001" },
		]);
		setup(transport);
		fireEvent.change(screen.getByRole("textbox"), { target: { value: "fit?" } });
		fireEvent.keyDown(screen.getByRole("textbox"), { key: "Enter" });
		const down = await screen.findByRole("button", { name: "Not helpful" });
		fireEvent.click(down);
		expect(down.getAttribute("aria-pressed")).toBe("true");
		expect(transport.ratings).toEqual([["thread-1", "turn-00001", "down"]]);
	});

	it("shows a product's rating and swipes through its images", async () => {
		const transport = new FakeTransport([
			{
				type: "product_cards",
				items: [
					card({
						rating: 4.8,
						ratingCount: 90,
						imageUrls: [
							"https://shop.example/a.webp",
							"https://shop.example/b.webp",
							"javascript:alert(1)",
						],
					}),
				],
			},
			{ type: "done", threadId: "t", usage: {} },
		]);
		const { view } = setup(transport);
		await ask("runners");
		expect(screen.getByText("Rated 4.8 out of 5 from 90 ratings")).toBeTruthy();
		const images = [...view.container.querySelectorAll("img")].map((i) => i.getAttribute("src"));
		expect(images).toEqual(["https://shop.example/a.webp", "https://shop.example/b.webp"]);
	});

	it("labels a product that ships later", async () => {
		const transport = new FakeTransport([
			{ type: "product_cards", items: [card({ availability: "preorder", badges: ["New"] })] },
			{ type: "done", threadId: "t", usage: {} },
		]);
		setup(transport);
		await ask("runners");
		expect(screen.getByText("Preorder")).toBeTruthy();
		expect(screen.getByText("New")).toBeTruthy();
	});

	it("never navigates to a URL that isn't https", async () => {
		const transport = new FakeTransport([
			{ type: "product_cards", items: [card({ url: "javascript:alert(1)" })] },
			{ type: "done", threadId: "t", usage: {} },
		]);
		const { navigate } = setup(transport);
		await ask("runners");
		fireEvent.click(screen.getByLabelText("Runner 530"));
		expect(navigate).not.toHaveBeenCalled();
	});

	it("falls back to the product page when checkout returns an unsafe URL", async () => {
		const transport = new FakeTransport();
		transport.checkout = async () => "javascript:alert(1)";
		const { navigate } = setup(transport);
		await ask("runners");
		fireEvent.click(screen.getByRole("button", { name: "43" }));
		fireEvent.click(screen.getByRole("button", { name: "Add to cart" }));
		await waitFor(() => expect(navigate).toHaveBeenCalledWith("https://shop.example/p/p1"));
		expect(navigate).toHaveBeenCalledTimes(1);
	});

	it("starts one turn when two messages are sent in the same tick", async () => {
		const { transport, emit, ref } = setup();
		act(() => {
			ref.current?.send("first");
			ref.current?.send("second");
		});
		await screen.findByText("Runner 530");
		expect(transport.inputs.map((i) => i.message)).toEqual(["first"]);
		expect(emit.mock.calls.filter(([name]) => name === "message_sent")).toHaveLength(1);
	});

	it("renders size advice, reviews and the support button", async () => {
		const transport = new FakeTransport([
			{
				type: "size_advice",
				brand: "NB",
				model: "530",
				verdict: "runs_small",
				magnitude: "half_size",
				recommendedSize: "43.5",
				notes: "",
				sources: [{ title: "Fit", url: "https://fit.example" }],
			},
			{
				type: "review_summary",
				brand: "NB",
				model: "530",
				sentiment: "positive",
				reviewCountText: "~420 reviews on RunRepeat",
				pros: ["comfy"],
				cons: ["sole wears"],
				sources: [{ title: "Bad", url: "javascript:alert(1)" }],
			},
			{ type: "support_escalation", label: "Talk to a human", url: "https://t.me/help" },
			{ type: "done", threadId: "t", usage: {} },
		]);
		setup(transport);
		fireEvent.change(screen.getByRole("textbox"), { target: { value: "fit?" } });
		fireEvent.keyDown(screen.getByRole("textbox"), { key: "Enter" });
		expect(await screen.findByText("Runs small")).toBeTruthy();
		expect(screen.getByText("43.5")).toBeTruthy();
		expect(screen.getByText(/~420 reviews on RunRepeat/)).toBeTruthy();
		expect(screen.queryByText("Bad")).toBeNull();
		const support = screen.getByRole("link", { name: /Talk to a human/ });
		expect(support.getAttribute("href")).toBe("https://t.me/help");
		expect(support.getAttribute("rel")).toContain("noopener");
	});

	it("renders generic cards and runs their actions through the host", async () => {
		const generic = {
			type: "card" as const,
			id: "slot-1",
			title: "In-store fitting",
			subtitle: "Tbilisi Mall",
			body: "Bring your **running** shoes.",
			imageUrl: "javascript:alert(1)",
			badges: ["Free"],
			fields: [{ label: "Next slot", value: "Saturday 11:00" }],
			actions: [
				{
					kind: "link" as const,
					label: "Map",
					url: "https://maps.example/x",
					message: null,
					name: null,
				},
				{
					kind: "link" as const,
					label: "Evil",
					url: "javascript:alert(1)",
					message: null,
					name: null,
				},
				{
					kind: "message" as const,
					label: "Other times",
					url: null,
					message: "Any later slots?",
					name: null,
				},
				{ kind: "host" as const, label: "Book", url: null, message: null, name: "book_fitting" },
			],
			sources: [],
		};
		const transport = new FakeTransport([generic, { type: "done", threadId: "t", usage: {} }]);
		const { emit } = setup(transport, {}, ["card_action"]);
		fireEvent.change(screen.getByRole("textbox"), { target: { value: "fitting?" } });
		fireEvent.keyDown(screen.getByRole("textbox"), { key: "Enter" });
		expect(await screen.findByText("In-store fitting")).toBeTruthy();
		expect(screen.getByText("Saturday 11:00")).toBeTruthy();
		expect(screen.getByText("running").tagName).toBe("STRONG");
		expect(document.querySelector("img")).toBeNull();
		expect(screen.queryByRole("link", { name: /Evil/ })).toBeNull();
		const map = screen.getByRole("link", { name: /Map/ });
		expect(map.getAttribute("href")).toBe("https://maps.example/x");
		expect(fireEvent.click(map)).toBe(false);

		fireEvent.click(screen.getByRole("button", { name: "Book" }));
		expect(emit).toHaveBeenCalledWith("card_action", {
			card: generic,
			action: expect.objectContaining({ name: "book_fitting" }),
		});
		fireEvent.click(screen.getByRole("button", { name: "Other times" }));
		expect(transport.inputs).toHaveLength(1);
	});

	it("sends a generic card's message action when the host doesn't handle it", async () => {
		const transport = new FakeTransport([
			{
				type: "card",
				id: null,
				title: "More options",
				subtitle: "",
				body: "",
				imageUrl: null,
				badges: [],
				fields: [],
				actions: [
					{ kind: "message", label: "Show more", url: null, message: "Show me more", name: null },
				],
				sources: [],
			},
			{ type: "done", threadId: "t", usage: {} },
		]);
		setup(transport);
		fireEvent.change(screen.getByRole("textbox"), { target: { value: "options" } });
		fireEvent.keyDown(screen.getByRole("textbox"), { key: "Enter" });
		fireEvent.click(await screen.findByRole("button", { name: "Show more" }));
		await waitFor(() => expect(transport.inputs.at(-1)?.message).toBe("Show me more"));
	});

	it("shows a retryable error and retries the last message", async () => {
		const transport = new FakeTransport();
		transport.fail = new Error("network");
		setup(transport);
		fireEvent.change(screen.getByRole("textbox"), { target: { value: "hello" } });
		fireEvent.keyDown(screen.getByRole("textbox"), { key: "Enter" });
		const retry = await screen.findByRole("button", { name: "Retry" });
		transport.fail = null;
		fireEvent.click(retry);
		await screen.findByText("Runner 530");
		expect(transport.inputs.map((i) => i.message)).toEqual(["hello", "hello"]);
	});

	it("shows rate-limit messages from the server and doesn't offer retry for 4xx", async () => {
		const transport = new FakeTransport();
		transport.fail = new ApiError(403, "origin_not_allowed", "nope");
		setup(transport);
		fireEvent.change(screen.getByRole("textbox"), { target: { value: "x" } });
		fireEvent.keyDown(screen.getByRole("textbox"), { key: "Enter" });
		expect(await screen.findByText(/Something went wrong/)).toBeTruthy();
		expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
	});

	it("greets in the page's language when the tenant wrote one", () => {
		document.documentElement.lang = "ka";
		try {
			setup(undefined, {
				content: {
					greeting: "Hi!",
					starterPrompts: ["Find runners"],
					locales: { ka: { greeting: "გამარჯობა!", starterPrompts: ["სპორტული ფეხსაცმელი"] } },
				},
			});
			expect(screen.getByText("გამარჯობა!")).toBeTruthy();
			expect(screen.getByRole("button", { name: "სპორტული ფეხსაცმელი" })).toBeTruthy();
			expect(screen.queryByText("Hi!")).toBeNull();
		} finally {
			document.documentElement.lang = "";
		}
	});

	it("moves the launcher where the shopper drags it, without opening", async () => {
		render(<Widget config={config()} transport={new FakeTransport()} />);
		const launcher = screen.getByRole("button", { name: "Open shopping assistant" });
		const at = { clientX: 990, clientY: 730, pointerId: 1, button: 0 };
		fireEvent.pointerDown(launcher, at);
		fireEvent.pointerMove(launcher, { ...at, clientX: 400, clientY: 330 });
		fireEvent.pointerUp(launcher, { ...at, clientX: 100, clientY: 330 });
		fireEvent.click(launcher);
		expect(screen.queryByRole("dialog")).toBeNull();
		const saved = JSON.parse(localStorage.getItem("asku:launcher:pk_test_shop") ?? "null");
		expect(saved.side).toBe("left");
		expect(saved.bottom).toBeGreaterThan(20);
		await waitFor(() => expect(launcher.style.bottom).toBe(`${saved.bottom}px`));
		expect(launcher.className).toContain("left-5");

		// A press that doesn't travel is still a click.
		fireEvent.pointerDown(launcher, at);
		fireEvent.pointerUp(launcher, { ...at, clientX: 993 });
		fireEvent.click(launcher);
		expect(screen.getByRole("dialog")).toBeTruthy();
	});

	it("puts the launcher back where the shopper left it", () => {
		localStorage.setItem(
			"asku:launcher:pk_test_shop",
			JSON.stringify({ side: "left", bottom: 300 }),
		);
		render(<Widget config={config()} transport={new FakeTransport()} />);
		const launcher = screen.getByRole("button", { name: "Open shopping assistant" });
		expect(launcher.style.bottom).toBe("300px");
		expect(launcher.className).toContain("left-5");
	});

	it("starter prompts send immediately", async () => {
		const { transport } = setup(undefined, {
			content: { greeting: "", starterPrompts: ["Find runners"] },
		});
		fireEvent.click(screen.getByRole("button", { name: "Find runners" }));
		await screen.findByText("Runner 530");
		expect(transport.inputs[0]?.message).toBe("Find runners");
	});

	it("is controllable through its ref and reports open/close", async () => {
		const navigate = vi.fn();
		const emit = vi.fn();
		const ref = createRef<WidgetController>();
		render(
			<Widget
				config={config()}
				transport={new FakeTransport()}
				navigate={navigate}
				emit={emit}
				ref={ref}
			/>,
		);
		expect(screen.queryByRole("dialog")).toBeNull();
		act(() => ref.current?.open());
		expect(screen.getByRole("dialog")).toBeTruthy();
		expect(emit).toHaveBeenCalledWith("open", {});
		fireEvent.keyDown(screen.getByRole("textbox"), { key: "Escape" });
		await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
		expect(emit).toHaveBeenCalledWith("close", {});
		act(() => ref.current?.send("via api"));
		expect(await screen.findByText("Runner 530")).toBeTruthy();

		emit.mockClear();
		act(() => {
			ref.current?.open();
			ref.current?.toggle();
			ref.current?.toggle();
		});
		expect(emit.mock.calls.map(([name]) => name)).toEqual(["close", "open"]);
	});

	it("keeps the panel beside a moved launcher as the window resizes", () => {
		localStorage.setItem(
			"asku:launcher:pk_test_shop",
			JSON.stringify({ side: "right", bottom: 500 }),
		);
		const height = window.innerHeight;
		try {
			window.innerHeight = 768;
			setup();
			const dialog = screen.getByRole("dialog");
			// More room below the launcher than above: the panel hangs from the top.
			expect(dialog.style.top).toBe("292px");
			act(() => {
				window.innerHeight = 1068;
				window.dispatchEvent(new Event("resize"));
			});
			// The window grew: now there is more room above, so the panel sits over the launcher.
			expect(dialog.style.top).toBe("");
			expect(dialog.style.bottom).toBe("580px");
		} finally {
			window.innerHeight = height;
		}
	});

	it("keeps the conversation across remounts (same tab navigation)", async () => {
		const first = setup();
		await ask("persist me");
		await waitFor(() => expect(screen.getByLabelText("Send")).toBeTruthy());
		first.view.unmount();
		setup();
		expect(screen.getByText("persist me")).toBeTruthy();
		expect(screen.getByText("Runner 530")).toBeTruthy();
	});

	it("uses Georgian strings for ka", () => {
		render(
			<Widget config={config({ locale: "ka" })} transport={new FakeTransport()} defaultOpen />,
		);
		expect(screen.getByRole("textbox").getAttribute("placeholder")).toContain("იკითხეთ");
	});
});
