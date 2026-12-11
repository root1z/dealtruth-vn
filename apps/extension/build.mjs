import esbuild from "esbuild";
import { cpSync, mkdirSync, rmSync } from "node:fs";
import path from "node:path";

const distDir = path.resolve("dist");
rmSync(distDir, { recursive: true, force: true });
mkdirSync(distDir, { recursive: true });

await esbuild.build({
  entryPoints: {
    service_worker: "src/background/service_worker.ts",
    popup: "src/popup/popup.ts",
  },
  outdir: distDir,
  bundle: true,
  format: "esm",
  target: ["chrome120"],
  sourcemap: false,
  minify: false,
});

await esbuild.build({
  entryPoints: {
    content: "src/content/index.ts",
  },
  outdir: distDir,
  bundle: true,
  format: "iife",
  target: ["chrome120"],
  sourcemap: false,
  minify: false,
});

cpSync("manifest.json", path.join(distDir, "manifest.json"));
cpSync("src/popup/popup.html", path.join(distDir, "popup.html"));
console.log("Built DealTruth MV3 extension into dist/");
