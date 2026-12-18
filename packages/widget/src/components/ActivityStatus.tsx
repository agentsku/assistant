import { Avatar } from "./Avatar";

/** What the assistant is doing ("Thinking…", a tool's status): its avatar and typing dots. */
export function ActivityStatus({ label }: { label: string }) {
	return (
		<div
			role="status"
			className="flex items-center gap-2.5 motion-safe:animate-[asku-in_180ms_ease-out]"
		>
			<Avatar size={26} />
			<span className="flex items-center gap-2 rounded-full bg-raised px-3 py-1.5 text-xs text-muted">
				<span className="flex gap-1" aria-hidden>
					{[0, 1, 2].map((i) => (
						<span
							key={i}
							className="size-1.5 rounded-full bg-accent-text motion-safe:animate-[asku-dot_1.1s_ease-in-out_infinite]"
							style={{ animationDelay: `${i * 140}ms` }}
						/>
					))}
				</span>
				{label}
			</span>
		</div>
	);
}
