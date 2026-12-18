import { type ReactNode, useState } from "react";
import { safeUrl } from "../config";
import { useWidget } from "../context";
import type { SourceLink } from "../protocol";

/**
 * The parts every card is assembled from, used as `<Card.Root>`, `<Card.Media>` and so on:
 *
 *   <Card.Root>
 *     <Card.Media src={card.imageUrl} />
 *     <Card.Body>
 *       <Card.Heading eyebrow={card.subtitle} title={card.title} />
 *       <Card.Badges items={card.badges} />
 *       <Card.Actions>...</Card.Actions>
 *       <Card.Sources sources={card.sources} />
 *     </Card.Body>
 *   </Card.Root>
 *
 * Every URL passes safeUrl and text renders as React text, never HTML.
 */

/** The card's frame. `as` picks the element: an article for a thing, a section for advice. */
function Root({
	as: Element = "article",
	className = "",
	children,
}: {
	as?: "article" | "section";
	className?: string;
	children: ReactNode;
}) {
	return (
		<Element className={`overflow-hidden rounded-asku bg-card text-fg shadow-card ${className}`}>
			{children}
		</Element>
	);
}

/**
 * A card image from the server: https only, lazy, sent without a referrer, and replaced by
 * `fallback` (nothing by default) when it is missing, unsafe or fails to load.
 */
function Media({
	src,
	className = "h-36 w-full object-cover",
	fallback = null,
}: {
	src: string | null;
	className?: string;
	fallback?: ReactNode;
}) {
	const [broken, setBroken] = useState(false);
	const url = broken ? null : safeUrl(src);
	if (!url) return fallback;
	return (
		<img
			src={url}
			alt=""
			loading="lazy"
			decoding="async"
			referrerPolicy="no-referrer"
			onError={() => setBroken(true)}
			className={className}
		/>
	);
}

/** The padded column under the media. */
function Body({ className = "", children }: { className?: string; children: ReactNode }) {
	return <div className={`flex flex-col gap-2.5 p-3.5 ${className}`}>{children}</div>;
}

/** A small line above the title (a brand, a subtitle), then the title. */
function Heading({
	eyebrow,
	title,
	clamp = false,
}: {
	eyebrow?: string | null;
	title: string;
	clamp?: boolean;
}) {
	return (
		<div>
			{eyebrow && (
				<p
					className={`text-[11px] font-semibold uppercase tracking-wide text-muted ${clamp ? "truncate" : ""}`}
				>
					{eyebrow}
				</p>
			)}
			<h3
				className={`mt-0.5 font-semibold leading-snug text-fg ${clamp ? "line-clamp-2 text-sm" : ""}`}
			>
				{title}
			</h3>
		</div>
	);
}

/** Short labels such as "Verified deal", as small pills. */
function Badges({ items }: { items: string[] }) {
	if (items.length === 0) return null;
	return (
		<ul className="flex flex-wrap gap-1">
			{items.map((b) => (
				<li
					key={b}
					className="rounded-full bg-accent-soft px-2 py-0.5 text-[11px] font-medium text-accent-text"
				>
					{b}
				</li>
			))}
		</ul>
	);
}

/** Label and value rows. */
function Fields({ fields }: { fields: { label: string; value: string }[] }) {
	if (fields.length === 0) return null;
	return (
		<dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
			{fields.map((f) => (
				<div key={`${f.label}:${f.value}`} className="contents">
					<dt className="text-muted">{f.label}</dt>
					<dd className="wrap-break-word">{f.value}</dd>
				</div>
			))}
		</dl>
	);
}

/** The row of buttons at the bottom of a card. */
function Actions({
	className = "flex-wrap",
	children,
}: {
	className?: string;
	children: ReactNode;
}) {
	return <div className={`flex gap-2 pt-1 ${className}`}>{children}</div>;
}

/** Links to where the card's facts came from; unsafe URLs are dropped. */
function Sources({ sources }: { sources: SourceLink[] }) {
	const { t } = useWidget();
	const safe = sources.flatMap((s) => {
		const url = safeUrl(s.url);
		return url ? [{ ...s, url }] : [];
	});
	if (safe.length === 0) return null;
	return (
		<div className="mt-1 border-t border-line pt-2.5 text-xs text-muted">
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

/**
 * The look of an outlined accent action, shared by generic card actions and the support link;
 * each adds its own size (gap, padding, text).
 */
export const outlineAction =
	"inline-flex items-center rounded-full bg-accent-soft font-semibold text-accent-text transition-colors hover:bg-accent hover:text-on-accent focus-visible:outline-2 focus-visible:outline-accent";

export const Card = { Root, Media, Body, Heading, Badges, Fields, Actions, Sources };
