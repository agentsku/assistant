import { useEffect, useRef } from "react";
import { CardView } from "../cards/CardView";
import { useWidget } from "../context";
import type { ChatState, Message } from "../state/chat";
import { RichText } from "./RichText";
import { StatusPill } from "./StatusPill";

function MessageView({ message, onRetry }: { message: Message; onRetry: () => void }) {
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
					<CardView key={i} card={part.card} />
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

export function Thread({
	state,
	onSend,
	onRetry,
}: {
	state: ChatState;
	onSend: (text: string) => void;
	onRetry: () => void;
}) {
	const { config, t } = useWidget();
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
					<p className="text-sm">{config.content.greeting || t.greeting}</p>
					{config.content.starterPrompts.length > 0 && (
						<ul className="flex flex-col items-start gap-2">
							{config.content.starterPrompts.map((prompt) => (
								<li key={prompt}>
									<button
										type="button"
										onClick={() => onSend(prompt)}
										className="rounded-full border border-line px-3 py-1.5 text-start text-xs hover:border-accent hover:text-accent-text-text"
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
						<MessageView key={m.id} message={m} onRetry={onRetry} />
					))}
				</div>
			)}
			{(state.status || waiting) && (
				<div className="mt-3">
					<StatusPill label={state.status ?? t.thinking} />
				</div>
			)}
		</div>
	);
}
