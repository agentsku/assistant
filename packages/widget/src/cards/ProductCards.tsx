import { useState } from "react";
import { ImageIcon } from "../components/icons";
import { safeUrl } from "../config";
import { useWidget } from "../context";
import { formatMoney } from "../format";
import type { CardOf, ProductCard as Product } from "../protocol";
import { Card } from "./Card";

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
						<ProductCard product={item} />
					</li>
				))}
			</ul>
		</div>
	);
}

/**
 * One product: its photo, name, price, badges, the sizes in stock and the two actions. The chosen
 * size lives here, since the add-to-cart action needs the variant it maps to.
 */
export function ProductCard({ product }: { product: Product }) {
	const [size, setSize] = useState<string | null>(
		product.sizeVariants.length === 1 ? (product.sizeVariants[0]?.size ?? null) : null,
	);
	return (
		<Card.Root className="h-full flex flex-col">
			<ProductMedia product={product} />
			<Card.Body className="flex-1">
				<Card.Heading eyebrow={product.brand} title={product.title} clamp />
				<ProductPrice product={product} />
				<Card.Badges items={product.badges} />
				<SizePicker product={product} size={size} onChange={setSize} />
				<ProductActions product={product} size={size} />
			</Card.Body>
		</Card.Root>
	);
}

/** The photo, linking to the product, with the discount over its corner. */
function ProductMedia({ product }: { product: Product }) {
	const { t, actions } = useWidget();
	return (
		<a
			href={safeUrl(product.url) ?? undefined}
			onClick={(e) => {
				e.preventDefault();
				actions.openProduct(product);
			}}
			className="relative grid h-36 cursor-pointer place-items-center overflow-hidden bg-raised"
			aria-label={product.title}
		>
			<Card.Media
				src={product.imageUrl}
				className="size-full object-cover"
				fallback={
					<span className="grid size-full place-items-center bg-line text-muted" aria-hidden>
						<ImageIcon />
					</span>
				}
			/>
			{product.discountPct ? (
				<span className="absolute top-2 inset-s-2 rounded-full bg-brand text-on-brand px-2 py-0.5 text-xs font-semibold">
					−{product.discountPct}% {t.off}
				</span>
			) : null}
		</a>
	);
}

/** The price, and the struck-through compare-at price when there is one. */
function ProductPrice({ product }: { product: Product }) {
	const { language } = useWidget();
	if (product.price === null || !product.currency) return null;
	return (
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
			<legend className="text-xs text-muted mb-1">{t.inStockSizes}</legend>
			<div className="flex flex-wrap gap-1">
				{product.sizeVariants.map((v) => (
					<button
						type="button"
						key={v.variantId}
						aria-pressed={size === v.size}
						onClick={() => onChange(size === v.size ? null : v.size)}
						className="min-w-9 rounded-md border border-line px-2 py-1 text-xs aria-pressed:border-accent aria-pressed:bg-accent aria-pressed:text-on-accent focus-visible:outline-2 focus-visible:outline-accent"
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
				{soldOut ? t.outOfStock : busy ? t.adding : hasSizes && !size ? t.selectSize : t.addToCart}
			</button>
		</Card.Actions>
	);
}
