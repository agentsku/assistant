import { type ComponentType, useEffect, useRef } from "react";
import { useWidget } from "../context";
import type { CardEvent } from "../protocol";
import type { Message as ChatMessage, ChatState } from "../state/chat";
import { ActivityStatus } from "./ActivityStatus";
import { RichText } from "./RichText";

/** A card in a message, drawn by the renderer registered for its type; unknown types draw nothing. */
function MessageCard({ card }: { card: CardEvent }) {
	const { renderers } = useWidget();
	const Renderer = renderers[card.type] as ComponentType<{ card: CardEvent }> | undefined;
	return Renderer ? <Renderer card={card} /> : null;
}

/** One message: the shopper's text, or the assistant's text and cards with any error. */
function Message({ message, onRetry }: { message: ChatMessage; onRetry: () => void }) {
	const { t } = useWidget();
	if (message.role === "user") {
		const text = message.parts[0]?.kind === "text" ? message.parts[0].text : "";
		return (
			<div className="flex justify-end">
				<p className="sr-only">{t.youSaid}:</p>
				<div className="max-w-[85%] whitespace-pre-wrap break-words rounded-asku rounded-ee-sm border border-line bg-raised px-3 py-2 text-sm text-fg-2">
					{text}
				</div>
			</div>
		);
	}
	return (
		<div className="space-y-3 text-sm">
			<p className="sr-only">{t.assistantSaid}:</p>
			{message.parts.map((part, i) =>
				part.kind === "text" ? (
					// biome-ignore lint/suspicious/noArrayIndexKey: parts are append-only
					<RichText key={i} text={part.text} />
				) : (
					// biome-ignore lint/suspicious/noArrayIndexKey: parts are append-only
					<MessageCard key={i} card={part.card} />
				),
			)}
			{message.error && (
				<div className="flex items-center gap-3 rounded-asku border border-rose-400/50 bg-rose-500/10 px-3 py-2 text-xs">
					<span className="flex-1">{message.error.message}</span>
					{message.error.retryable && (
						<button type="button" onClick={onRetry} className="font-semibold underline">
							{t.retry}
						</button>
					)}
				</div>
			)}
		</div>
	);
}

/** The conversation: the greeting and starter prompts, then the messages and what is happening. */
export function Thread({
	state,
	onSend,
	onRetry,
}: {
	state: ChatState;
	onSend: (text: string) => void;
	onRetry: () => void;
}) {
	const { config, t, language } = useWidget();
	// The page's language when the tenant wrote it, else the default locale's text.
	const content = config.content.locales[language] ?? config.content;
	const viewport = useRef<HTMLDivElement>(null);
	const pinned = useRef(true);

	useEffect(() => {
		const el = viewport.current;
		if (el && pinned.current) el.scrollTop = el.scrollHeight;
	});

	const last = state.messages.at(-1);
	const waiting = state.running && last?.role === "assistant" && last.parts.length === 0;

	return (
		<div
			ref={viewport}
			onScroll={(e) => {
				const el = e.currentTarget;
				pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 48;
			}}
			className="@container flex-1 overflow-y-auto overscroll-contain px-4 py-4"
			role="log"
			aria-live="polite"
		>
			{state.messages.length === 0 ? (
				<div className="space-y-4">
					<p className="text-sm">{content.greeting || t.greeting}</p>
					{content.starterPrompts.length > 0 && (
						<ul className="flex flex-col items-start gap-2">
							{content.starterPrompts.map((prompt) => (
								<li key={prompt}>
									<button
										type="button"
										onClick={() => onSend(prompt)}
										className="rounded-full border border-line px-3 py-1.5 text-start text-xs hover:border-accent hover:text-accent-text"
									>
										{prompt}
									</button>
								</li>
							))}
						</ul>
					)}
				</div>
			) : (
				<div className="space-y-4">
					{state.messages.map((m) => (
						<Message key={m.id} message={m} onRetry={onRetry} />
					))}
				</div>
			)}
			{(state.status || waiting) && (
				<div className="mt-3">
					<ActivityStatus label={state.status ?? t.thinking} />
				</div>
			)}
		</div>
	);
}
