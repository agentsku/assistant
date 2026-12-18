import type { PageContext, PublicConfig, ServerEvent, VariantRef } from "../protocol";
import { SSEParser } from "./sse";

export const KEY_HEADER = "X-AgentSKU-Key";

export interface ChatInput {
	message: string;
	threadId?: string | null;
	locale?: string;
	page?: PageContext | null;
}

/** The transport the UI talks to. The HTTP implementation below is the default; tests and the
 * playground swap in fakes. */
export interface AssistantTransport {
	chat(input: ChatInput, onEvent: (event: ServerEvent) => void, signal: AbortSignal): Promise<void>;
	/** Where to buy `variant`. `threadId` is the conversation, so the server adds to the basket it
	 * opened for this shopper at the store rather than opening another. */
	checkout(variant: VariantRef, threadId?: string | null): Promise<string>;
	/** Record the shopper's thumbs up or down on one reply. */
	feedback(threadId: string, turnId: string, rating: "up" | "down"): Promise<void>;
	config(): Promise<PublicConfig | null>;
}

export class ApiError extends Error {
	constructor(
		readonly status: number,
		readonly code: string,
		message: string,
	) {
		super(message);
	}
}

async function failure(response: Response): Promise<ApiError> {
	let code = "http_error";
	let message = `Request failed (${response.status})`;
	try {
		const body = (await response.json()) as { code?: string; message?: string };
		code = body.code ?? code;
		message = body.message ?? message;
	} catch {
		// Not JSON; keep the generic message.
	}
	return new ApiError(response.status, code, message);
}

/** The AgentSKU HTTP API at `apiBase`, authenticated by a publishable key. */
export class HttpTransport implements AssistantTransport {
	constructor(
		private readonly apiBase: string,
		private readonly key: string,
		private readonly fetchImpl: typeof fetch = (...args) => fetch(...args),
	) {}

	async chat(
		input: ChatInput,
		onEvent: (event: ServerEvent) => void,
		signal: AbortSignal,
	): Promise<void> {
		const response = await this.fetchImpl(`${this.apiBase}/v1/chat/stream`, {
			method: "POST",
			headers: {
				"Content-Type": "application/json",
				Accept: "text/event-stream",
				[KEY_HEADER]: this.key,
			},
			body: JSON.stringify({
				message: input.message,
				threadId: input.threadId ?? undefined,
				locale: input.locale,
				page: input.page ?? undefined,
			}),
			signal,
			credentials: "omit",
		});
		if (!response.ok || !response.body) throw await failure(response);
		const parser = new SSEParser(onEvent);
		const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
		for (;;) {
			const { done, value } = await reader.read();
			if (done) break;
			parser.push(value);
		}
		parser.end();
	}

	async checkout(variant: VariantRef, threadId?: string | null): Promise<string> {
		const response = await this.fetchImpl(`${this.apiBase}/v1/checkout`, {
			method: "POST",
			headers: { "Content-Type": "application/json", [KEY_HEADER]: this.key },
			body: JSON.stringify({ ...variant, threadId: threadId ?? undefined }),
			credentials: "omit",
		});
		if (!response.ok) throw await failure(response);
		const body = (await response.json()) as { url: string };
		return body.url;
	}

	async feedback(threadId: string, turnId: string, rating: "up" | "down"): Promise<void> {
		const response = await this.fetchImpl(`${this.apiBase}/v1/feedback`, {
			method: "POST",
			headers: { "Content-Type": "application/json", [KEY_HEADER]: this.key },
			body: JSON.stringify({ threadId, turnId, rating }),
			credentials: "omit",
		});
		if (!response.ok) throw await failure(response);
	}

	async config(): Promise<PublicConfig | null> {
		try {
			const response = await this.fetchImpl(
				`${this.apiBase}/v1/config?key=${encodeURIComponent(this.key)}`,
				{ credentials: "omit", referrerPolicy: "origin" },
			);
			return response.ok ? ((await response.json()) as PublicConfig) : null;
		} catch {
			return null;
		}
	}
}
