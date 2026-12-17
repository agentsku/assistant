import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { createRef, useRef } from "react";
import { afterEach, describe, expect, it } from "vitest";
import { useFocusTrap } from "../src/components/useFocusTrap";
import { DEFAULT_API, resolveConfig } from "../src/config";
import { Widget, type WidgetController } from "../src/Widget";
import { card, FakeTransport, remote } from "./fakes";

afterEach(() => {
	cleanup();
	sessionStorage.clear();
});

function Trap({ active }: { active: boolean }) {
	const ref = useRef<HTMLDivElement>(null);
	useFocusTrap(ref, active);
	return (
		<>
			<button type="button">outside</button>
			<div ref={ref}>
				<button type="button">first</button>
				<button type="button" disabled>
					disabled
				</button>
				<button type="button">last</button>
			</div>
		</>
	);
}

describe("useFocusTrap", () => {
	it("wraps Tab and Shift+Tab inside the container", () => {
		render(<Trap active />);
		const first = screen.getByText("first");
		const last = screen.getByText("last");
		last.focus();
		fireEvent.keyDown(last, { key: "Tab" });
		expect(document.activeElement).toBe(first);
		fireEvent.keyDown(first, { key: "Tab", shiftKey: true });
		expect(document.activeElement).toBe(last);
	});

	it("does nothing when inactive", () => {
		render(<Trap active={false} />);
		const last = screen.getByText("last");
		last.focus();
		fireEvent.keyDown(last, { key: "Tab" });
		expect(document.activeElement).toBe(last);
	});
});

describe("Widget focus", () => {
	it("returns focus to the launcher when the panel closes", () => {
		const ref = createRef<WidgetController>();
		render(
			<Widget
				config={resolveConfig({ key: "k", apiBase: DEFAULT_API }, remote())}
				transport={new FakeTransport()}
				ref={ref}
			/>,
		);
		act(() => ref.current?.open());
		expect(document.activeElement).toBe(screen.getByRole("textbox"));
		act(() => ref.current?.close());
		expect(document.activeElement).toBe(
			screen.getByRole("button", { name: "Open shopping assistant" }),
		);
	});
});

describe("launcher", () => {
	it("draws the AgentSKU Assistant mark served by the API", () => {
		const { container } = render(
			<Widget
				config={resolveConfig({ key: "k", apiBase: "https://scoutelle.com/assistant" }, remote())}
				transport={new FakeTransport()}
			/>,
		);
		const mark = container.querySelector("[data-mark]") as HTMLElement;
		expect(mark.style.getPropertyValue("mask-image") || mark.style.maskImage).toContain(
			"https://scoutelle.com/assistant/widget/assistant-mark.svg",
		);
	});

	it("shows the merchant's own icon instead when one is set", () => {
		const { container } = render(
			<Widget
				config={resolveConfig(
					{ key: "k", apiBase: DEFAULT_API },
					remote({
						branding: {
							logoUrl: null,
							launcherIconUrl: "https://shop.example/icon.png",
							showPoweredBy: true,
						},
					}),
				)}
				transport={new FakeTransport()}
			/>,
		);
		expect(container.querySelector("[data-mark]")).toBeNull();
		expect(container.querySelector("button img")?.getAttribute("src")).toBe(
			"https://shop.example/icon.png",
		);
	});
});

describe("product images", () => {
	it("falls back to a placeholder when an image fails to load", async () => {
		const transport = new FakeTransport([
			{ type: "product_cards", items: [card({ imageUrl: "https://cdn.example/broken.jpg" })] },
			{ type: "done", threadId: "t", usage: {} },
		]);
		const { container } = render(
			<Widget
				config={resolveConfig({ key: "k", apiBase: DEFAULT_API }, remote())}
				transport={transport}
				defaultOpen
			/>,
		);
		fireEvent.change(screen.getByRole("textbox"), { target: { value: "x" } });
		fireEvent.keyDown(screen.getByRole("textbox"), { key: "Enter" });
		await screen.findByText("Runner 530");
		const img = container.querySelector("article img") as HTMLImageElement;
		expect(img.getAttribute("src")).toBe("https://cdn.example/broken.jpg");
		expect(img.getAttribute("referrerpolicy")).toBe("no-referrer");
		fireEvent.error(img);
		expect(container.querySelector("article img")).toBeNull();
		expect(container.querySelector("article svg")).toBeTruthy();
	});
});
