import { useState } from "react";
import { ImageIcon } from "../components/icons";
import { safeUrl } from "../config";
import { useWidget } from "../context";
import { formatMoney } from "../format";
import type { ProductCard } from "../protocol";
import type { CardOf } from "./registry";

/** Products from one search: a swipeable row in narrow containers, a grid in wide ones. */
export function ProductCards({ card }: { card: CardOf<"product_cards"> }) {
	if (card.items.length === 0) return null;
	const single = card.items.length === 1;
	return (
		<div className="@container -mx-1">
			<ul
				className={
					single
						? "px-1"
						: "flex gap-3 overflow-x-auto snap-x snap-mandatory px-1 pb-2 @[34rem]:grid @[34rem]:grid-cols-2 @[34rem]:overflow-visible"
				}
			>
				{card.items.map((item) => (
					<li
						key={`${item.storeDomain}/${item.id}`}
						className={single ? "" : "snap-start shrink-0 w-[78%] @[34rem]:w-auto"}
					>
						<ProductCardView product={item} />
					</li>
				))}
			</ul>
		</div>
	);
}

export function ProductCardView({ product }: { product: ProductCard }) {
	const { t, language, actions } = useWidget();
	const [size, setSize] = useState<string | null>(
		product.sizeVariants.length === 1 ? (product.sizeVariants[0]?.size ?? null) : null,
	);
	const [busy, setBusy] = useState(false);
	const [broken, setBroken] = useState(false);
	const url = safeUrl(product.url);
	const image = broken ? null : safeUrl(product.imageUrl);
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
		<article className="h-full flex flex-col overflow-hidden rounded-asku border border-line bg-raised">
			<a
				href={url ?? undefined}
				onClick={(e) => {
					e.preventDefault();
					actions.openProduct(product);
				}}
				className="relative grid h-36 place-items-center overflow-hidden bg-raised"
				aria-label={product.title}
			>
				{image ? (
					<img
						src={image}
						alt=""
						loading="lazy"
						decoding="async"
						referrerPolicy="no-referrer"
						onError={() => setBroken(true)}
						className="size-full object-cover"
					/>
				) : (
					<span className="grid size-full place-items-center bg-line text-muted" aria-hidden>
						<ImageIcon />
					</span>
				)}
				{product.discountPct ? (
					<span className="absolute top-2 start-2 rounded-full bg-brand text-on-brand px-2 py-0.5 text-xs font-semibold">
						−{product.discountPct}% {t.off}
					</span>
				) : null}
			</a>
			<div className="flex-1 flex flex-col gap-2 p-3">
				<div>
					{product.brand && <p className="text-xs text-muted truncate">{product.brand}</p>}
					<h3 className="text-sm font-semibold leading-snug line-clamp-2">{product.title}</h3>
				</div>
				{product.price !== null && product.currency && (
					<p className="text-sm">
						<span className="font-semibold">
							{formatMoney(product.price, product.currency, language)}
						</span>
						{product.compareAtPrice ? (
							<span className="ms-2 text-xs text-muted line-through">
								{formatMoney(product.compareAtPrice, product.currency, language)}
							</span>
						) : null}
					</p>
				)}
				{product.badges.length > 0 && (
					<ul className="flex flex-wrap gap-1">
						{product.badges.map((b) => (
							<li key={b} className="rounded-full border border-line px-2 py-0.5 text-[11px]">
								{b}
							</li>
						))}
					</ul>
				)}
				{hasSizes && (
					<fieldset>
						<legend className="text-xs text-muted mb-1">{t.inStockSizes}</legend>
						<div className="flex flex-wrap gap-1">
							{product.sizeVariants.map((v) => (
								<button
									type="button"
									key={v.variantId}
									aria-pressed={size === v.size}
									onClick={() => setSize(size === v.size ? null : v.size)}
									className="min-w-9 rounded-md border border-line px-2 py-1 text-xs aria-pressed:border-accent aria-pressed:bg-accent aria-pressed:text-on-accent focus-visible:outline-2 focus-visible:outline-accent"
								>
									{v.size}
								</button>
							))}
						</div>
					</fieldset>
				)}
				<div className="mt-auto flex gap-2 pt-1">
					<button
						type="button"
						onClick={() => actions.openProduct(product)}
						disabled={!url}
						className="flex-1 rounded-asku border border-line px-3 py-2 text-xs font-medium hover:bg-line disabled:opacity-50"
					>
						{t.viewProduct}
					</button>
					<button
						type="button"
						onClick={add}
						disabled={soldOut || !variantId || busy}
						className="flex-1 rounded-asku bg-brand text-on-brand px-3 py-2 text-xs font-semibold hover:opacity-90 disabled:opacity-50"
					>
						{soldOut
							? t.outOfStock
							: busy
								? t.adding
								: hasSizes && !size
									? t.selectSize
									: t.addToCart}
					</button>
				</div>
			</div>
		</article>
	);
}
