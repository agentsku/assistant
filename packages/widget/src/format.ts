const cache = new Map<string, Intl.NumberFormat>();

function formatter(locale: string, currency: string): Intl.NumberFormat {
	const key = `${locale}|${currency}`;
	let fmt = cache.get(key);
	if (!fmt) {
		try {
			fmt = new Intl.NumberFormat(locale, { style: "currency", currency });
		} catch {
			fmt = new Intl.NumberFormat("en", { style: "currency", currency: "USD" });
		}
		cache.set(key, fmt);
	}
	return fmt;
}

/** An amount in ISO 4217 minor units, formatted for `locale` (2 decimals for USD, 0 for JPY...). */
export function formatMoney(minor: number, currency: string, locale: string): string {
	try {
		const fmt = formatter(locale, currency);
		const digits = fmt.resolvedOptions().maximumFractionDigits ?? 2;
		return fmt.format(minor / 10 ** digits);
	} catch {
		return `${(minor / 100).toFixed(2)} ${currency}`;
	}
}
