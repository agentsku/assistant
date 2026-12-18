const EN = {
	open: "Open shopping assistant",
	badge: "AI shopping assistant",
	close: "Close assistant",
	placeholder: "Ask about products, sizes or shipping…",
	send: "Send",
	stop: "Stop",
	greeting: "Hi! I can find products, check sizes and reviews, and answer store questions.",
	viewProduct: "View",
	addToCart: "Add to cart",
	cart: { title: "Your cart", total: "Total", checkout: "Check out" },
	adding: "Opening checkout…",
	inStockSizes: "Sizes in stock",
	rated: (rating: string, count: number | null) =>
		count ? `Rated ${rating} out of 5 from ${count} ratings` : `Rated ${rating} out of 5`,
	selectSize: "Select size",
	outOfStock: "Out of stock",
	availability: { preorder: "Preorder", backorder: "Backorder" } as Record<string, string>,
	off: "off",
	fit: {
		true_to_size: "True to size",
		runs_small: "Runs small",
		runs_large: "Runs large",
		unknown: "Fit unclear",
	},
	magnitude: { none: "", half_size: "by about half a size", full_size: "by about a full size" },
	recommended: "Recommended size",
	scale: { small: "Small", true: "True to size", large: "Large" },
	previous: "Previous products",
	next: "Next products",
	sentiment: {
		positive: "Mostly positive",
		mixed: "Mixed",
		negative: "Mostly negative",
		unknown: "Not enough reviews",
	},
	pros: "Pros",
	cons: "Cons",
	sources: "Sources",
	talkToHuman: "Talk to a human",
	error: "Something went wrong. Please try again.",
	retry: "Retry",
	helpful: "Helpful",
	notHelpful: "Not helpful",
	suggestions: {
		show_more: "Show more",
		fit: "How does it fit?",
		reviews: "What do reviewers say?",
		human: "Talk to a person",
	} as Record<string, string>,
	poweredBy: "Powered by AgentSKU",
	newChat: "New chat",
	thinking: "Thinking…",
	assistantSaid: "Assistant",
	youSaid: "You",
};

export type Strings = typeof EN;

const KA: Strings = {
	open: "სავაჭრო ასისტენტის გახსნა",
	badge: "AI სავაჭრო ასისტენტი",
	close: "ასისტენტის დახურვა",
	placeholder: "იკითხეთ პროდუქტების, ზომების ან მიწოდების შესახებ…",
	send: "გაგზავნა",
	stop: "შეჩერება",
	greeting:
		"გამარჯობა! შემიძლია მოვძებნო პროდუქტები, გადავამოწმო ზომები და შეფასებები და ვუპასუხო მაღაზიის კითხვებს.",
	viewProduct: "ნახვა",
	addToCart: "კალათაში დამატება",
	cart: { title: "თქვენი კალათა", total: "ჯამი", checkout: "შეკვეთის გაფორმება" },
	adding: "იხსნება გადახდა…",
	inStockSizes: "მარაგში არსებული ზომები",
	rated: (rating: string, count: number | null) =>
		count ? `შეფასება ${rating} 5-დან, ${count} შეფასებით` : `შეფასება ${rating} 5-დან`,
	selectSize: "აირჩიეთ ზომა",
	outOfStock: "მარაგში აღარ არის",
	availability: { preorder: "წინასწარი შეკვეთა", backorder: "მარაგის მოლოდინში" },
	off: "ფასდაკლება",
	fit: {
		true_to_size: "ზუსტად თავის ზომაზეა",
		runs_small: "პატარა ზომისაა",
		runs_large: "დიდი ზომისაა",
		unknown: "ზომა გაურკვეველია",
	},
	magnitude: {
		none: "",
		half_size: "დაახლოებით ნახევარი ზომით",
		full_size: "დაახლოებით ერთი ზომით",
	},
	recommended: "რეკომენდებული ზომა",
	scale: { small: "პატარა", true: "ზუსტი", large: "დიდი" },
	previous: "წინა პროდუქტები",
	next: "შემდეგი პროდუქტები",
	sentiment: {
		positive: "ძირითადად დადებითი",
		mixed: "შერეული",
		negative: "ძირითადად უარყოფითი",
		unknown: "შეფასებები არასაკმარისია",
	},
	pros: "დადებითი მხარეები",
	cons: "უარყოფითი მხარეები",
	sources: "წყაროები",
	talkToHuman: "ოპერატორთან დაკავშირება",
	error: "რაღაც შეცდომა მოხდა. სცადეთ ხელახლა.",
	retry: "ხელახლა ცდა",
	helpful: "სასარგებლოა",
	notHelpful: "არ არის სასარგებლო",
	suggestions: {
		show_more: "მეტის ნახვა",
		fit: "ზომაზე როგორ მოდის?",
		reviews: "რას ამბობენ მყიდველები?",
		human: "ადამიანთან დაკავშირება",
	},
	poweredBy: "AgentSKU-ის ტექნოლოგიით",
	newChat: "ახალი საუბარი",
	thinking: "ვფიქრობ…",
	assistantSaid: "ასისტენტი",
	youSaid: "თქვენ",
};

const TABLE: Record<string, Strings> = { en: EN, ka: KA };

/** The UI language: the host page's `lang` when it is set, else the tenant's default locale. */
export function uiLanguage(defaultLocale: string): string {
	const tag = document.documentElement.lang || defaultLocale;
	return tag.toLowerCase().split("-")[0] || "en";
}

export function strings(language: string): Strings {
	return TABLE[language] ?? EN;
}
