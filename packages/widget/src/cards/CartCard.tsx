import { button } from "../components/button";
import { safeUrl } from "../config";
import { useWidget } from "../context";
import { formatMoney } from "../format";
import type { CardOf } from "../protocol";
import { Card } from "./Card";

/** The shopper's cart at the store: each line with its quantity and price, the total, and a
 * button to check out on the store's own page. Amounts are formatted for the shopper's locale. */
export function CartCard({ card }: { card: CardOf<"cart"> }) {
	const { t, language } = useWidget();
	const money = (minor: number | null, currency: string | null) =>
		minor !== null && currency ? formatMoney(minor, currency, language) : null;
	const total = money(card.total ?? card.subtotal, card.currency);
	const checkout = safeUrl(card.checkoutUrl);
	return (
		<Card.Root as="section">
			<Card.Body>
				<Card.Heading title={t.cart.title} />
				<ul className="divide-y divide-line text-sm">
					{card.lines.map((line) => {
						const each = money(line.unitPrice, line.currency);
						return (
							<li key={line.variantId} className="flex items-baseline gap-3 py-1.5">
								<span className="min-w-0 flex-1 truncate text-fg-2">{line.title}</span>
								<span className="shrink-0 tabular-nums text-muted">
									{line.quantity} × {each ?? "—"}
								</span>
							</li>
						);
					})}
				</ul>
				{total ? (
					<p className="flex items-baseline justify-between pt-1 text-sm font-semibold text-fg">
						<span>{t.cart.total}</span>
						<span className="tabular-nums">{total}</span>
					</p>
				) : null}
				{checkout ? (
					<Card.Actions>
						<a href={checkout} className={button({ intent: "primary", className: "flex-1" })}>
							{t.cart.checkout}
						</a>
					</Card.Actions>
				) : null}
			</Card.Body>
		</Card.Root>
	);
}
