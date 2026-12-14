"use client";

// Renders the final MarketBrief (JSON from the backend) as a bento-style report.
// Every number shown here was computed in Python from real postings (scout/analysis.py).

import type { MarketBrief } from "@/lib/api";

const money = (n: number | undefined | null, ccy: string) =>
  n == null ? "n/a" : `${ccy} ${Math.round(n).toLocaleString("en-US")}`;
const pct = (x: number) => `${Math.round(x * 100)}%`;

// Turns a string into a file and triggers a browser download.
function download(filename: string, content: string, type: string) {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export default function BriefView({ brief, markdown }: { brief: MarketBrief; markdown: string }) {
  const s = brief.market_stats;
  const sal = s.salary;
  const rec = brief.recommendations;
  const notes = brief.run_notes;
  const outlookClass = { Favourable: "good", Competitive: "warn", "Hard to fill": "bad" }[brief.hiring_outlook.rating];
  const maxSkill = Math.max(1, ...s.top_skills.map((k) => k.postings));
  const payDist = sal.disclosed ?? sal.adzuna_estimated;
  // file name: keep letters and digits, turn everything else into single dashes
  const slug = Array.from(`${brief.role} ${brief.location}`.toLowerCase())
    .map((ch) => (/* a-z or 0-9 */ (ch >= "a" && ch <= "z") || (ch >= "0" && ch <= "9") ? ch : " "))
    .join("").split(" ").filter(Boolean).join("-");

  return (
    <article className="brief">
      <header className="brief-head">
        <div>
          <div className="eyebrow">Talent market brief</div>
          <h2>{brief.role} · {brief.location}</h2>
          <div className="muted small">
            {notes.relevant_postings} relevant of {notes.postings_fetched} fetched · {notes.search_rounds} search round(s) ·{" "}
            {new Date(brief.generated_at).toLocaleString()}
          </div>
        </div>
        <div className="row">
          <button className="btn" onClick={() => download(`${slug}.json`, JSON.stringify(brief, null, 2), "application/json")}>↓ JSON</button>
          <button className="btn" onClick={() => download(`${slug}.md`, markdown, "text/markdown")}>↓ Markdown</button>
        </div>
      </header>

      {/* ---- bento: dark summary tile + key numbers */}
      <section className="bento">
        <div className="tile dark span4">
          <div className="k">Summary</div>
          <p className="summary">{brief.summary}</p>
          <span className={`outlook-pill ${outlookClass}`}>Hiring outlook · {brief.hiring_outlook.rating}</span>
          <div className="outlook-reason">{brief.hiring_outlook.reason}</div>
        </div>
        <Tile k="Relevant postings" v={s.relevant_postings.toLocaleString()} sub={`${s.filtered_as_irrelevant} filtered as off-target`} />
        <Tile k="Market size (Adzuna)" v={s.total_available_in_market.toLocaleString()} sub="ads for the largest title search" />
        <Tile k="Fresh demand" v={String(s.recency.posted_last_7_days)} sub={`posted in last 7 days · median age ${s.recency.median_age_days ?? "n/a"}d`} />
        <Tile k="Median pay / year" v={money(payDist?.median, sal.currency)}
              sub={sal.disclosed ? `${sal.disclosed_count} employer-disclosed (${pct(sal.disclosure_share)})` : payDist ? "Adzuna estimates only" : "no pay data"} />
      </section>

      {/* ---- insights */}
      <section className="card">
        <h3>Insights <span className="muted small" style={{ fontWeight: 400 }}>· {s.confidence_rule}</span></h3>
        {brief.insights.map((ins, i) => (
          <div className="insight" key={i}>
            <div>
              <span className={`badge ${ins.confidence.toLowerCase()}`}>{ins.confidence}</span>
              <div className="area">{ins.dimension}</div>
            </div>
            <div>{ins.finding}</div>
            <div className="num muted small">{ins.postings_behind_it} postings</div>
          </div>
        ))}
      </section>

      {/* ---- recommendations */}
      <section className="card">
        <h3>Recommendations</h3>
        <dl className="kv">
          <dt>Job title</dt>
          <dd><strong>{rec.suggested_job_title}</strong></dd>
          <dt>Salary band</dt>
          <dd>
            {rec.salary_band ? (
              <>
                <div className="band">{money(rec.salary_band.low, rec.salary_band.currency)} – {money(rec.salary_band.high, rec.salary_band.currency)} <span className="muted small">/ year</span></div>
                <div className="muted small">{rec.salary_band.basis}</div>
              </>
            ) : <span className="muted">Not enough pay data</span>}
            <div className="small" style={{ marginTop: 4 }}>{rec.salary_band_comment}</div>
          </dd>
          <dt>Lead the JD with</dt>
          <dd>{rec.lead_skills.map((k) => <span key={k} className="chip static">{k}</span>)}</dd>
        </dl>
      </section>

      {/* ---- skills + employers */}
      <div className="two-col">
        <section className="card">
          <h3>Most requested skills{" "}
            <span className="muted small" style={{ fontWeight: 400 }}>
              · share of the {s.postings_listing_skills} postings whose snippet lists skills
            </span>
          </h3>
          {s.top_skills.length === 0 && <p className="muted small">No skills extracted.</p>}
          {s.top_skills.slice(0, 10).map((k) => (
            <div key={k.skill} className="bar-row">
              <span>{k.skill}</span>
              <div className="bar"><div style={{ width: `${(k.postings / maxSkill) * 100}%` }} /></div>
              <span className="num muted">{k.postings} · {pct(k.share_of_skill_postings)}</span>
            </div>
          ))}
        </section>
        <section className="card">
          <h3>Top hiring employers</h3>
          {s.top_employers.slice(0, 7).map((e) => (
            <div key={e.name} className="list-row"><span>{e.name}</span><span className="num muted">{e.postings}</span></div>
          ))}
          <p className="muted small" style={{ marginBottom: 0 }}>
            {s.distinct_employers} employers · top 5 hold {pct(s.top5_employer_share)} of postings
          </p>
          {payDist && (
            <p className="small" style={{ marginBottom: 0 }}>
              Middle 50% pay: {money(payDist.p25, sal.currency)} – {money(payDist.p75, sal.currency)} (n={payDist.count})
              {sal.converted_with_static_fx && <span className="muted"> · converted from {sal.source_currency} at static rates</span>}
            </p>
          )}
        </section>
      </div>

      {/* ---- run notes: what the agent asked, searched and assumed */}
      <section className="card notes">
        <h3>Run notes</h3>
        {notes.clarifications.length > 0 ? (
          <ul>{notes.clarifications.map((c, i) => <li key={i}><b>Q:</b> {c.question} — <b>A:</b> {c.answer}</li>)}</ul>
        ) : <p className="muted small">No clarifying questions were needed.</p>}
        <p className="small">
          {notes.search_plan?.title_variants ? (
            <>Searched <b>{notes.search_plan.title_variants.join(" / ")}</b> in {notes.search_plan.location ?? "the whole country"} ({notes.search_plan.country_code.toUpperCase()}), last {notes.search_plan.max_days_old} days · {notes.tool_calls} tool calls · </>
          ) : (
            <>No search was run · </>
          )}
          <span className="mono">{notes.llm_model}</span>
        </p>
        {notes.assumptions.length > 0 && <><b className="small">Assumptions</b><ul>{notes.assumptions.map((a, i) => <li key={i}>{a}</li>)}</ul></>}
        {notes.warnings.length > 0 && <><b className="small">Warnings</b><ul className="warn-text">{notes.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul></>}
      </section>
    </article>
  );
}

function Tile({ k, v, sub }: { k: string; v: string; sub?: string }) {
  return (
    <div className="tile">
      <div className="k">{k}</div>
      <div className="v">{v}</div>
      {sub && <div className="s">{sub}</div>}
    </div>
  );
}
