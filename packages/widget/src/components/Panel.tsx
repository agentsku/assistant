import { type ReactNode, type Ref, useImperativeHandle, useRef } from "react";
import { useWidget } from "../context";
import { CloseIcon, RefreshIcon } from "./icons";
import { useFocusTrap } from "./useFocusTrap";

/**
 * The assistant surface: a floating modal on desktop, a bottom sheet (85dvh) or fullscreen drawer
 * (100dvh) on mobile. Both render the same thread.
 */
export function Panel({
	mobile,
	onClose,
	onReset,
	children,
	ref,
}: {
	mobile: boolean;
	onClose: () => void;
	onReset: () => void;
	children: ReactNode;
	ref?: Ref<HTMLDivElement>;
}) {
	const { config, t } = useWidget();
	const dialog = useRef<HTMLDivElement>(null);
	useImperativeHandle(ref, () => dialog.current as HTMLDivElement, []);
	useFocusTrap(dialog, mobile);
	const left = config.appearance.position === "bottom-left";
	const title = config.name || t.open;
	const frame = mobile
		? config.appearance.mobileMode === "fullscreen"
			? "inset-0 h-dvh"
			: "inset-x-0 bottom-0 h-[85dvh] rounded-t-asku"
		: `${left ? "left-5" : "right-5"} bottom-[calc(var(--asku-offset-bottom)+5rem)] h-[min(40rem,calc(100dvh-var(--asku-offset-bottom)-7rem))] w-[min(25rem,calc(100vw-2.5rem))] rounded-asku`;

	return (
		<>
			{mobile && config.appearance.mobileMode === "sheet" && (
				<div
					aria-hidden
					onClick={onClose}
					className="fixed inset-0 z-[2147483001] bg-black/40 motion-safe:animate-[asku-fade_150ms_ease-out]"
				/>
			)}
			<div
				ref={dialog}
				role="dialog"
				aria-modal={mobile}
				aria-label={title}
				className={`fixed z-[2147483002] flex flex-col overflow-hidden bg-surface text-fg shadow-2xl shadow-black/25 ring-1 ring-line motion-safe:animate-[asku-rise_180ms_ease-out] ${frame}`}
			>
				<header className="flex items-center gap-3 border-b border-line bg-header px-4 py-3 text-fg">
					{config.branding.logoUrl ? (
						<img
							src={config.branding.logoUrl}
							alt=""
							className="h-7 w-auto max-w-24 object-contain"
						/>
					) : null}
					<div className="min-w-0 flex-1">
						<p className="truncate text-sm font-semibold">{title}</p>
						<p className="flex items-center gap-1.5 text-[11px] text-muted">
							<span className="size-1.5 rounded-full bg-brand" aria-hidden />
							{t.badge}
						</p>
					</div>
					<button
						type="button"
						onClick={onReset}
						aria-label={t.newChat}
						title={t.newChat}
						className="grid size-8 place-items-center rounded-full hover:bg-line"
					>
						<RefreshIcon width={18} height={18} />
					</button>
					<button
						type="button"
						onClick={onClose}
						aria-label={t.close}
						className="grid size-8 place-items-center rounded-full hover:bg-line"
					>
						<CloseIcon />
					</button>
				</header>
				{children}
			</div>
		</>
	);
}
