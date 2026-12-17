import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

/** Dev server for the playground (index.html) and the Vitest setup. Production bundles are built by
 * scripts/build.ts, which reuses these plugins for the embed, loader and library outputs. */
export default defineConfig({
	plugins: [tailwindcss(), react()],
	define: { __WIDGET_FILE__: JSON.stringify("/src/embed.tsx") },
	test: {
		environment: "happy-dom",
		include: ["tests/**/*.test.{ts,tsx}"],
		restoreMocks: true,
	},
});
