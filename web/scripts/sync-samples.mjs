// Copies the real sample runs (../samples/*/) into lib/samples.json, so the start screen and
// the How-it-works page show real numbers from real runs, never hand-typed ones.
// Per sample: the brief, its Markdown, and for each relevance label the first posting whose
// reason says something (an example of how the classifier judged it).
// Run after regenerating samples:  npm run sync-samples
import { readdirSync, readFileSync, writeFileSync, existsSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../../samples/", import.meta.url));
const LABELS = ["exact", "synonym", "adjacent", "different"];
const vague = (r) => !r || r.includes("not detailed") || r.includes("not described");

const out = [];
for (const dir of readdirSync(root).sort()) {
  const json = join(root, dir, "brief.json");
  if (!existsSync(json)) continue;
  const postingsFile = join(root, dir, "postings.json");
  const postings = existsSync(postingsFile) ? JSON.parse(readFileSync(postingsFile, "utf8")) : [];
  const verdicts = LABELS.map((label) => postings.find((p) => p.match === label && !vague(p.match_reason ?? p.evidence)))
    .filter(Boolean)
    .map((p) => ({ title: p.title, company: p.company, match: p.match, reason: p.match_reason ?? p.evidence }));
  out.push({ id: dir, brief: JSON.parse(readFileSync(json, "utf8")), markdown: readFileSync(join(root, dir, "brief.md"), "utf8"), verdicts });
}
writeFileSync(new URL("../lib/samples.json", import.meta.url), JSON.stringify(out));
console.log(`synced ${out.length} sample briefs`);
