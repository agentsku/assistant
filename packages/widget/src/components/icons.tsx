import type { SVGProps } from "react";

const base = {
	width: 20,
	height: 20,
	viewBox: "0 0 24 24",
	fill: "none",
	stroke: "currentColor",
	strokeWidth: 2,
	strokeLinecap: "round",
	strokeLinejoin: "round",
} as const;

export const ChatIcon = (p: SVGProps<SVGSVGElement>) => (
	<svg aria-hidden="true" {...base} {...p}>
		<path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12Z" />
		<path d="M8.5 11h.01M12 11h.01M15.5 11h.01" />
	</svg>
);

export const CloseIcon = (p: SVGProps<SVGSVGElement>) => (
	<svg aria-hidden="true" {...base} {...p}>
		<path d="M18 6 6 18M6 6l12 12" />
	</svg>
);

export const SendIcon = (p: SVGProps<SVGSVGElement>) => (
	<svg aria-hidden="true" {...base} {...p}>
		<path d="M5 12h14M13 6l6 6-6 6" />
	</svg>
);

export const StopIcon = (p: SVGProps<SVGSVGElement>) => (
	<svg aria-hidden="true" {...base} {...p}>
		<rect x="7" y="7" width="10" height="10" rx="1.5" />
	</svg>
);

export const RefreshIcon = (p: SVGProps<SVGSVGElement>) => (
	<svg aria-hidden="true" {...base} {...p}>
		<path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7" />
	</svg>
);

export const ExternalIcon = (p: SVGProps<SVGSVGElement>) => (
	<svg aria-hidden="true" {...base} width={14} height={14} {...p}>
		<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5" />
	</svg>
);

export const ImageIcon = (p: SVGProps<SVGSVGElement>) => (
	<svg aria-hidden="true" {...base} width={28} height={28} strokeWidth={1.5} {...p}>
		<rect x="3" y="4" width="18" height="16" rx="2" />
		<circle cx="9" cy="10" r="1.5" />
		<path d="m21 16-5-5-9 9" />
	</svg>
);

export const SparkIcon = (p: SVGProps<SVGSVGElement>) => (
	<svg aria-hidden="true" {...base} {...p}>
		<path d="M12 3.5 13.9 9a1.6 1.6 0 0 0 1.1 1.1l5.5 1.9-5.5 1.9a1.6 1.6 0 0 0-1.1 1.1L12 20.5 10.1 15a1.6 1.6 0 0 0-1.1-1.1L3.5 12 9 10.1A1.6 1.6 0 0 0 10.1 9Z" />
	</svg>
);

export const ChevronIcon = ({
	dir = "right",
	...p
}: SVGProps<SVGSVGElement> & { dir?: "left" | "right" }) => (
	<svg aria-hidden="true" {...base} {...p}>
		<path d={dir === "left" ? "m15 18-6-6 6-6" : "m9 18 6-6-6-6"} />
	</svg>
);

export const CheckIcon = (p: SVGProps<SVGSVGElement>) => (
	<svg aria-hidden="true" {...base} {...p}>
		<path d="M20 6 9 17l-5-5" />
	</svg>
);

export const MinusIcon = (p: SVGProps<SVGSVGElement>) => (
	<svg aria-hidden="true" {...base} {...p}>
		<path d="M5 12h14" />
	</svg>
);

export const BagIcon = (p: SVGProps<SVGSVGElement>) => (
	<svg aria-hidden="true" {...base} {...p}>
		<path d="M6 8h12l-1 12H7L6 8Z" />
		<path d="M9 8V6a3 3 0 0 1 6 0v2" />
	</svg>
);

export const ThumbUpIcon = (p: SVGProps<SVGSVGElement>) => (
	<svg aria-hidden="true" {...base} {...p}>
		<path d="M7 10v11H4V10h3Zm0 0 4-7a2 2 0 0 1 3 2l-1 5h6a2 2 0 0 1 2 2.3l-1.4 7A2 2 0 0 1 17.6 21H7" />
	</svg>
);

export const ThumbDownIcon = (p: SVGProps<SVGSVGElement>) => (
	<svg aria-hidden="true" {...base} {...p}>
		<path d="M17 14V3h3v11h-3Zm0 0-4 7a2 2 0 0 1-3-2l1-5H5a2 2 0 0 1-2-2.3l1.4-7A2 2 0 0 1 6.4 3H17" />
	</svg>
);
