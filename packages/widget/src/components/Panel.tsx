import type { CSSProperties } from "react";
import { type ReactNode, type Ref, useImperativeHandle, useRef } from "react";
import { useWidget } from "../context";
import { LAUNCHER_SIZE, type LauncherPlace } from "../place";
import { Avatar } from "./Avatar";
import { CloseIcon, RefreshIcon } from "./icons";
import { useFocusTrap } from "./useFocusTrap";

/**
 * The assistant surface: a floating modal on desktop, a bottom sheet (85dvh) or fullscreen drawer
 * (100dvh) on mobile. Both render the same thread.
 */
export function Panel({
	mobile,
	place,
	onClose,
	onReset,
	children,
	ref,
}: {
	mobile: boolean;
	place: LauncherPlace;
	onClose: () => void;
	onReset: () => void;
	children: ReactNode;
	ref?: Ref<HTMLDivElement>;
}) {
	const { config, t } = useWidget();
	const dialog = useRef<HTMLDivElement>(null);
	useImperativeHandle(ref, () => dialog.current as HTMLDivElement, []);
	useFocusTrap(dialog, mobile);
	const title = config.name || t.open;
	const desktop = desktopFrame(place);
	const frame = mobile
		? config.appearance.mobileMode === "fullscreen"
			? "inset-0 h-dvh"
			: "inset-x-0 bottom-0 h-[85dvh] rounded-t-asku-lg"
		: `${place.side === "left" ? "left-5" : "right-5"} w-[min(25rem,calc(100vw-2.5rem))] rounded-asku-lg ${desktop.className}`;

	return (
		<>
			{mobile && config.appearance.mobileMode === "sheet" && (
				<div
					aria-hidden
					onClick={onClose}
					className="fixed inset-0 z-2147483001 bg-black/40 motion-safe:animate-[asku-fade_150ms_ease-out]"
				/>
			)}
			<div
				ref={dialog}
				role="dialog"
				aria-modal={mobile}
				aria-label={title}
				style={mobile ? undefined : desktop.style}
				className={`fixed z-2147483002 flex flex-col overflow-hidden bg-surface text-fg shadow-panel motion-safe:animate-[asku-rise_200ms_cubic-bezier(0.2,0,0,1)] ${frame}`}
			>
				<header className="flex items-center gap-3 border-b border-line bg-surface px-4 py-3 text-fg">
					<span className="relative">
						<Avatar size={38} />
						{/* Online: the assistant answers at once. */}
						<span
							aria-hidden
							className="absolute -end-0.5 -bottom-0.5 size-3 rounded-full border-2 border-[var(--asku-surface)] bg-emerald-500"
						/>
					</span>
					<div className="min-w-0 flex-1">
						<p className="truncate text-[15px] font-semibold leading-tight">{title}</p>
						<p className="mt-0.5 truncate text-xs text-muted">{t.badge}</p>
					</div>
					<button
						type="button"
						onClick={onReset}
						aria-label={t.newChat}
						title={t.newChat}
						className="grid size-9 place-items-center rounded-full text-muted transition-colors hover:bg-raised hover:text-fg focus-visible:outline-2 focus-visible:outline-accent"
					>
						<RefreshIcon width={18} height={18} />
					</button>
					<button
						type="button"
						onClick={onClose}
						aria-label={t.close}
						className="grid size-9 place-items-center rounded-full text-muted transition-colors hover:bg-raised hover:text-fg focus-visible:outline-2 focus-visible:outline-accent"
					>
						<CloseIcon />
					</button>
				</header>
				{children}
			</div>
		</>
	);
}

/** The gap between the launcher and the panel, and the panel's least gap from the viewport's edge. */
const GAP = 24;
const EDGE = 20;

/**
 * The desktop panel's height and spot beside the launcher: above it where the tenant put it, and
 * after the shopper moved it, on whichever side of it has more room.
 */
function desktopFrame(place: LauncherPlace): { className: string; style?: CSSProperties } {
	if (place.bottom === null)
		return {
			className:
				"bottom-[calc(var(--asku-offset-bottom)+5rem)] h-[min(40rem,calc(100dvh-var(--asku-offset-bottom)-7rem))]",
		};
	const viewport = window.innerHeight;
	const above = viewport - place.bottom - LAUNCHER_SIZE - GAP - EDGE;
	const below = place.bottom - GAP - EDGE;
	return above >= below
		? {
				className: "",
				style: { bottom: place.bottom + LAUNCHER_SIZE + GAP, height: `min(40rem, ${above}px)` },
			}
		: {
				className: "",
				style: { top: viewport - place.bottom + GAP, height: `min(40rem, ${below}px)` },
			};
}
