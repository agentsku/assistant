import { Fragment, type ReactNode } from "react";
import { safeUrl } from "../config";

const INLINE = /\*\*(.+?)\*\*|\[([^\]\n]+)\]\(([^)\s]+)\)/g;

/** **bold** and [links](https://...) as React nodes; anything else stays plain text. */
function inline(text: string, keyPrefix: string): ReactNode[] {
	const out: ReactNode[] = [];
	let last = 0;
	let i = 0;
	for (const match of text.matchAll(INLINE)) {
		const index = match.index ?? 0;
		if (index > last) out.push(text.slice(last, index));
		const key = `${keyPrefix}-${i++}`;
		if (match[1] !== undefined) {
			out.push(<strong key={key}>{match[1]}</strong>);
		} else {
			const url = safeUrl(match[3]);
			out.push(
				url ? (
					<a
						key={key}
						href={url}
						target="_blank"
						rel="noopener noreferrer nofollow"
						className="underline decoration-1 underline-offset-2 text-accent-text"
					>
						{match[2]}
					</a>
				) : (
					match[2]
				),
			);
		}
		last = index + match[0].length;
	}
	if (last < text.length) out.push(text.slice(last));
	return out;
}

type Block = { kind: "p"; lines: string[] } | { kind: "ul" | "ol"; items: string[] };

/** Split text into paragraphs and lists. */
export function blocks(text: string): Block[] {
	const out: Block[] = [];
	for (const raw of text.split("\n")) {
		const line = raw.trimEnd();
		const bullet = /^\s*[-*•]\s+(.*)$/.exec(line);
		const numbered = /^\s*\d+[.)]\s+(.*)$/.exec(line);
		const current = out.at(-1);
		if (bullet || numbered) {
			const kind = bullet ? "ul" : "ol";
			const item = (bullet ?? numbered)?.[1] ?? "";
			if (current?.kind === kind) current.items.push(item);
			else out.push({ kind, items: [item] });
		} else if (!line.trim()) {
			if (current) out.push({ kind: "p", lines: [] });
		} else if (current?.kind === "p") {
			current.lines.push(line);
		} else {
			out.push({ kind: "p", lines: [line] });
		}
	}
	return out.filter((b) => (b.kind === "p" ? b.lines.length > 0 : b.items.length > 0));
}

/**
 * Lightweight formatting for assistant replies: paragraphs, lists, bold and https links. Rendered as
 * React elements, never as HTML, so model output can't inject markup.
 */
export function RichText({ text }: { text: string }) {
	return (
		<div className="space-y-2 wrap-break-word">
			{blocks(text).map((block, b) => {
				const key = `b${b}`;
				if (block.kind === "p") {
					return (
						<p key={key}>
							{block.lines.map((line, l) => (
								// biome-ignore lint/suspicious/noArrayIndexKey: lines of immutable text never reorder
								<Fragment key={`${key}-${l}`}>
									{l > 0 && <br />}
									{inline(line, `${key}-${l}`)}
								</Fragment>
							))}
						</p>
					);
				}
				const List = block.kind;
				return (
					<List
						key={key}
						className={`ps-5 space-y-1 ${block.kind === "ul" ? "list-disc" : "list-decimal"}`}
					>
						{block.items.map((item, n) => (
							// biome-ignore lint/suspicious/noArrayIndexKey: items of immutable text never reorder
							<li key={`${key}-${n}`}>{inline(item, `${key}-${n}`)}</li>
						))}
					</List>
				);
			})}
		</div>
	);
}
