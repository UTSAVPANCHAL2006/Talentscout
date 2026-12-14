// Static explainer tab: what the agent does at each step. Handy during a demo.

const STEPS = [
  ["Intake", "An LLM reads the request into a typed RequestAssessment: role, location, country, seniority, and whether it is clear enough to search."],
  ["Clarify (pause)", "If the role or place is ambiguous, the graph calls interrupt() with 1–3 questions. Your answers resume the same thread with Command(resume=…). A vague answer gets one sharper follow-up."],
  ["Plan + rubric", "The LLM drafts a SearchPlan (title variants, location, date window, targets) and a relevance rubric: what the job does, which titles count, which adjacent roles do not. Optionally you approve or edit it (second pause)."],
  ["Fetch (tool calling)", "The model decides how to call the search_jobs tool (Adzuna title search). The tool returns a short summary to the model and the full postings as an artifact into graph state. Repeats are skipped; results are de-duplicated."],
  ["Classify in parallel", "New postings go in batches to parallel analyse_batch nodes (Send API). Against the rubric, each posting is exact / synonym / adjacent / different, with a reason, plus its skills and any stated pay. 96% accurate on a hand-labelled set."],
  ["Enough postings?", "Counted on classified postings, not raw hits. Too few → broaden (wider dates and radius, then the whole country), at most twice, classifying only new postings. Then continue and say so."],
  ["Merge skills, compute in code", "One LLM call merges skill spellings (Postgres = PostgreSQL). Python computes counts, recency, employers, pay median and middle 50%, and skill shares, so every number traces back to posting ids."],
  ["Write the brief", "The LLM writes the summary, insights and outlook as Pydantic output. Code caps confidence by sample size, drops unknown ids and skills, and rejects any number that is not in the stats."],
];

export default function HowItWorks() {
  return (
    <section style={{ display: "grid", gap: 16, paddingTop: 32 }}>
      <div className="hero" style={{ padding: "24px 16px 8px" }}>
        <h1>How the agent works</h1>
        <p>A LangGraph StateGraph with two routing decisions, two human-in-the-loop pauses, parallel analysis and long-term memory.</p>
      </div>
      <div className="bento">
        {STEPS.map(([title, body], i) => (
          <div key={title} className="tile span2">
            <div className="k mono">0{i + 1}</div>
            <div style={{ fontWeight: 600, margin: "6px 0 4px" }}>{title}</div>
            <div className="small" style={{ color: "var(--ink-2)" }}>{body}</div>
          </div>
        ))}
        <div className="tile dark span4">
          <div className="k">Memory</div>
          <p className="summary" style={{ marginBottom: 0 }}>
            A MemorySaver checkpointer keeps each paused run resumable on its thread. A LangGraph Store (SQLite) remembers your
            preferences, such as currency, across runs.
          </p>
        </div>
      </div>
    </section>
  );
}
