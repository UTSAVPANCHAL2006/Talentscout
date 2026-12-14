// Static explainer tab: the graph, where each assessment requirement lives in the code,
// how edge cases are handled, and how it was tested. Every claim here matches the code
// (scout/graph.py, scout/nodes/*, scout/config.py) and the eval reports in evals/.

import Icon, { type IconName } from "./Icon";

type Kind = "node" | "decision" | "pause" | "output";
const FLOW: { label: string; desc: string; kind: Kind; branch?: string }[] = [
  { label: "intake", desc: "An LLM reads the request into typed state: role, location, country, seniority, work mode, currency.", kind: "node" },
  { label: "Request clear?", desc: "Conditional edge route_after_intake.", kind: "decision",
    branch: "No → clarify pauses with interrupt() and 1–3 questions. Your answers resume the same thread and go back to intake, which can ask once more if an answer was vague." },
  { label: "plan_search", desc: "Title variants, location, date window, target count, and a relevance rubric.", kind: "node" },
  { label: "review_plan", desc: "Optional second pause: approve or edit the plan before anything is fetched.", kind: "pause" },
  { label: "fetch_postings", desc: "The model calls the search_jobs tool (Adzuna) and decides titles and paging; duplicates are removed.", kind: "node" },
  { label: "analyse_batch × N", desc: "Send API: batches of 20 postings classified in parallel against the rubric, with skills and stated pay.", kind: "node" },
  { label: "Enough postings?", desc: "Conditional edge route_after_coverage, counted on postings judged relevant.", kind: "decision",
    branch: "Too few → broaden_search and fetch again: retry 1 widens the date window and adds a 50 km radius, retry 2 searches the whole country. At most twice, then it continues and says so in the brief." },
  { label: "normalise_skills → aggregate", desc: "One LLM call merges skill spellings; Python computes every count, share and pay figure.", kind: "node" },
  { label: "write_brief", desc: "Pydantic structured output; code caps confidence by sample size and rejects numbers not in the stats.", kind: "node" },
  { label: "Market brief", desc: "JSON + Markdown: summary, insights, recommendations, hiring outlook, run notes.", kind: "output" },
];

const REQUIREMENTS: { tier: string; items: [string, string, string][] }[] = [
  { tier: "Must have", items: [
    ["StateGraph with typed state", "11 nodes over a TypedDict state", "scout/graph.py · scout/state.py"],
    ["Pause with interrupt()", "Clarify questions, resumed with Command(resume=…)", "scout/nodes/request.py"],
    ["Checkpointer", "MemorySaver: a paused run resumes on its thread", "scout/graph.py"],
    ["Two routing decisions", "Clarify or skip; enough postings or broaden", "add_conditional_edges"],
    ["Tool calling", "search_jobs is a @tool bound to the model", "scout/tools.py · scout/llm.py"],
    ["Structured output", "Every LLM step returns a Pydantic model", "scout/schemas.py"],
  ] },
  { tier: "Good to have", items: [
    ["Web UI that handles the pause", "This app: questions and plan review in the page", "web/"],
    ["Second pause", "Approve or edit the search plan", "scout/nodes/planning.py"],
    ["Parallel batches with Send", "One analyse_batch per 20 postings", "scout/nodes/search.py"],
    ["Retries and fallback model", "Malformed output retried; fallback chain on errors or quota", "scout/llm.py"],
  ] },
  { tier: "Stretch", items: [
    ["Long-term memory", "A LangGraph Store remembers your currency across runs", "scout/memory.py"],
  ] },
];

const EDGES: [IconName, string, string][] = [
  ["layers", "More than 200 postings", "Split into batches of 20 and classified in parallel, then merged in code. Only new postings are classified after a broaden."],
  ["gauge", "Niche roles, small places", "Broadens at most twice, then writes the brief from what it has, with confidence capped by sample size and a warning."],
  ["chat", "Vague request or answer", "Asks 1–3 targeted questions, once more if the answer is vague, then records its assumptions. Nonsense input stops honestly."],
  ["coin", "Messy or missing pay", "Hourly, daily and monthly pay converted to one annual figure in one currency. A band needs 5+ employer figures, otherwise it says so."],
  ["expand", "Rate limits and errors", "Adzuna calls are spaced and retried with backoff on 429/5xx/timeouts. LLM calls are rate-limited, time out at 30 s and fall back to other models."],
];

