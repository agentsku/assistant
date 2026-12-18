import { useCallback, useEffect, useRef, useState } from "react";
import { button } from "../components/button";
import { BagIcon, ChevronIcon, ImageIcon } from "../components/icons";
import { safeUrl } from "../config";
import { useWidget } from "../context";
import { formatMoney } from "../format";
import type { CardOf, ProductCard as Product } from "../protocol";
import { Card } from "./Card";

/**
 * Products from one search: a swipeable row in narrow containers, with arrows where there is more to
 * see, and a grid in wide ones.
 */
export function ProductCards({ card }: { card: CardOf<"product_cards"> }) {
	const { t } = useWidget();
	const row = useRef<HTMLUListElement>(null);
	const [edges, setEdges] = useState({ start: true, end: false });

	const measure = useCallback(() => {
		const el = row.current;
		if (!el) return;
		const max = el.scrollWidth - el.clientWidth;
		const at = Math.abs(el.scrollLeft);
		setEdges({ start: at <= 4, end: max <= 4 || at >= max - 4 });
	}, []);
	useEffect(measure, [measure]);

	if (card.items.length === 0) return null;
	const single = card.items.length === 1;
	const scroll = (dir: 1 | -1) => {
		const el = row.current;
		const item = el?.querySelector("li");
		if (!el || !item) return;
		const rtl = getComputedStyle(el).direction === "rtl" ? -1 : 1;
		el.scrollBy({
			left: dir * rtl * (item.getBoundingClientRect().width + 12),
			behavior: "smooth",
		});
	};
	return (
		<div className="@container relative -mx-1">
			<ul
				ref={row}
				onScroll={measure}
				className={
					single
						? "px-1 pb-1"
						: "flex gap-3 overflow-x-auto snap-x snap-mandatory scroll-px-1 px-1 pt-0.5 pb-2 no-scrollbar @cards:grid @cards:grid-cols-2 @cards:overflow-visible"
				}
			>
				{card.items.map((item) => (
					<li
						key={`${item.storeDomain}/${item.id}`}
						className={single ? "" : "snap-start shrink-0 w-[78%] @cards:w-auto"}
					>
						<ProductCard product={item} />
					</li>
				))}
			</ul>
			{!single && (
				<>
					<RowArrow dir="left" label={t.previous} hidden={edges.start} onClick={() => scroll(-1)} />
					<RowArrow dir="right" label={t.next} hidden={edges.end} onClick={() => scroll(1)} />
				</>
			)}
		</div>
	);
}

/** An arrow over the row's photos that scrolls one card; it fades out at that end of the row. */
function RowArrow({
	dir,
	label,
	hidden,
	onClick,
}: {
	dir: "left" | "right";
	label: string;
	hidden: boolean;
	onClick: () => void;
}) {
	return (
		<button
			type="button"
			aria-label={label}
			tabIndex={hidden ? -1 : 0}
			aria-hidden={hidden || undefined}
			onClick={onClick}
			className={button({
				intent: "raised",
				size: "icon-sm",
				className: `absolute top-19 z-10 -translate-y-1/2 @cards:hidden ${dir === "left" ? "start-0" : "end-0"} ${hidden ? "pointer-events-none opacity-0" : "opacity-100"}`,
			})}
		>
			<ChevronIcon dir={dir} width={16} height={16} />
		</button>
	);
}

/**
 * One product: its photo, name, price, badges, the sizes in stock and the two actions. The chosen
 * size lives here, since the add-to-cart action needs the variant it maps to.
 */
export function ProductCard({ product }: { product: Product }) {
	const { t } = useWidget();
	const [size, setSize] = useState<string | null>(
		product.sizeVariants.length === 1 ? (product.sizeVariants[0]?.size ?? null) : null,
	);
	return (
		<Card.Root className="h-full flex flex-col">
			<ProductMedia product={product} />
			<Card.Body className="flex-1">
				<Card.Heading eyebrow={product.brand} title={product.title} clamp />
				<ProductRating product={product} />
				<ProductPrice product={product} />
				<Card.Badges items={productBadges(product, t.availability)} />
				<SizePicker product={product} size={size} onChange={setSize} />
				<ProductActions product={product} size={size} />
			</Card.Body>
		</Card.Root>
	);
}

/** The store's badges, after a label for how the product ships when it isn't from stock. */
function productBadges(product: Product, labels: Record<string, string>): string[] {
	const status = product.availability;
	const label = status ? (labels[status] ?? null) : null;
	return label ? [label, ...product.badges] : product.badges;
}

