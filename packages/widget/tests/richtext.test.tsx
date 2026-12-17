import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { blocks, RichText } from "../src/components/RichText";

afterEach(cleanup);

describe("RichText", () => {
	it("renders paragraphs, lists, bold and safe links", () => {
		const { container } = render(
			<RichText
				text={"Top picks:\n- **Runner** 530\n- [Guide](https://shop.example/g)\n\n1. one\n2. two"}
			/>,
		);
		expect(container.querySelectorAll("ul li")).toHaveLength(2);
		expect(container.querySelectorAll("ol li")).toHaveLength(2);
		expect(container.querySelector("strong")?.textContent).toBe("Runner");
		const link = container.querySelector("a");
		expect(link?.getAttribute("href")).toBe("https://shop.example/g");
		expect(link?.getAttribute("rel")).toContain("noopener");
	});

	it("never renders HTML or unsafe links", () => {
		const { container } = render(
			<RichText text={'<img src=x onerror="alert(1)"> [click](javascript:alert(1))'} />,
		);
		expect(container.querySelector("img")).toBeNull();
		expect(container.querySelector("a")).toBeNull();
		expect(container.textContent).toContain("<img src=x");
		expect(container.textContent).toContain("click");
	});

	it("splits blocks", () => {
		expect(blocks("a\nb\n\nc").map((b) => b.kind)).toEqual(["p", "p"]);
	});
});
