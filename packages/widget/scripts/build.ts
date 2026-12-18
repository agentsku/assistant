/**
 * Production build: two outputs from one source tree.
 *   dist/embed/widget.[hash].js  the lazy widget bundle (IIFE, React + CSS inlined)
 *   dist/embed/loader.js         the <5 KB facade, pointing at the hashed widget file
 *   dist/embed/assistant-mark.svg the AgentSKU Assistant mark the launcher draws (CSS mask)
 * Then gzip siblings for Nginx gzip_static, and size budgets that fail the build when exceeded.
 */
import { copyFileSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { gzipSync } from "node:zlib";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { build, type InlineConfig, type Rolldown } from "vite";

const root = new URL("..", import.meta.url).pathname;
const embedDir = join(root, "dist/embed");

const BUDGET_KB = { "loader.js": 5, widget: 100 };

const base = (overrides: InlineConfig): InlineConfig => ({
	configFile: false,
	root,
	logLevel: "warn",
	publicDir: false,
	plugins: [tailwindcss(), react()],
	define: { "process.env.NODE_ENV": JSON.stringify("production") },
	...overrides,
});

function entryFile(result: Awaited<ReturnType<typeof build>>): string {
	const outputs = (Array.isArray(result) ? result : [result]) as Rolldown.RolldownOutput[];
	const chunk = outputs.flatMap((o) => o.output).find((c) => c.type === "chunk" && c.isEntry);
	if (!chunk) throw new Error("no entry chunk");
	return chunk.fileName;
}

rmSync(join(root, "dist"), { recursive: true, force: true });

const widgetFile = entryFile(
	await build(
		base({
			build: {
				outDir: embedDir,
				emptyOutDir: false,
				target: "es2022",
				minify: true,
				cssCodeSplit: false,
				rolldownOptions: {
					input: join(root, "src/embed.tsx"),
					output: { format: "iife", entryFileNames: "widget.[hash].js" },
				},
			},
		}),
	),
);

await build(
	base({
		plugins: [],
		define: { __WIDGET_FILE__: JSON.stringify(`./${widgetFile}`) },
		build: {
			outDir: embedDir,
			emptyOutDir: false,
			target: "es2020",
			minify: true,
			rolldownOptions: {
				input: join(root, "src/loader.ts"),
				output: { format: "iife", entryFileNames: "loader.js" },
			},
		},
	}),
);

copyFileSync(join(root, "public/widget/assistant-mark.svg"), join(embedDir, "assistant-mark.svg"));

/**
 * rem lengths in a bundle's CSS outside media query conditions. rem follows the host page's root
 * font size, so the widget sizes in px; breakpoints may stay in rem, which media queries resolve
 * against the browser's default size, not the page's.
 */
function remLengths(code: string): string[] {
	const outsideMedia = code.replace(/@media[^{]*\{/g, "@media{");
	return [...outsideMedia.matchAll(/(?<![\w-])\d*\.?\d+rem\b/g)].map((m) => m[0]);
}

let failed = false;
for (const file of readdirSync(embedDir)) {
	if (file === "assistant-mark.svg") {
		writeFileSync(
			join(embedDir, `${file}.gz`),
			gzipSync(readFileSync(join(embedDir, file)), { level: 9 }),
		);
		continue;
	}
	if (!file.endsWith(".js")) continue;
	const bytes = readFileSync(join(embedDir, file));
	const gz = gzipSync(bytes, { level: 9 });
	writeFileSync(join(embedDir, `${file}.gz`), gz);
	const kb = gz.length / 1024;
	const budget = file === "loader.js" ? BUDGET_KB["loader.js"] : BUDGET_KB.widget;
	const ok = kb <= budget;
	failed ||= !ok;
	console.log(
		`${ok ? "ok  " : "OVER"} ${file.padEnd(28)} ${(bytes.length / 1024).toFixed(1).padStart(7)} KB  ${kb.toFixed(1).padStart(6)} KB gz  (budget ${budget} KB)`,
	);
	const rem = remLengths(bytes.toString("utf8"));
	if (rem.length > 0) {
		failed = true;
		console.log(`REM  ${file}: sizes must be px (see widget.css): ${rem.slice(0, 5).join(", ")}`);
	}
}
if (failed) process.exit(1);
