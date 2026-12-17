import type { ServerEvent } from "../protocol";

const KNOWN = new Set([
	"status",
	"text_delta",
	"product_cards",
	"size_advice",
	"review_summary",
	"support_escalation",
	"error",
	"done",
]);

/**
 * An incremental Server-Sent Events parser. Feed it decoded text chunks in any split; it calls
 * `onEvent` for every complete frame whose event name is part of the contract. Unknown events,
 * comments and malformed JSON are skipped so a newer server never breaks an older widget.
 */
export class SSEParser {
	private buffer = "";

	constructor(private readonly onEvent: (event: ServerEvent) => void) {}

	push(chunk: string): void {
		this.buffer += chunk.replace(/\r\n?/g, "\n");
		let end = this.buffer.indexOf("\n\n");
		while (end !== -1) {
			this.frame(this.buffer.slice(0, end));
			this.buffer = this.buffer.slice(end + 2);
			end = this.buffer.indexOf("\n\n");
		}
	}

	/** Flush a final frame that wasn't followed by a blank line. */
	end(): void {
		if (this.buffer.trim()) this.frame(this.buffer);
		this.buffer = "";
	}

	private frame(block: string): void {
		let name = "message";
		const data: string[] = [];
		for (const line of block.split("\n")) {
			if (!line || line.startsWith(":")) continue;
			const colon = line.indexOf(":");
			const field = colon === -1 ? line : line.slice(0, colon);
			let value = colon === -1 ? "" : line.slice(colon + 1);
			if (value.startsWith(" ")) value = value.slice(1);
			if (field === "event") name = value;
			else if (field === "data") data.push(value);
		}
		if (!KNOWN.has(name) || data.length === 0) return;
		try {
			const payload: unknown = JSON.parse(data.join("\n"));
			if (payload && typeof payload === "object" && !Array.isArray(payload)) {
				this.onEvent({ ...(payload as object), type: name } as ServerEvent);
			}
		} catch {
			// Malformed frames are dropped; the stream continues.
		}
	}
}
