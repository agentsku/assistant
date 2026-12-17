import { describe, expect, it } from "vitest";
import { chatReducer, EMPTY, lastUserText, loadState, saveState } from "../src/state/chat";
import { card } from "./fakes";

describe("chatReducer", () => {
	it("builds an assistant message from streamed events in order", () => {
		let s = chatReducer(EMPTY, { type: "send", id: "1", text: "runners" });
		expect(s.running).toBe(true);
		s = chatReducer(s, { type: "event", event: { type: "status", label: "Searching" } });
		expect(s.status).toBe("Searching");
		s = chatReducer(s, { type: "event", event: { type: "product_cards", items: [card()] } });
		s = chatReducer(s, { type: "event", event: { type: "text_delta", delta: "Hello " } });
		s = chatReducer(s, { type: "event", event: { type: "text_delta", delta: "there" } });
		s = chatReducer(s, { type: "event", event: { type: "done", threadId: "t1", usage: {} } });
		s = chatReducer(s, { type: "finish" });
		expect(s.running).toBe(false);
		expect(s.status).toBeNull();
		expect(s.threadId).toBe("t1");
		const reply = s.messages[1];
		expect(reply?.parts.map((p) => p.kind)).toEqual(["card", "text"]);
		expect(reply?.parts[1]).toEqual({ kind: "text", text: "Hello there" });
	});

	it("records server errors on the reply and stops running", () => {
		let s = chatReducer(EMPTY, { type: "send", id: "1", text: "x" });
		s = chatReducer(s, {
			type: "event",
			event: { type: "error", code: "agent_failed", message: "Nope", retryable: true },
		});
		expect(s.running).toBe(false);
		expect(s.messages[1]?.error).toEqual({ message: "Nope", retryable: true });
		expect(lastUserText(s)).toBe("x");
	});

	it("drops an empty reply on finish (e.g. stopped before any output)", () => {
		let s = chatReducer(EMPTY, { type: "send", id: "1", text: "x" });
		s = chatReducer(s, { type: "finish" });
		expect(s.messages.map((m) => m.role)).toEqual(["user"]);
	});

	it("ignores events when no assistant message is open", () => {
		const s = chatReducer(EMPTY, { type: "event", event: { type: "text_delta", delta: "x" } });
		expect(s.messages).toEqual([]);
	});
});

describe("persistence", () => {
	it("round-trips messages and thread id, skipping failed replies", () => {
		let s = chatReducer(EMPTY, { type: "send", id: "1", text: "hi" });
		s = chatReducer(s, { type: "event", event: { type: "text_delta", delta: "yo" } });
		s = chatReducer(s, { type: "event", event: { type: "done", threadId: "t9", usage: {} } });
		s = chatReducer(s, { type: "finish" });
		s = chatReducer(s, { type: "send", id: "2", text: "again" });
		s = chatReducer(s, { type: "fail", message: "x", retryable: true });
		saveState(sessionStorage, "k", s);
		const loaded = loadState(sessionStorage, "k");
		expect(loaded.threadId).toBe("t9");
		expect(loaded.messages.map((m) => m.id)).toEqual(["u-1", "a-1", "u-2"]);
		expect(loaded.running).toBe(false);
	});

	it("survives corrupt or missing storage", () => {
		sessionStorage.setItem("bad", "{");
		expect(loadState(sessionStorage, "bad")).toEqual(EMPTY);
		expect(loadState(null, "x")).toEqual(EMPTY);
	});
});
