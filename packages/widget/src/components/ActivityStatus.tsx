/** What the assistant is doing ("Thinking…", a tool's status), with a pulsing dot. */
export function ActivityStatus({ label }: { label: string }) {
	return (
		<div role="status" className="flex items-center gap-2 text-xs text-muted">
			<span className="relative flex size-2">
				<span className="absolute inline-flex size-full rounded-full bg-accent opacity-60 motion-safe:animate-ping" />
				<span className="relative inline-flex size-2 rounded-full bg-accent" />
			</span>
			{label}
		</div>
	);
}