export default function HowItWorks() {
  return (
    <section className="how">
      <div className="hero reveal">
        <span className="eyebrow-pill"><b>LangGraph</b> Explicit graph · two pauses · tool calling</span>
        <h1>How the agent works</h1>
        <p>The LLM makes the judgement calls: what you meant, which postings are really this role, what the numbers say.
          Python does the counting, so every figure in a brief traces back to real postings.</p>
      </div>

      {/* ---- the graph, drawn like the assessment's reference flow */}
      <div className="card flow-card reveal">
        <div className="card-head"><h3>The graph</h3><span className="muted small">scout/graph.py</span></div>
        <div className="legend">
          <span><i className="lg node" />Node</span><span><i className="lg decision" />Decision (conditional edge)</span>
          <span><i className="lg pause" />Pause for you</span><span><i className="lg output" />Output</span>
        </div>
        <ol className="flow">
          {FLOW.map((f) => (
            <li key={f.label} className={`flow-row ${f.kind}`}>
              <div className="flow-main">
                <span className="flow-marker" />
                <div>
                  <div className="flow-label">{f.kind === "node" || f.kind === "pause" ? <code>{f.label}</code> : f.label}</div>
                  <div className="flow-desc">{f.desc}</div>
                </div>
              </div>
              {f.branch && <div className="flow-branch"><Icon name="arrow" size={13} />{f.branch}</div>}
            </li>
          ))}
        </ol>
      </div>

      {/* ---- tested */}
      <div className="stats reveal">
        <Stat v="98%" k="Relevance accuracy" s="on 49 hand-labelled real postings" />
        <Stat v="24" k="End-to-end requests pass" s="12 of them held out while building" />
        <Stat v="15" k="Countries" s="and 13 currencies in those runs" />
        <Stat v="31" k="Offline tests" s="graph, pauses, failures; no keys needed" />
      </div>

      {/* ---- requirement map */}
      <div className="card reveal">
        <div className="card-head"><h3>Built to the assessment</h3><span className="muted small">requirement → where it lives</span></div>
        {REQUIREMENTS.map((g) => (
          <div key={g.tier} className="req-group">
            <span className={`tier ${g.tier.split(" ").join("-").toLowerCase()}`}>{g.tier}</span>
            {g.items.map(([req, how, where]) => (
              <div key={req} className="req-row">
                <span className="req-check"><Icon name="check" size={11} /></span>
                <span className="req-name">{req}</span>
                <span className="req-how">{how}</span>
                <code className="req-where">{where}</code>
              </div>
            ))}
          </div>
        ))}
      </div>

      {/* ---- edge cases */}
      <div className="section-head reveal"><h2>Edge cases it handles</h2><span className="muted small">without crashing or guessing</span></div>
      <div className="edges reveal">
        {EDGES.map(([icon, title, body]) => (
          <div key={title} className="edge">
            <span className="ins-icon"><Icon name={icon} size={15} /></span>
            <div className="edge-title">{title}</div>
            <div className="edge-body">{body}</div>
          </div>
        ))}
        <div className="edge dark">
          <div className="k">Memory</div>
          <div className="edge-body">A MemorySaver checkpointer keeps each paused run resumable on its thread. A LangGraph Store
            (SQLite) remembers the currency you chose, across runs.</div>
        </div>
      </div>
    </section>
  );
}

function Stat({ v, k, s }: { v: string; k: string; s: string }) {
  return (
    <div className="stat">
      <div className="stat-v">{v}</div>
      <div className="stat-k">{k}</div>
      <div className="stat-s">{s}</div>
    </div>
  );
}
