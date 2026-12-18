import { cva, type VariantProps } from "class-variance-authority";

/**
 * The widget's buttons (and button-like links), by intent and size. Every one gets the shared
 * focus ring. Extra classes go in `className`; there is no class merging, so they must add to the
 * variant (layout, position) rather than restyle it.
 */
export const button = cva(
	"inline-flex shrink-0 items-center justify-center rounded-full font-semibold transition focus-ring",
	{
		variants: {
			intent: {
				/** The brand fill: add to cart, send. */
				primary: "bg-brand text-on-brand hover:opacity-90 disabled:bg-none disabled:text-muted",
				/** A quiet filled action beside a primary one. */
				secondary: "bg-line text-fg hover:opacity-80 disabled:opacity-50",
				/** An accent-tinted action on a card: generic card actions, human support. */
				soft: "bg-accent-soft text-accent-text hover:bg-accent hover:text-on-accent",
				/** A floating control on content: retry, the product row's arrows. */
				raised: "bg-surface text-fg shadow-card hover:bg-raised",
				/** An icon in a toolbar: new chat, close. */
				ghost: "text-muted hover:bg-raised hover:text-fg",
				/** The strongest contrast, for stopping a reply. */
				inverse: "bg-fg text-surface",
			},
			size: {
				sm: "gap-1.5 px-3 py-1.5 text-xs active:scale-98",
				md: "h-9 gap-1.5 px-3 text-xs active:scale-98",
				lg: "gap-2 px-3 py-2 text-sm active:scale-98",
				icon: "size-9 active:scale-95",
				"icon-sm": "size-8",
			},
		},
		compoundVariants: [
			// A disabled text button keeps its shape with an outline; a disabled icon is a flat disc.
			{
				intent: "primary",
				size: ["sm", "md", "lg"],
				class: "disabled:bg-raised disabled:ring-1 disabled:ring-line disabled:ring-inset",
			},
			{ intent: "primary", size: ["icon", "icon-sm"], class: "disabled:bg-line" },
		],
		defaultVariants: { intent: "secondary", size: "md" },
	},
);

export type ButtonVariants = VariantProps<typeof button>;
