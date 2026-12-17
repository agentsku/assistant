import { useCallback, useEffect, useReducer, useRef } from "react";
import type { AssistantTransport } from "../api/client";
import { ApiError } from "../api/client";
import { chatReducer, EMPTY, lastUserText, loadState, saveState } from "./chat";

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
) {
	const [state, dispatch] = useReducer(chatReducer, storageKey, (key) =>
		loadState(sessionStore(), key),
	);
	const abort = useRef<AbortController | null>(null);
	const stateRef = useRef(state);
	stateRef.current = state;

	useEffect(() => {
		if (!state.running) saveState(sessionStore(), storageKey, state);
	}, [state, storageKey]);

	useEffect(() => () => abort.current?.abort(), []);

	const send = useCallback(
		async (text: string) => {
			const message = text.trim();
			if (!message || stateRef.current.running) return;
			const controller = new AbortController();
			abort.current = controller;
			dispatch({ type: "send", id: nextId(), text: message });
			try {
				await transport.chat(
					{ message, threadId: stateRef.current.threadId, locale },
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
			}
		},
		[transport, locale, fallbackError],
	);

	const stop = useCallback(() => abort.current?.abort(), []);
	const retry = useCallback(() => {
		const text = lastUserText(stateRef.current);
		if (text) void send(text);
	}, [send]);
	const reset = useCallback(() => {
		abort.current?.abort();
		dispatch({ type: "reset" });
		saveState(sessionStore(), storageKey, EMPTY);
	}, [storageKey]);

	return { state, send, stop, retry, reset };
}
