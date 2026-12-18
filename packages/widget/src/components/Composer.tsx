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
		<form onSubmit={submit} className="px-3 pt-2 pb-1.5">
			<div className="asku-composer flex items-end gap-2 rounded-[22px] border border-line bg-raised p-1.5 ps-4">
				<textarea
					ref={ref}
					value={text}
					onChange={(e) => setText(e.target.value)}
					onKeyDown={onKeyDown}
					placeholder={t.placeholder}
					aria-label={t.placeholder}
					rows={1}
					maxLength={2000}
					className="max-h-32 min-h-9 flex-1 resize-none field-sizing-content bg-transparent py-1.5 text-base leading-6 text-fg outline-none placeholder:text-muted sm:text-sm"
				/>
				{running ? (
					<button
						type="button"
						onClick={onStop}
						aria-label={t.stop}
						className="grid size-9 shrink-0 place-items-center rounded-full bg-fg text-surface transition-transform active:scale-95"
					>
						<StopIcon width={16} height={16} />
					</button>
				) : (
					<button
						type="submit"
						aria-label={t.send}
						disabled={!text.trim()}
						className="grid size-9 shrink-0 place-items-center rounded-full bg-brand text-on-brand transition-[transform,background-color,color] active:scale-95 disabled:bg-line disabled:bg-none disabled:text-muted"
					>
						<SendIcon width={18} height={18} />
					</button>
				)}
			</div>
		</form>
	);
}
