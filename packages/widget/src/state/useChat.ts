import { useCallback, useEffect, useReducer, useRef } from "react";
import type { AssistantTransport } from "../api/client";
import { ApiError } from "../api/client";
import type { PageContext } from "../protocol";
import { chatReducer, EMPTY, lastUserText, loadState, type Rating, saveState } from "./chat";

function sessionStore(): Storage | null {
	try {
		return window.sessionStorage;
	} catch {
		return null;
	}
}

let counter = 0;
const nextId = () => `${Date.now().toString(36)}-${(counter++).toString(36)}`;

/** Chat state bound to a transport, persisted per publishable key in sessionStorage. */
export function useChat(
	transport: AssistantTransport,
	storageKey: string,
	locale: string,
	fallbackError: string,
	page: () => PageContext | null = () => null,
) {
	const [state, dispatch] = useReducer(chatReducer, storageKey, (key) =>
		loadState(sessionStore(), key),
	);
	const abort = useRef<AbortController | null>(null);
	// Set synchronously on send: `state.running` only updates on the next render, so two sends in
	// one tick (a double tap, or AgentSKU.send twice) would both pass a check of it.
	const busy = useRef(false);
	const stateRef = useRef(state);
	stateRef.current = state;

	useEffect(() => {
		if (!state.running) saveState(sessionStore(), storageKey, state);
	}, [state, storageKey]);

	useEffect(() => () => abort.current?.abort(), []);

	const run = useCallback(
		async (message: string) => {
			const controller = new AbortController();
			abort.current = controller;
			dispatch({ type: "send", id: nextId(), text: message });
			try {
				await transport.chat(
					{ message, threadId: stateRef.current.threadId, locale, page: page() },
					(event) => dispatch({ type: "event", event }),
					controller.signal,
				);
				dispatch({ type: "finish" });
			} catch (error) {
				if (controller.signal.aborted) {
					dispatch({ type: "finish" });
					return;
				}
				const retryable = !(error instanceof ApiError) || error.status >= 429;
				const text =
					error instanceof ApiError && error.status === 429 ? error.message : fallbackError;
				dispatch({ type: "fail", message: text, retryable });
			} finally {
				busy.current = false;
			}
		},
		[transport, locale, fallbackError, page],
	);

	/** Start a turn; false when the text is blank or a turn is already running. */
	const send = useCallback(
		(text: string): boolean => {
			const message = text.trim();
			if (!message || busy.current) return false;
			busy.current = true;
			void run(message);
			return true;
		},
		[run],
	);

	const stop = useCallback(() => abort.current?.abort(), []);
	const retry = useCallback(() => {
		const text = lastUserText(stateRef.current);
		if (text) send(text);
	}, [send]);
	const reset = useCallback(() => {
		abort.current?.abort();
		dispatch({ type: "reset" });
		saveState(sessionStore(), storageKey, EMPTY);
	}, [storageKey]);

	/** The conversation's id once the server named one; stable, so callbacks needn't change. */
	const threadId = useCallback(() => stateRef.current.threadId, []);

	/** Rate a reply: shown at once, then sent; a rating that can't be saved isn't retried. */
	const rate = useCallback(
		(id: string, rating: Rating) => {
			const thread = stateRef.current.threadId;
			const turn = stateRef.current.messages.find((m) => m.id === id)?.turnId;
			dispatch({ type: "rate", id, rating });
			if (thread && turn) transport.feedback(thread, turn, rating).catch(() => undefined);
		},
		[transport],
	);

	return { state, send, stop, retry, reset, threadId, rate };
}
