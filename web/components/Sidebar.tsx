"use client";

// Left sidebar: the agent's pipeline as a timeline that lights up as the graph runs,
// recent briefs from this session, and backend status.

import type { MarketBrief, RunView } from "@/lib/api";
import Icon, { type IconName } from "./Icon";

// The graph's nodes, in the order a run usually visits them.
// `hitl` marks the two places where the graph can pause for the user.
export const PIPELINE: { node: string; label: string; icon: IconName; hitl?: boolean }[] = [
  { node: "intake", label: "Read request", icon: "text" },
  { node: "clarify", label: "Clarify", icon: "chat", hitl: true },
  { node: "plan_search", label: "Plan search", icon: "map" },
  { node: "review_plan", label: "Review plan", icon: "eye", hitl: true },
  { node: "fetch_postings", label: "Fetch postings", icon: "download" },
  { node: "analyse_batch", label: "Classify in parallel", icon: "layers" },
  { node: "assess_coverage", label: "Enough postings?", icon: "gauge" },
  { node: "broaden_search", label: "Broaden (at most 2×)", icon: "expand" },
  { node: "normalise_skills", label: "Merge skills", icon: "merge" },
  { node: "aggregate", label: "Compute stats", icon: "sigma" },
  { node: "write_brief", label: "Write brief", icon: "doc" },
];

const OUTLOOK = { Favourable: "good", Competitive: "warn", "Hard to fill": "bad" } as const;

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
  const finished = run?.status === "done";

  function stateOf(node: string): "done" | "active" | "waiting" | "skipped" | "" {
    if (pausedAt === node) return "waiting";
    if (busy && node === lastNode) return "active";
    if (visited.has(node)) return "done";
    return finished ? "skipped" : "";   // a finished run did not need this step
  }
  const doneCount = PIPELINE.filter((p) => visited.has(p.node)).length;
  const status = pausedAt ? "waiting for you" : busy ? "running" : finished ? "finished" : run?.status === "error" ? "stopped" : "idle";

  return (
    <aside className="sidebar">
      <div className="brand"><span className="orb" /><span>talent<span className="brand-dim">.scout</span></span></div>
      <p className="tagline">A LangGraph agent that turns a hiring request into an evidence-backed talent market brief.</p>

      <div className="side-title">
        <span>Agent pipeline</span>
        <span className={`run-state ${status.split(" ").join("-")}`}>{status}</span>
      </div>
      <div className="progress" aria-hidden><div style={{ width: `${(doneCount / PIPELINE.length) * 100}%` }} /></div>
      <ol className="pipeline">
        {PIPELINE.map((p) => {
          const st = stateOf(p.node);
          return (
            <li key={p.node} className={st}>
              <span className="node">
                {st === "done" ? <Icon name="check" size={10} /> : st === "waiting" ? <Icon name="pause" size={10} /> : null}
              </span>
              <Icon name={p.icon} size={14} className="step-icon" />
              <span className="step-label">{p.label}</span>
              {p.hitl && <span className="hitl" title="The graph can pause here for your input">you</span>}
            </li>
          );
        })}
      </ol>

      <div className="side-title"><span>Recent briefs</span>{recent.length > 0 && <span>{recent.length}</span>}</div>
      <div className="recent">
        {recent.length === 0 && <div className="empty">Briefs you run appear here.</div>}
        {recent.map((b, i) => (
          <button key={b.generated_at + i} onClick={() => onOpenRecent(i)} title={b.hiring_outlook.rating}>
            <span className={`odot ${OUTLOOK[b.hiring_outlook.rating]}`} />
            <span className="recent-text">
              <span className="recent-title">{b.role}</span>
              <span className="recent-meta">{b.location.split(" (")[0]} · {b.market_stats.relevant_postings} postings</span>
            </span>
          </button>
        ))}
      </div>

      <div className="side-card">
        <div className="row-between">
          <span><span className={`status-dot ${backendDown ? "off" : ""}`} />Agent API</span>
          <span className="muted">{backendDown ? "offline" : "online"}</span>
        </div>
        <div className="row-between">
          <span><span className={`status-dot ${health?.adzuna_configured ? "" : "off"}`} />Adzuna jobs</span>
          <span className="muted">{health?.adzuna_configured ? "connected" : "no keys"}</span>
        </div>
        {health && <ModelLine label={health.model} />}
      </div>
      <div className="side-foot">LangGraph · LangChain · Adzuna · Next.js</div>
    </aside>
  );
}

// "google_genai:gemini-3.5-flash-lite (fallbacks a, b)" -> main model + fallback count.
function ModelLine({ label }: { label: string }) {
  const [main, rest = ""] = label.split(" (fallback");
  const fallbacks = rest ? rest.split(",").length : 0;  // " a, b)" -> 2
  return (
    <div className="model" title={label}>
      <Icon name="spark" size={12} />
      <span className="mono">{main.split(":").pop()}</span>
      {fallbacks > 0 && <span className="muted">+{fallbacks}</span>}
    </div>
  );
}
