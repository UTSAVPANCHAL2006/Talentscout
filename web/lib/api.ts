// All calls from the browser to the Python backend (scout/server.py) live in this file.
// The backend URL comes from .env.local -> NEXT_PUBLIC_API_URL (default: local FastAPI).

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

// ---------- Types: these mirror the Pydantic models in scout/schemas.py ----------

export type Confidence = "High" | "Medium" | "Low";
export type OutlookRating = "Favourable" | "Competitive" | "Hard to fill";

export interface Insight {
  dimension: "demand" | "compensation" | "skills" | "employers" | "other";
  finding: string;
  confidence: Confidence;
  postings_behind_it: number;
  evidence_posting_ids: string[];
}

export interface SalaryDistribution {
  count: number;
  median: number;
  p25: number;
  p75: number;
  min: number;
  max: number;
}

export interface MarketStats {
  postings_analysed: number;
  relevant_postings: number;
  filtered_as_irrelevant: number;
  total_available_in_market: number;
  recency: {
    posted_last_7_days: number;
    posted_last_30_days: number;
    median_age_days: number | null;
  };
  top_employers: { name: string; postings: number; share: number }[];
  distinct_employers: number;
  top5_employer_share: number;
  salary: {
    currency: string;
    disclosed_count: number;
    disclosure_share: number;
    disclosed: SalaryDistribution | null;
    adzuna_estimated: SalaryDistribution | null;
    adzuna_estimated_count: number;
    converted_with_static_fx: boolean;
    source_currency: string;
  };
  top_skills: { skill: string; postings: number; share: number; share_of_skill_postings: number }[];
  postings_listing_skills: number;
  confidence_rule: string;
}

export interface SearchPlan {
  title_variants: string[];
  location: string | null;
  country_code: string;
  max_days_old: number;
  target_postings: number;
  min_relevant_postings: number;
  role_definition: string;
  counts_as: string[];
  does_not_count: string[];
  rationale: string;
}

export interface MarketBrief {
  role: string;
  location: string;
  generated_at: string;
  summary: string;
  insights: Insight[];
  recommendations: {
    suggested_job_title: string;
    salary_band: { currency: string; low: number; high: number; basis: string } | null;
    salary_band_comment: string;
    lead_skills: string[];
  };
  hiring_outlook: { rating: OutlookRating; reason: string };
  market_stats: MarketStats;
  run_notes: {
    clarifications: { question: string; answer: string }[];
    search_plan: SearchPlan;
    search_rounds: number;
    tool_calls: number;
    postings_fetched: number;
    postings_analysed: number;
    relevant_postings: number;
    assumptions: string[];
    warnings: string[];
    llm_model: string;
  };
}

// What the agent is waiting for when a run is paused.
export type Pause =
  | { type: "clarify"; questions: string[]; ambiguities: string[]; round: number }
  | { type: "plan_review"; plan: SearchPlan };

export interface RunView {
  thread_id: string;
  // "running": the agent is working in the background; poll getRun() for live steps
  status: "running" | "needs_input" | "done" | "error";
  error?: string | null;
  pause: Pause | null;
  steps: { node: string; text: string }[];
  brief: MarketBrief | null;
  brief_markdown: string | null;
}

export interface StartRunInput {
  request_text: string;
  seniority?: string;
  work_mode?: string;
  currency?: string;
  review_plan: boolean;
  user_id: string;
}

// ---------- HTTP helpers ----------

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json" },
  });
  if (!res.ok) {
    // FastAPI puts the error message in {"detail": "..."}
    const body = await res.json().catch(() => ({}));
    const detail = typeof body.detail === "string" ? body.detail : `Request failed (${res.status})`;
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export function startRun(input: StartRunInput) {
  return call<RunView>("/api/runs", { method: "POST", body: JSON.stringify(input) });
}

export function answerQuestions(threadId: string, answers: Record<string, string>) {
  return call<RunView>(`/api/runs/${threadId}/resume`, {
    method: "POST",
    body: JSON.stringify({ answers }),
  });
}

export function reviewPlan(threadId: string, action: "approve" | "edit", plan?: Partial<SearchPlan>) {
  return call<RunView>(`/api/runs/${threadId}/resume`, {
    method: "POST",
    body: JSON.stringify({ action, plan }),
  });
}

export function getRun(threadId: string) {
  return call<RunView>(`/api/runs/${threadId}`);
}

export function getHealth() {
  return call<{ ok: boolean; model: string; adzuna_configured: boolean }>("/api/health");
}

export function getPreferences(userId: string) {
  return call<Record<string, string>>(`/api/preferences/${encodeURIComponent(userId)}`);
}