/** The photo, linking to the product, with the discount over its corner. */
function ProductMedia({ product }: { product: Product }) {
	const { t, actions } = useWidget();
	// A swipeable gallery when the store gave several images; links still open the product.
	const gallery = (product.imageUrls ?? []).flatMap((src) => safeUrl(src) ?? []).slice(0, 8);
	return (
		<a
			href={safeUrl(product.url) ?? undefined}
			onClick={(e) => {
				e.preventDefault();
				actions.openProduct(product);
			}}
			className="relative grid h-40 cursor-pointer place-items-center overflow-hidden bg-raised"
			aria-label={product.title}
		>
			{gallery.length > 1 ? (
				<span className="flex size-full snap-x snap-mandatory overflow-x-auto no-scrollbar">
					{gallery.map((src) => (
						<span key={src} className="size-full shrink-0 snap-center">
							<Card.Media src={src} className="size-full object-cover" />
						</span>
					))}
				</span>
			) : (
				<Card.Media
					src={product.imageUrl}
					className="size-full object-cover transition-transform duration-300 hover:scale-103"
					fallback={
						<span className="grid size-full place-items-center bg-line text-muted" aria-hidden>
							<ImageIcon />
						</span>
					}
				/>
			)}
			{product.discountPct ? (
				<span className="absolute top-2.5 inset-s-2.5 rounded-full bg-brand px-2 py-0.5 text-xs font-bold text-on-brand shadow-card">
					−{product.discountPct}% {t.off}
				</span>
			) : null}
		</a>
	);
}

/** The average rating as a star and number, with how many ratings, when the store gave one. */
function ProductRating({ product }: { product: Product }) {
	const { t } = useWidget();
	if (product.rating == null) return null;
	const value = product.rating.toFixed(1);
	return (
		<p className="flex items-center gap-1 text-xs text-muted">
			<span className="sr-only">{t.rated(value, product.ratingCount ?? null)}</span>
			<span aria-hidden className="text-caution">
				★
			</span>
			<span aria-hidden className="font-semibold text-fg-2 tabular-nums">
				{value}
			</span>
			{product.ratingCount ? (
				<span aria-hidden className="tabular-nums">
					({product.ratingCount})
				</span>
			) : null}
		</p>
	);
}

/** The price, and the struck-through compare-at price when there is one. */
function ProductPrice({ product }: { product: Product }) {
	const { language } = useWidget();
	if (product.price === null || !product.currency) return null;
	return (
		<p className="flex items-baseline gap-2">
			<span className="text-base font-bold tabular-nums text-fg">
				{formatMoney(product.price, product.currency, language)}
			</span>
			{product.compareAtPrice ? (
				<span className="text-xs tabular-nums text-muted line-through">
					{formatMoney(product.compareAtPrice, product.currency, language)}
				</span>
			) : null}
		</p>
	);
}

/** The sizes in stock as toggles; picking the chosen one again clears it. */
function SizePicker({
	product,
	size,
	onChange,
}: {
	product: Product;
	size: string | null;
	onChange: (size: string | null) => void;
}) {
	const { t } = useWidget();
	if (product.sizeVariants.length === 0) return null;
	return (
		<fieldset>
			<legend className="mb-1.5 text-xs text-muted">{t.inStockSizes}</legend>
			<div className="flex flex-wrap gap-1.5">
				{product.sizeVariants.map((v) => (
					<button
						type="button"
						key={v.variantId}
						aria-pressed={size === v.size}
						onClick={() => onChange(size === v.size ? null : v.size)}
						className="h-8 min-w-10 rounded-lg border border-line px-2 text-xs font-semibold tabular-nums text-fg transition-colors hover:border-accent aria-pressed:border-accent aria-pressed:bg-accent aria-pressed:text-on-accent focus-ring"
					>
						{v.size}
					</button>
				))}
			</div>
		</fieldset>
	);
}

/**
 * Open the product, and add the chosen variant to the cart. Adding needs a size when the product
 * has sizes, and is off while sold out or already adding.
 */
function ProductActions({ product, size }: { product: Product; size: string | null }) {
	const { t, actions } = useWidget();
	const [busy, setBusy] = useState(false);
	const hasSizes = product.sizeVariants.length > 0;
	const variantId = hasSizes
		? (product.sizeVariants.find((v) => v.size === size)?.variantId ?? null)
		: product.variantId;
	const soldOut = product.variantId === null;

	const add = async () => {
		if (!variantId || busy) return;
		setBusy(true);
		try {
			await actions.addToCart(product, variantId);
		} finally {
			setBusy(false);
		}
	};

	return (
		<Card.Actions className="mt-auto">
			<button
				type="button"
				onClick={() => actions.openProduct(product)}
				disabled={!safeUrl(product.url)}
				className={button({ intent: "secondary", className: "flex-5" })}
			>
				{t.viewProduct}
			</button>
			<button
				type="button"
				onClick={add}
				disabled={soldOut || !variantId || busy}
				className={button({ intent: "primary", className: "flex-7" })}
			>
				{!soldOut && !(hasSizes && !size) && !busy && <BagIcon width={14} height={14} />}
				{soldOut ? t.outOfStock : busy ? t.adding : hasSizes && !size ? t.selectSize : t.addToCart}
			</button>
		</Card.Actions>
	);
}
