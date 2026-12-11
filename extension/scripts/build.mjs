/**
 * Build the extension for every browser from one TypeScript source:
 *   node scripts/build.mjs          dist/chromium, dist/firefox, dist/safari
 *   node scripts/build.mjs --e2e    dist/e2e (Chromium, with the test site allowed)
 * Safari is then made into an app by Xcode's converter (docs/my-browser.md).
 */

import { cpSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { build } from "esbuild";
import { manifest, TARGETS } from "./manifest.mjs";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const { version } = JSON.parse(readFileSync(join(root, "package.json"), "utf8"));
const e2e = process.argv.includes("--e2e");

const ENTRIES = {
  background: "src/background.ts",
  page: "src/page/agent.ts",
  popup: "src/popup/popup.ts",
};

async function one(target, folder, options) {
  const out = join(root, "dist", folder);
  rmSync(out, { recursive: true, force: true });
  mkdirSync(out, { recursive: true });
  await build({
    entryPoints: Object.fromEntries(Object.entries(ENTRIES).map(([name, file]) => [name, join(root, file)])),
    outdir: out,
    bundle: true,
    format: "iife",
    target: ["chrome116", "firefox140", "safari17"],
    legalComments: "none",
    logLevel: "warning",
  });
  cpSync(join(root, "src/popup/popup.html"), join(out, "popup.html"));
  cpSync(join(root, "src/popup/popup.css"), join(out, "popup.css"));
  cpSync(join(root, "icons"), join(out, "icons"), { recursive: true });
  writeFileSync(join(out, "manifest.json"), `${JSON.stringify(manifest(target, { version, ...options }), null, 2)}\n`);
  return out;
}

if (e2e) {
  console.log(await one("chromium", "e2e", { e2e: true }));
} else {
  for (const target of TARGETS) console.log(await one(target, target, {}));
}
