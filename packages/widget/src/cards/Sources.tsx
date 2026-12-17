import { safeUrl } from "../config";
import { useWidget } from "../context";
import type { SourceLink } from "../protocol";

export function Sources({ sources }: { sources: SourceLink[] }) {
	const { t } = useWidget();
	const safe = sources.flatMap((s) => {
		const url = safeUrl(s.url);
		return url ? [{ ...s, url }] : [];
	});
	if (safe.length === 0) return null;
	return (
		<div className="mt-2 text-xs text-muted">
			<span className="font-medium">{t.sources}: </span>
			{safe.map((s, i) => (
				<span key={s.url}>
					{i > 0 && " · "}
					<a
						href={s.url}
						target="_blank"
						rel="noopener noreferrer nofollow"
						className="underline decoration-1 underline-offset-2 hover:text-accent-text"
					>
						{s.title || new URL(s.url).hostname}
					</a>
				</span>
			))}
		</div>
	);
}
