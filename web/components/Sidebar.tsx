"use client";

// Left sidebar: the agent's pipeline (lights up as the graph runs), recent briefs
// from this session, and backend status.

import type { MarketBrief, RunView } from "@/lib/api";

// The graph's nodes, in the order a run usually visits them.
// `hitl` marks the two places where the graph can pause for the user.
export const PIPELINE = [
  { node: "intake", label: "Read request" },
  { node: "clarify", label: "Clarify", hitl: true },
  { node: "plan_search", label: "Plan search" },
  { node: "review_plan", label: "Review plan", hitl: true },
  { node: "fetch_postings", label: "Fetch postings" },
  { node: "analyse_batch", label: "Classify (parallel)" },
  { node: "assess_coverage", label: "Enough postings?" },
  { node: "broaden_search", label: "Broaden (≤ 2×)" },
  { node: "normalise_skills", label: "Merge skills" },
  { node: "aggregate", label: "Compute stats" },
  { node: "write_brief", label: "Write brief" },
];

interface Props {
  run: RunView | null;
  busy: boolean;
  health: { model: string; adzuna_configured: boolean } | null;
  backendDown: boolean;
  recent: MarketBrief[];
  onOpenRecent: (index: number) => void;
}

export default function Sidebar({ run, busy, health, backendDown, recent, onOpenRecent }: Props) {
  const visited = new Set((run?.steps ?? []).map((s) => s.node));
  const pausedAt = run?.status === "needs_input" ? (run.pause?.type === "clarify" ? "clarify" : "review_plan") : null;
  const lastNode = run?.steps.at(-1)?.node;

  function stateOf(node: string): string {
    if (pausedAt === node) return "waiting";
    if (busy && node === lastNode) return "active";
    return visited.has(node) ? "done" : "";
  }

  return (
    <aside className="sidebar">
      <div className="brand"><span className="orb" /><span>talent<span className="muted">.scout</span></span></div>
      <p className="tagline">
        A LangGraph agent that turns a hiring request into an evidence-backed talent market brief.
      </p>

      <div className="side-title"><span>Agent pipeline</span>{busy && <span className="mono">running</span>}</div>
      <ul className="pipeline">
        {PIPELINE.map((p) => (
          <li key={p.node} className={stateOf(p.node)}>
            <span className="dot" />
            {p.label}
            {p.hitl && <span className="hitl">pause</span>}
          </li>
        ))}
      </ul>

      <div className="side-title">Recent briefs</div>
      <div className="recent">
        {recent.length === 0 && <div className="empty">Nothing yet. Run your first scout.</div>}
        {recent.map((b, i) => (
          <button key={b.generated_at + i} onClick={() => onOpenRecent(i)}>
            <span>{b.role} · {b.location.split(" (")[0]}</span>
            <span
              className={`odot ${{ Favourable: "good", Competitive: "warn", "Hard to fill": "bad" }[b.hiring_outlook.rating]}`}
              title={b.hiring_outlook.rating}
            />
          </button>
        ))}
      </div>

      <div className="side-card">
        <div className="row-between">
          <span><span className={`status-dot ${backendDown ? "off" : ""}`} />Backend</span>
          <span className="muted">{backendDown ? "offline" : "online"}</span>
        </div>
        <div className="row-between">
          <span><span className={`status-dot ${health?.adzuna_configured ? "" : "off"}`} />Adzuna API</span>
          <span className="muted">{health?.adzuna_configured ? "ready" : "no keys"}</span>
        </div>
        {health && <ModelLine label={health.model} />}
      </div>
      <div className="side-foot">LangGraph · LangChain · Adzuna · Next.js</div>
    </aside>
  );
}

// "google_genai:gemini-3.5-flash-lite (fallbacks a, b)" -> main model + fallback count.
function ModelLine({ label }: { label: string }) {
  const [main, rest = ""] = label.split(" (fallbacks ");
  const fallbacks = rest ? rest.replace(")", "").split(",").filter(Boolean).length : 0;
  return (
    <div className="model row-between" title={label}>
      <span className="mono">{main.split(":").pop()}</span>
      {fallbacks > 0 && <span className="muted">+{fallbacks} fallback{fallbacks > 1 ? "s" : ""}</span>}
    </div>
  );
}
