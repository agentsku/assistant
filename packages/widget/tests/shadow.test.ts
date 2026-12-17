import { describe, expect, it } from "vitest";
import { adaptForShadow } from "../src/shadow";

describe("adaptForShadow", () => {
	it("moves @property initial values onto :host and retargets :root", () => {
		const css = [
			"@property --tw-shadow { syntax: '*'; inherits: false; initial-value: 0 0 #0000; }",
			"@property --tw-ring-inset { syntax: '*'; inherits: false }",
			":root, :host { --color-red: red; }",
			".shadow { box-shadow: var(--tw-shadow); }",
		].join("\n");
		const out = adaptForShadow(css);
		expect(out).not.toContain("@property");
		expect(out).not.toContain(":root");
		expect(out.startsWith(":host{--tw-shadow:0 0 #0000;--tw-ring-inset: }")).toBe(true);
		expect(out).toContain(":host, :host { --color-red: red; }");
	});

	it("leaves CSS without @property alone apart from :root", () => {
		expect(adaptForShadow(".a{color:red}")).toBe(".a{color:red}");
	});
});
