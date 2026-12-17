import type { Ref } from "react";
import { useWidget } from "../context";
import { ChatIcon, CloseIcon } from "./icons";

/** The floating button. Same size, color and position as the loader's placeholder, so the swap is
 * invisible. */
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
	return (
		<button
			ref={ref}
			type="button"
			onClick={onToggle}
			aria-label={open ? t.close : t.open}
			aria-expanded={open}
			className={`fixed ${side} bottom-[calc(var(--asku-offset-bottom)+env(safe-area-inset-bottom))] z-[2147483000] grid size-14 place-items-center overflow-hidden rounded-full bg-brand text-on-brand shadow-lg shadow-black/30 transition-transform motion-safe:hover:scale-105 focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-accent`}
		>
			{open ? (
				<CloseIcon width={24} height={24} />
			) : icon ? (
				<img src={icon} alt="" className="size-full object-cover" />
			) : (
				<ChatIcon width={26} height={26} />
			)}
		</button>
	);
}
