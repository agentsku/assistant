import type { Ref } from "react";
import { markUrl } from "../config";
import { useWidget } from "../context";
import { CloseIcon } from "./icons";

/**
 * The floating button: the AgentSKU Assistant mark (or the merchant's own icon). Same size, colors
 * and position as the loader's placeholder, so the swap is invisible.
 */
export function Launcher({
	open,
	onToggle,
	ref,
}: {
	open: boolean;
	onToggle: () => void;
	ref?: Ref<HTMLButtonElement>;
}) {
	const { config, t } = useWidget();
	const icon = config.branding.launcherIconUrl;
	const side = config.appearance.position === "bottom-left" ? "left-5" : "right-5";
	const mark = `url("${markUrl(config.apiBase)}")`;
	return (
		<button
			ref={ref}
			type="button"
			onClick={onToggle}
			aria-label={open ? t.close : t.open}
			aria-expanded={open}
			style={{
				background: "var(--asku-launcher-bg)",
				color: "var(--asku-launcher-fg)",
				boxShadow: "var(--asku-launcher-shadow)",
			}}
			className={`fixed ${side} bottom-[calc(var(--asku-offset-bottom)+env(safe-area-inset-bottom))] z-[2147483000] grid size-14 place-items-center overflow-hidden rounded-full transition-transform motion-safe:hover:scale-105 focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-accent`}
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
