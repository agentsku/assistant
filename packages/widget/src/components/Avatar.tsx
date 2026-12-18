import { markUrl } from "../config";
import { useWidget } from "../context";

/**
 * The assistant's face: the merchant's logo when it has one, else the AgentSKU Assistant mark on the
 * launcher's disc, so the header, the welcome and each reply share the launcher's identity.
 */
export function Avatar({ size }: { size: number }) {
	const { config } = useWidget();
	const logo = config.branding.logoUrl;
	if (logo)
		return (
			<span
				aria-hidden
				style={{ width: size, height: size }}
				className="grid shrink-0 place-items-center overflow-hidden rounded-full bg-raised shadow-card"
			>
				<img src={logo} alt="" className="size-[72%] object-contain" />
			</span>
		);
	const mark = `url("${markUrl(config.apiBase)}")`;
	return (
		<span
			aria-hidden
			style={{ width: size, height: size, background: "var(--asku-launcher-bg)" }}
			className="grid shrink-0 place-items-center rounded-full"
		>
			<span
				className="size-[64%]"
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
		</span>
	);
}
