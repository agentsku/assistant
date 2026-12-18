import { type ComponentType, useEffect, useRef } from "react";
import { useWidget } from "../context";
import type { CardEvent } from "../protocol";
import type { Message as ChatMessage, ChatState } from "../state/chat";
import { ActivityStatus } from "./ActivityStatus";
import { Avatar } from "./Avatar";
import { ChevronIcon, SparkIcon } from "./icons";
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
			<div className="flex justify-end motion-safe:animate-[asku-in_180ms_ease-out]">
				<p className="sr-only">{t.youSaid}:</p>
				<div className="max-w-[82%] whitespace-pre-wrap break-words rounded-[20px] rounded-ee-md bg-brand px-3.5 py-2 text-sm text-on-brand">
					{text}
				</div>
			</div>
		);
	}
	if (message.parts.length === 0 && !message.error) return null;
	return (
		<div className="flex gap-2.5 motion-safe:animate-[asku-in_200ms_ease-out]">
			<Avatar size={26} />
			<div className="min-w-0 flex-1 space-y-3 pt-0.5 text-sm leading-relaxed text-fg-2">
				<p className="sr-only">{t.assistantSaid}:</p>
				{message.parts.map((part, i) =>
					part.kind === "text" ? (
						// biome-ignore lint/suspicious/noArrayIndexKey: parts are append-only
						<RichText key={i} text={part.text} />
					) : (
						// biome-ignore lint/suspicious/noArrayIndexKey: parts are append-only
						<div key={i} className="motion-safe:animate-[asku-in_240ms_ease-out]">
							<MessageCard card={part.card} />
						</div>
					),
				)}
				{message.error && (
					<div className="flex items-center gap-3 rounded-asku bg-rose-500/10 px-3 py-2.5 text-xs text-fg ring-1 ring-rose-500/25">
						<span className="flex-1">{message.error.message}</span>
						{message.error.retryable && (
							<button
								type="button"
								onClick={onRetry}
								className="rounded-full bg-surface px-3 py-1 font-semibold shadow-card"
							>
								{t.retry}
							</button>
						)}
					</div>
				)}
			</div>
		</div>
	);
}

/** Before the first message: who the assistant is, its greeting, and questions to start with. */
function Welcome({
	greeting,
	prompts,
	onSend,
}: {
	greeting: string;
	prompts: string[];
	onSend: (text: string) => void;
}) {
	const { config, t } = useWidget();
	return (
		<div className="flex min-h-full flex-col justify-end gap-5 pb-1 motion-safe:animate-[asku-in_260ms_ease-out]">
			<div className="flex flex-col items-center gap-3 px-2 pt-4 text-center">
				<Avatar size={56} />
				<div>
					<p className="text-base font-semibold text-fg">{config.name || t.badge}</p>
					<p className="mx-auto mt-1 max-w-[30ch] text-sm leading-relaxed text-muted">{greeting}</p>
				</div>
			</div>
			{prompts.length > 0 && (
				<ul className="grid gap-2">
					{prompts.map((prompt) => (
						<li key={prompt}>
							<button
								type="button"
								onClick={() => onSend(prompt)}
								className="group flex w-full items-center gap-3 rounded-asku bg-raised px-3 py-2.5 text-start text-sm text-fg-2 transition-colors hover:bg-accent-soft hover:text-fg focus-visible:outline-2 focus-visible:outline-accent"
							>
								<span className="grid size-7 shrink-0 place-items-center rounded-full bg-surface text-accent-text shadow-card">
									<SparkIcon width={14} height={14} />
								</span>
								<span className="flex-1">{prompt}</span>
								<ChevronIcon
									width={16}
									height={16}
									className="shrink-0 text-muted transition-transform group-hover:translate-x-0.5"
								/>
							</button>
						</li>
					))}
				</ul>
			)}
		</div>
	);
}

/** The conversation: the welcome and starter prompts, then the messages and what is happening. */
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
				<Welcome
					greeting={content.greeting || t.greeting}
					prompts={content.starterPrompts}
					onSend={onSend}
				/>
			) : (
				<div className="space-y-5">
					{state.messages.map((m) => (
						<Message key={m.id} message={m} onRetry={onRetry} />
					))}
				</div>
			)}
			{(state.status || waiting) && (
				<div className="mt-4">
					<ActivityStatus label={state.status ?? t.thinking} />
				</div>
			)}
		</div>
	);
}
