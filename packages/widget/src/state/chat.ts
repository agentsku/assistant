import { type CardEvent, isCardEvent, type ServerEvent } from "../protocol";

export type Part = { kind: "text"; text: string } | { kind: "card"; card: CardEvent };

export interface Message {
	id: string;
	role: "user" | "assistant";
	parts: Part[];
	error?: { message: string; retryable: boolean };
	/** The server's id for the turn that produced this reply, for feedback on it. */
	turnId?: string;
	/** The shopper's thumbs up or down on this reply. */
	rating?: Rating;
}

export interface ChatState {
	messages: Message[];
	status: string | null;
	running: boolean;
	threadId: string | null;
	/** Quick replies after the latest turn, as codes; cleared when the shopper sends. */
	suggestions: string[];
}

export type ChatAction =
	| { type: "send"; id: string; text: string }
	| { type: "event"; event: ServerEvent }
	| { type: "fail"; message: string; retryable: boolean }
	| { type: "finish" }
	| { type: "rate"; id: string; rating: Rating }
	| { type: "reset" };

export type Rating = "up" | "down";

export const EMPTY: ChatState = {
	messages: [],
	status: null,
	running: false,
	threadId: null,
	suggestions: [],
};

function updateLast(state: ChatState, update: (message: Message) => Message): ChatState {
	const last = state.messages.at(-1);
	if (last?.role !== "assistant") return state;
	return { ...state, messages: [...state.messages.slice(0, -1), update(last)] };
}

/** The chat state machine: pure, so every transition is unit-tested. */
export function chatReducer(state: ChatState, action: ChatAction): ChatState {
	switch (action.type) {
		case "send":
			return {
				...state,
				suggestions: [],
				running: true,
				status: null,
				messages: [
					...state.messages,
					{ id: `u-${action.id}`, role: "user", parts: [{ kind: "text", text: action.text }] },
					{ id: `a-${action.id}`, role: "assistant", parts: [] },
				],
			};
		case "event":
			return applyEvent(state, action.event);
		case "fail":
			return {
				...updateLast(state, (m) => ({
					...m,
					error: { message: action.message, retryable: action.retryable },
				})),
				running: false,
				status: null,
			};
		case "finish": {
			const cleaned = updateLast(state, (m) => m);
			const last = cleaned.messages.at(-1);
			const messages =
				last && last.role === "assistant" && last.parts.length === 0 && !last.error
					? cleaned.messages.slice(0, -1)
					: cleaned.messages;
			return { ...cleaned, messages, running: false, status: null };
		}
		case "rate":
			return {
				...state,
				messages: state.messages.map((m) =>
					m.id === action.id ? { ...m, rating: action.rating } : m,
				),
			};
		case "reset":
			return EMPTY;
	}
}

function applyEvent(state: ChatState, event: ServerEvent): ChatState {
	switch (event.type) {
		case "status":
			return { ...state, status: event.label };
		case "text_delta":
			return {
				...updateLast(state, (m) => {
					const last = m.parts.at(-1);
					if (last?.kind === "text") {
						return {
							...m,
							parts: [...m.parts.slice(0, -1), { kind: "text", text: last.text + event.delta }],
						};
					}
					return { ...m, parts: [...m.parts, { kind: "text", text: event.delta }] };
				}),
				status: null,
			};
		case "error":
			return chatReducer(state, {
				type: "fail",
				message: event.message,
				retryable: event.retryable,
			});
		case "done":
			return {
				...updateLast(state, (m) => (event.turnId ? { ...m, turnId: event.turnId } : m)),
				threadId: event.threadId,
				suggestions: event.suggestions ?? [],
			};
		default:
			if (!isCardEvent(event)) return state;
			return updateLast(state, (m) => ({
				...m,
				parts: [...m.parts, { kind: "card", card: event }],
			}));
	}
}

/** The last user message, for retrying after a failure. */
export function lastUserText(state: ChatState): string | null {
	for (let i = state.messages.length - 1; i >= 0; i--) {
		const m = state.messages[i];
		if (m?.role === "user") {
			const part = m.parts[0];
			return part?.kind === "text" ? part.text : null;
		}
	}
	return null;
}

const MAX_STORED = 40;

/** Persisted conversation, so it survives navigating to a product page in the same tab. */
export function loadState(storage: Storage | null, key: string): ChatState {
	try {
		const raw = storage?.getItem(key);
		if (!raw) return EMPTY;
		const parsed = JSON.parse(raw) as Partial<ChatState>;
		if (!Array.isArray(parsed.messages)) return EMPTY;
		return {
			...EMPTY,
			messages: parsed.messages.filter((m) => !m.error),
			threadId: typeof parsed.threadId === "string" ? parsed.threadId : null,
		};
	} catch {
		return EMPTY;
	}
}

export function saveState(storage: Storage | null, key: string, state: ChatState): void {
	try {
		storage?.setItem(
			key,
			JSON.stringify({ messages: state.messages.slice(-MAX_STORED), threadId: state.threadId }),
		);
	} catch {
		// Storage full or blocked (private mode): the conversation just won't persist.
	}
}
