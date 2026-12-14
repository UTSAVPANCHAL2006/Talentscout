// Copies the real sample runs (../samples/*/brief.json + brief.md) into lib/samples.json,
// so the start screen shows real numbers from real runs, never hand-typed ones.
// Run after regenerating samples:  npm run sync-samples
import { readdirSync, readFileSync, writeFileSync, existsSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../../samples/", import.meta.url));
const out = [];
for (const dir of readdirSync(root).sort()) {
  const json = join(root, dir, "brief.json");
  if (!existsSync(json)) continue;
  out.push({ id: dir, brief: JSON.parse(readFileSync(json, "utf8")), markdown: readFileSync(join(root, dir, "brief.md"), "utf8") });
}
writeFileSync(new URL("../lib/samples.json", import.meta.url), JSON.stringify(out));
console.log(`synced ${out.length} sample briefs`);
