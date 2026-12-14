// The sections under the request box on the start screen: what a brief contains,
// why its numbers can be trusted, and what the project is built with.
// Pure presentation - no data, no state.

const OUTPUTS = [
  { k: "Demand", title: "How many jobs are open", body: "Relevant postings, fresh ads in the last 7 days and the employers hiring the most." },
  { k: "Pay", title: "What the market pays", body: "Median and middle 50% per year, with disclosed pay kept apart from estimates. No band from fewer than 5 figures." },
  { k: "Skills", title: "What employers ask for", body: "Top skills counted once per posting, with spellings like Postgres / PostgreSQL merged." },
];

const TRUST = [
  { n: "01", title: "Asks before it guesses", body: "“Engineer, Texas”? The agent pauses and asks which engineer and which city, then resumes exactly where it stopped." },
  { n: "02", title: "Every number is traceable", body: "An LLM checks every posting is really the role; Python computes the stats; any number not in the data is rejected." },
  { n: "03", title: "Honest about thin data", body: "Confidence tags follow sample size. Too few postings? It broadens the search at most twice, then says so in the brief." },
];

const STACK = ["LangGraph", "LangChain", "Gemini", "Adzuna API", "Pydantic", "FastAPI", "Next.js"];

export default function Landing() {
  return (
    <div className="landing">
      <section>
        <div className="section-head">
          <span className="eyebrow">What you get</span>
          <h2>A brief a CSM can hand to a client</h2>
        </div>
        <div className="bento">
          {OUTPUTS.map((o, i) => (
            <div key={o.k} className={`tile feature ${i === 0 ? "span2" : ""}`}>
              <span className="tag">{o.k}</span>
              <div className="feature-title">{o.title}</div>
              <div className="small muted-2">{o.body}</div>
              {i === 0 && <MiniBars />}
            </div>
          ))}
          <div className="tile dark span4 outlook-demo">
            <div>
              <div className="k">Hiring outlook</div>
              <div className="feature-title light">One clear call, with the reason behind it</div>
            </div>
            <div className="row">
              <span className="outlook-pill good">Favourable</span>
              <span className="outlook-pill warn">Competitive</span>
              <span className="outlook-pill bad">Hard to fill</span>
            </div>
          </div>
        </div>
      </section>

      <section>
        <div className="section-head">
          <span className="eyebrow">Built to be trusted</span>
          <h2>Evidence first, prose second</h2>
        </div>
        <div className="trust">
          {TRUST.map((t) => (
            <div key={t.n} className="tile">
              <div className="k mono">{t.n}</div>
              <div className="feature-title">{t.title}</div>
              <div className="small muted-2">{t.body}</div>
            </div>
          ))}
        </div>
      </section>

      <section className="stack">
        <span className="muted small">Built with</span>
        <div className="chips">{STACK.map((s) => <span key={s} className="chip quiet">{s}</span>)}</div>
      </section>
    </div>
  );
}

// A tiny decorative chart for the "Demand" tile.
function MiniBars() {
  const heights = [30, 48, 38, 62, 55, 78, 70, 92];
  return (
    <div className="mini-bars" aria-hidden>
      {heights.map((h, i) => <div key={i} style={{ height: `${h}%` }} />)}
    </div>
  );
}
