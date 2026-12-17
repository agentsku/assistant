import { type FormEvent, type KeyboardEvent, type Ref, useState } from "react";
import { useWidget } from "../context";
import { SendIcon, StopIcon } from "./icons";

export function Composer({
	running,
	onSend,
	onStop,
	ref,
}: {
	running: boolean;
	onSend: (text: string) => void;
	onStop: () => void;
	ref?: Ref<HTMLTextAreaElement>;
}) {
	const { t } = useWidget();
	const [text, setText] = useState("");

	const submit = (e?: FormEvent) => {
		e?.preventDefault();
		if (running || !text.trim()) return;
		onSend(text);
		setText("");
	};

	const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
		if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) submit(e);
	};

	return (
		<form
			onSubmit={submit}
			className="flex items-end gap-2 border-t border-line p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]"
		>
			<textarea
				ref={ref}
				value={text}
				onChange={(e) => setText(e.target.value)}
				onKeyDown={onKeyDown}
				placeholder={t.placeholder}
				aria-label={t.placeholder}
				rows={1}
				maxLength={2000}
				className="max-h-32 min-h-10 flex-1 resize-none [field-sizing:content] rounded-asku border border-line bg-raised px-3 py-2 text-base sm:text-sm placeholder:text-muted focus:border-accent focus:outline-none"
			/>
			{running ? (
				<button
					type="button"
					onClick={onStop}
					aria-label={t.stop}
					className="grid size-10 shrink-0 place-items-center rounded-full border border-line hover:bg-line"
				>
					<StopIcon />
				</button>
			) : (
				<button
					type="submit"
					aria-label={t.send}
					disabled={!text.trim()}
					className="grid size-10 shrink-0 place-items-center rounded-full bg-brand text-on-brand disabled:opacity-40"
				>
					<SendIcon />
				</button>
			)}
		</form>
	);
}
