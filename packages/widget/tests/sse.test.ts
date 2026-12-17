import { describe, expect, it } from "vitest";
import { SSEParser } from "../src/api/sse";
import { CARD_TYPES, type ServerEvent } from "../src/protocol";

function parse(chunks: string[]): ServerEvent[] {
	const events: ServerEvent[] = [];
	const parser = new SSEParser((e) => events.push(e));
	for (const c of chunks) parser.push(c);
	parser.end();
	return events;
}

describe("SSEParser", () => {
	it("accepts every card event type, including generic cards", () => {
		const frames = CARD_TYPES.map((type) => `event: ${type}\ndata: {"title":"x"}\n\n`).join("");
		expect(parse([frames]).map((e) => e.type)).toEqual([...CARD_TYPES]);
		expect(parse(['event: card_v2\ndata: {"title":"x"}\n\n'])).toEqual([]);
	});

	it("parses frames split across arbitrary chunks", () => {
		const body =
			'event: status\ndata: {"label":"Searching"}\n\nevent: text_delta\ndata: {"delta":"Hi"}\n\n';
		const chunked = body.match(/.{1,7}/gs) ?? [];
		expect(parse(chunked)).toEqual([
			{ type: "status", label: "Searching" },
			{ type: "text_delta", delta: "Hi" },
		]);
	});

	it("handles CRLF, comments, multi-line data and a missing final blank line", () => {
		const events = parse([
			': keepalive\r\n\r\nevent: done\r\ndata: {"threadId":\r\ndata: "t1","usage":{}}',
		]);
		expect(events).toEqual([{ type: "done", threadId: "t1", usage: {} }]);
	});

	it("drops unknown events and malformed JSON without stopping", () => {
		const events = parse([
			'event: future_thing\ndata: {"x":1}\n\n',
			"event: status\ndata: {nope\n\n",
			'event: status\ndata: ["array"]\n\n',
			'event: status\ndata: {"label":"ok"}\n\n',
		]);
		expect(events).toEqual([{ type: "status", label: "ok" }]);
	});

	it("never lets the payload override the event type", () => {
		expect(parse(['event: status\ndata: {"type":"done","label":"x"}\n\n'])).toEqual([
			{ type: "status", label: "x" },
		]);
	});
});
