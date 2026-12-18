import {
	type Ref,
	useCallback,
	useEffect,
	useImperativeHandle,
	useMemo,
	useRef,
	useState,
} from "react";
import type { AssistantTransport } from "./api/client";
import { defaultRenderers } from "./cards/registry";
import { Composer } from "./components/Composer";
import { Launcher } from "./components/Launcher";
import { Panel } from "./components/Panel";
import { Thread } from "./components/Thread";
import { useLauncherPlace } from "./components/useLauncherPlace";
import { useMediaQuery } from "./components/useMediaQuery";
import { safeUrl, type WidgetConfig } from "./config";
import { type CardActions, WidgetContext } from "./context";
import { strings, uiLanguage } from "./i18n";
import type { CardAction, CardOf, PageContext, ProductCard, VariantRef } from "./protocol";
import { useChat } from "./state/useChat";

/** Events the widget reports to its host (as `asku:*` DOM CustomEvents and `AgentSKU.on`). */
export interface HostEvents {
	open: Record<string, never>;
	close: Record<string, never>;
	message_sent: { text: string };
	product_click: { product: ProductCard };
	add_to_cart: { variant: VariantRef; product: ProductCard };
	card_action: { card: CardOf<"card">; action: CardAction };
}

/** Report an event to the host; returns false when a host listener called preventDefault(). */
export type Emit = <K extends keyof HostEvents>(name: K, detail: HostEvents[K]) => boolean;

/** The imperative API behind window.AgentSKU and the React ref. */
export interface WidgetController {
	open(): void;
	close(): void;
	toggle(): void;
	send(text: string): void;
	reset(): void;
	/** What the shopper is looking at, sent with every message after; null clears it. */
	setContext(context: PageContext | null): void;
}

export interface WidgetProps {
	config: WidgetConfig;
	transport: AssistantTransport;
	emit?: Emit;
	/** Navigation for default product and checkout handoff; replaceable for tests. */
	navigate?: (url: string) => void;
	defaultOpen?: boolean;
	ref?: Ref<WidgetController>;
}

const noop: Emit = () => true;
const assign = (url: string) => window.location.assign(url);

export function Widget({
	config,
	transport,
	emit = noop,
	navigate = assign,
	defaultOpen = false,
	ref,
}: WidgetProps) {
	const language = uiLanguage(config.locale);
	const t = strings(language);
	// The host page's context: read when a message is sent, so setting it never re-renders.
	const page = useRef<PageContext | null>(null);
	const readPage = useCallback(() => page.current, []);
	const chat = useChat(
		transport,
		`asku:${config.key}:${config.store}`,
		language,
		t.error,
		readPage,
	);
	const [open, setOpen] = useState(defaultOpen);
	const mobile = useMediaQuery("(max-width: 767px)");
	const launcher = useRef<HTMLButtonElement>(null);
	const input = useRef<HTMLTextAreaElement>(null);
	const panel = useRef<HTMLDivElement>(null);
	const [place, setPlace] = useLauncherPlace(
		config.key,
		config.appearance.position === "bottom-left" ? "left" : "right",
	);

	// The open state as of the last change, read by the imperative API without a stale closure.
	// Reporting happens here, not in a state updater, which React may call more than once.
	const openRef = useRef(open);
	const setOpenAndEmit = useCallback(
		(next: boolean) => {
			if (openRef.current === next) return;
			openRef.current = next;
			setOpen(next);
			emit(next ? "open" : "close", {});
		},
		[emit],
	);

	const send = useCallback(
		(text: string) => {
			if (chat.send(text)) emit("message_sent", { text });
		},
		[chat.send, emit],
	);

	useImperativeHandle(
		ref,
		() => ({
			open: () => setOpenAndEmit(true),
			close: () => setOpenAndEmit(false),
			toggle: () => setOpenAndEmit(!openRef.current),
			send: (text: string) => {
				setOpenAndEmit(true);
				send(text);
			},
			reset: chat.reset,
			setContext: (context: PageContext | null) => {
				page.current = context;
			},
		}),
		[send, setOpenAndEmit, chat.reset],
	);

	const wasOpen = useRef(open);
	useEffect(() => {
		if (open) input.current?.focus({ preventScroll: true });
		else if (wasOpen.current) launcher.current?.focus({ preventScroll: true });
		wasOpen.current = open;
	}, [open]);

	useEffect(() => {
		if (!open) return;
		const onKey = (e: KeyboardEvent) => {
			if (e.key === "Escape") setOpenAndEmit(false);
		};
		const root = panel.current?.getRootNode() ?? document;
		root.addEventListener("keydown", onKey as EventListener);
		return () => root.removeEventListener("keydown", onKey as EventListener);
	}, [open, setOpenAndEmit]);

	const actions = useMemo<CardActions>(
		() => ({
			openProduct(product) {
				const url = safeUrl(product.url);
				if (emit("product_click", { product }) && url) navigate(url);
			},
			async addToCart(product, variantId) {
				const variant: VariantRef = {
					productId: product.id,
					variantId,
					storeDomain: product.storeDomain,
					quantity: 1,
				};
				if (!emit("add_to_cart", { variant, product })) return;
				let url: string | null = null;
				try {
					url = safeUrl(await transport.checkout(variant, chat.threadId()));
				} catch {
					// Checkout is unavailable: the product page is the next best place to buy.
				}
				url ??= safeUrl(product.url);
				if (url) navigate(url);
			},
			runAction(card, action) {
				if (!emit("card_action", { card, action })) return false;
				if (action.kind === "message" && action.message) send(action.message);
				return true;
			},
		}),
		[emit, navigate, transport, send, chat.threadId],
	);

	const context = useMemo(
		() => ({ config, t, language, actions, renderers: defaultRenderers }),
		[config, t, language, actions],
	);

	return (
		<WidgetContext value={context}>
			<div className="font-asku text-fg antialiased" lang={language}>
				{open && (
					<Panel
						ref={panel}
						mobile={mobile}
						place={place}
						onClose={() => setOpenAndEmit(false)}
						onReset={chat.reset}
					>
						<Thread state={chat.state} onSend={send} onRetry={chat.retry} onRate={chat.rate} />
						<Composer ref={input} running={chat.state.running} onSend={send} onStop={chat.stop} />
						<p className="pb-[max(8px,env(safe-area-inset-bottom))] text-center text-micro text-muted">
							{config.branding.showPoweredBy ? t.poweredBy : null}
						</p>
					</Panel>
				)}
				{!(open && mobile) && (
					<Launcher
						ref={launcher}
						open={open}
						place={place}
						onToggle={() => setOpenAndEmit(!open)}
						onMove={setPlace}
					/>
				)}
			</div>
		</WidgetContext>
	);
}
