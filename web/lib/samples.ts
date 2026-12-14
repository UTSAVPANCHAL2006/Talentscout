// The two real sample runs (copied from ../samples by `npm run sync-samples`), typed.
// `clear` went straight through; `asked` paused with clarifying questions.

import data from "./samples.json";
import type { MarketBrief } from "./api";

export interface Verdict { title: string; company: string; match: "exact" | "synonym" | "adjacent" | "different"; reason: string }
export interface Sample { id: string; brief: MarketBrief; markdown: string; verdicts: Verdict[] }

export const SAMPLES = data as unknown as Sample[];
export const clear = SAMPLES.find((s) => s.brief.run_notes.clarifications.length === 0) ?? SAMPLES[0];
export const asked = SAMPLES.find((s) => s.brief.run_notes.clarifications.length > 0) ?? SAMPLES[SAMPLES.length - 1];

export const fmt = (n: number) => Math.round(n).toLocaleString("en-US");
export const money = (ccy: string, n: number) => `${ccy} ${fmt(n)}`;
export const OUTLOOK_CLASS = { Favourable: "good", Competitive: "warn", "Hard to fill": "bad" } as const;
