import { type PointerEvent, type Ref, useRef, useState } from "react";
import { markUrl } from "../config";
import { useWidget } from "../context";
import {
	clampBottom,
	LAUNCHER_EDGE,
	LAUNCHER_MARGIN,
	LAUNCHER_SIZE,
	type LauncherPlace,
} from "../place";
import { CloseIcon } from "./icons";

/** How far the pointer travels before a press becomes a drag, in px. */
const DRAG_THRESHOLD = 8;

/** The viewport's width without its scrollbar, where `right-5` measures from. */
function viewportWidth(): number {
	return document.documentElement.clientWidth || window.innerWidth;
}

function clamp(value: number, min: number, max: number): number {
	return Math.min(Math.max(value, min), max);
}

/**
 * The floating button: the AgentSKU Assistant mark (or the merchant's own icon). Same size, colors
 * and position as the loader's placeholder, so the swap is invisible. The shopper can drag it off
 * whatever it covers: it follows the pointer, then settles on the nearer side at the height it was
 * dropped, and `onMove` keeps that place. A press that doesn't travel is a click.
 */
export function Launcher({
	open,
	place,
	onToggle,
	onMove,
	ref,
}: {
	open: boolean;
	place: LauncherPlace;
	onToggle: () => void;
	onMove: (place: LauncherPlace) => void;
	ref?: Ref<HTMLButtonElement>;
}) {
	const { config, t } = useWidget();
	const icon = config.branding.launcherIconUrl;
	const mark = `url("${markUrl(config.apiBase)}")`;
	const drag = useRef<{ x: number; y: number; rect: DOMRect; moved: boolean } | null>(null);
	const dragged = useRef(false);
	// How far the button is drawn from its place: the pointer's travel while dragging, then the
	// distance left to its new place, which eases to zero.
	const [offset, setOffset] = useState<{ x: number; y: number } | null>(null);
	const [dragging, setDragging] = useState(false);

	/** The pointer's travel, kept so the button stays inside the viewport. */
	const travel = (e: PointerEvent, d: NonNullable<typeof drag.current>) => {
		const width = viewportWidth();
		return {
			x: clamp(
				e.clientX - d.x,
				LAUNCHER_MARGIN - d.rect.left,
				width - LAUNCHER_MARGIN - d.rect.right,
			),
			y: clamp(
				e.clientY - d.y,
				LAUNCHER_MARGIN - d.rect.top,
				window.innerHeight - LAUNCHER_MARGIN - d.rect.bottom,
			),
		};
	};

	const onPointerDown = (e: PointerEvent<HTMLButtonElement>) => {
		if (e.button !== 0) return;
		dragged.current = false;
		drag.current = {
			x: e.clientX,
			y: e.clientY,
			rect: e.currentTarget.getBoundingClientRect(),
			moved: false,
		};
		e.currentTarget.setPointerCapture?.(e.pointerId);
	};

	const onPointerMove = (e: PointerEvent<HTMLButtonElement>) => {
		const d = drag.current;
		if (!d) return;
		if (!d.moved && Math.hypot(e.clientX - d.x, e.clientY - d.y) < DRAG_THRESHOLD) return;
		d.moved = true;
		setDragging(true);
		setOffset(travel(e, d));
	};

	const onPointerUp = (e: PointerEvent<HTMLButtonElement>) => {
		const d = drag.current;
		drag.current = null;
		if (!d?.moved) return;
		dragged.current = true;
		const { x, y } = travel(e, d);
		const left = d.rect.left + x;
		const top = d.rect.top + y;
		const width = viewportWidth();
		const side = left + LAUNCHER_SIZE / 2 < width / 2 ? "left" : "right";
		const bottom = clampBottom(window.innerHeight - top - LAUNCHER_SIZE);
		const placeLeft = side === "left" ? LAUNCHER_EDGE : width - LAUNCHER_EDGE - LAUNCHER_SIZE;
		const placeTop = window.innerHeight - bottom - LAUNCHER_SIZE;
		onMove({ side, bottom });
		// Drawn where it was dropped, then eased onto its place on the next frames.
		setOffset({ x: left - placeLeft, y: top - placeTop });
		requestAnimationFrame(() =>
			requestAnimationFrame(() => {
				setDragging(false);
				setOffset(null);
			}),
		);
	};

	const onPointerCancel = () => {
		drag.current = null;
		setDragging(false);
		setOffset(null);
	};

	return (
		<button
			ref={ref}
			type="button"
			onClick={() => {
				// The click that ends a drag doesn't toggle.
				if (dragged.current) dragged.current = false;
				else onToggle();
			}}
			onPointerDown={onPointerDown}
			onPointerMove={onPointerMove}
			onPointerUp={onPointerUp}
			onPointerCancel={onPointerCancel}
			aria-label={open ? t.close : t.open}
			aria-expanded={open}
			style={{
				background: "var(--asku-launcher-bg)",
				color: "var(--asku-launcher-fg)",
				boxShadow: "var(--asku-launcher-shadow)",
				bottom: place.bottom === null ? undefined : `${place.bottom}px`,
				translate: offset ? `${offset.x}px ${offset.y}px` : undefined,
				transition: dragging ? "none" : undefined,
				cursor: dragging ? "grabbing" : undefined,
				touchAction: "none",
			}}
			className={`fixed ${place.side === "left" ? "left-5" : "right-5"} ${place.bottom === null ? "bottom-[calc(var(--asku-offset-bottom)+env(safe-area-inset-bottom))]" : ""} z-[2147483000] grid size-14 select-none place-items-center overflow-hidden rounded-full transition-[translate,scale] duration-200 ease-out motion-safe:hover:scale-105 focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-accent`}
		>
			{open ? (
				<CloseIcon width={24} height={24} />
			) : icon ? (
				<img src={icon} alt="" className="size-full object-cover" />
			) : (
				<span
					data-mark=""
					aria-hidden
					className="size-9"
					style={{
						background: "var(--asku-launcher-mark)",
						maskImage: mark,
						WebkitMaskImage: mark,
						maskSize: "contain",
						WebkitMaskSize: "contain",
						maskRepeat: "no-repeat",
						WebkitMaskRepeat: "no-repeat",
						maskPosition: "center",
						WebkitMaskPosition: "center",
					}}
				/>
			)}
		</button>
	);
}
