"use client";

// Renders the final MarketBrief (JSON from the backend) as a report.
// Every number shown here was computed in Python from real postings (scout/analysis.py);
// this file only lays them out.

import type { MarketBrief, OutlookRating, SalaryDistribution } from "@/lib/api";
import Icon, { type IconName } from "./Icon";

const fmt = (n: number) => Math.round(n).toLocaleString("en-US");
const money = (n: number | undefined | null, ccy: string) => (n == null ? "n/a" : `${ccy} ${fmt(n)}`);
const pct = (x: number) => `${Math.round(x * 100)}%`;

const OUTLOOKS: OutlookRating[] = ["Favourable", "Competitive", "Hard to fill"];
const OUTLOOK_CLASS = { Favourable: "good", Competitive: "warn", "Hard to fill": "bad" } as const;
const DIMENSION_ICON: Record<string, IconName> = {
  demand: "chart", compensation: "coin", skills: "layers", employers: "building", other: "info",
};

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
  const plan = notes.search_plan;
  const band = rec.salary_band;                 // only exists when 5+ employer figures back it
  const maxSkill = Math.max(1, ...s.top_skills.map((k) => k.postings));
  const maxEmployer = Math.max(1, ...s.top_employers.map((e) => e.postings));
  // file name: keep letters and digits, turn everything else into single dashes
  const slug = Array.from(`${brief.role} ${brief.location}`.toLowerCase())
    .map((ch) => ((ch >= "a" && ch <= "z") || (ch >= "0" && ch <= "9") ? ch : " "))
    .join("").split(" ").filter(Boolean).join("-");
  const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

  return (
    <article className="brief">
      {/* ---- title */}
      <header className="brief-head">
        <div>
          <div className="eyebrow">Talent market brief</div>
          <h2>{brief.role} <span className="at">in</span> {brief.location}</h2>
          <div className="meta-row">
            <span>{new Date(brief.generated_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}</span>
            <span>{notes.postings_fetched} postings read</span>
            <span>{plural(notes.search_rounds, "search round")}</span>
            {notes.clarifications.length > 0 && <span>{plural(notes.clarifications.length, "question")} asked</span>}
          </div>
        </div>
        <div className="row">
          <button className="btn" onClick={() => download(`${slug}.json`, JSON.stringify(brief, null, 2), "application/json")}>
            <Icon name="download" size={14} /> JSON
          </button>
          <button className="btn" onClick={() => download(`${slug}.md`, markdown, "text/markdown")}>
            <Icon name="download" size={14} /> Markdown
          </button>
        </div>
      </header>

      {/* ---- summary + outlook */}
      <section className="verdict">
        <div className="verdict-text">
          <div className="k">Summary</div>
          <p>{brief.summary}</p>
        </div>
        <div className="verdict-outlook">
          <div className="k">Hiring outlook</div>
          <div className={`outlook-big ${OUTLOOK_CLASS[brief.hiring_outlook.rating]}`}>{brief.hiring_outlook.rating}</div>
          <div className="scale" aria-hidden>
            {OUTLOOKS.map((o) => <span key={o} className={o === brief.hiring_outlook.rating ? `on ${OUTLOOK_CLASS[o]}` : ""} />)}
          </div>
          <div className="scale-labels"><span>Easy to hire</span><span>Hard</span></div>
          <p className="outlook-reason">{brief.hiring_outlook.reason}</p>
        </div>
      </section>

      {/* ---- key numbers: one joined grid */}
      <section className="stats">
        <Stat v={fmt(s.relevant_postings)} k="Relevant postings" sub={`${s.filtered_as_irrelevant} off-target ones filtered out`} />
        <Stat v={fmt(s.recency.posted_last_7_days)} k="Posted in the last 7 days"
              sub={s.recency.median_age_days != null ? `median posting age ${s.recency.median_age_days} days` : "posting dates missing"} />
        <Stat v={fmt(s.distinct_employers)} k="Hiring employers" sub={`top 5 hold ${pct(s.top5_employer_share)} of postings`} />
        <Stat v={pct(sal.disclosure_share)} k="Disclose pay" sub={`${sal.disclosed_count} of ${s.relevant_postings} postings`} />
      </section>

      {/* ---- recommendation: pay, title, skills */}
      <section className="card rec">
        <div className="card-head"><h3>Recommendation</h3><span className="muted small">for the job description</span></div>
        <div className="rec-grid">
          <div className="rec-pay">
            <div className="k">Salary band · per year</div>
            {band ? (
              <>
                <div className="band">{money(band.low, band.currency)} <span className="dash">–</span> {fmt(band.high)}</div>
                {sal.disclosed && <PayRange d={sal.disclosed} />}
                <div className="muted small">{band.basis}
                  {sal.converted_with_static_fx && ` · converted from ${sal.source_currency} at static rates`}</div>
              </>
            ) : (
              <>
                <div className="band muted-2">No band</div>
                <div className="need">
                  <div className="need-bar"><div style={{ width: `${Math.min(100, (sal.disclosed_count / 5) * 100)}%` }} /></div>
                  <span className="small muted">{sal.disclosed_count} of the 5 employer pay figures a band needs</span>
                </div>
              </>
            )}
            <p className="small rec-comment">{rec.salary_band_comment}</p>
          </div>
          <dl className="rec-side">
            <dt>Job title</dt>
            <dd className="title-val">{rec.suggested_job_title}</dd>
            <dt>Lead the JD with</dt>
            <dd>{rec.lead_skills.length ? rec.lead_skills.map((k) => <span key={k} className="chip static">{k}</span>)
                                       : <span className="muted small">No skill is common enough to lead with.</span>}</dd>
          </dl>
        </div>
      </section>

      {/* ---- insights */}
      <section className="card">
        <div className="card-head"><h3>Insights</h3><span className="muted small">{s.confidence_rule}</span></div>
        <div className="insights">
          {brief.insights.map((ins, i) => (
            <div className="insight" key={i}>
              <span className="ins-icon"><Icon name={DIMENSION_ICON[ins.dimension] ?? "info"} size={15} /></span>
              <div>
                <div className="ins-area">{ins.dimension}</div>
                <div className="ins-text">{ins.finding}</div>
              </div>
              <div className="ins-meta">
                <span className={`badge ${ins.confidence.toLowerCase()}`}>{ins.confidence}</span>
                <span className="muted small">{ins.postings_behind_it} postings</span>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* ---- skills + employers */}
      <div className="two-col">
        <section className="card">
          <div className="card-head"><h3>Skills employers ask for</h3></div>
          <p className="muted small card-sub">Share of the {s.postings_listing_skills} postings whose text lists skills</p>
          {s.top_skills.length === 0 && <p className="muted small">No skills extracted.</p>}
          {s.top_skills.slice(0, 10).map((k) => (
            <div key={k.skill} className="bar-row">
              <span className="bar-label">{k.skill}</span>
              <div className="bar"><div style={{ width: `${(k.postings / maxSkill) * 100}%` }} /></div>
              <span className="num">{pct(k.share_of_skill_postings)}<span className="muted"> · {k.postings}</span></span>
            </div>
          ))}
        </section>
        <section className="card">
          <div className="card-head"><h3>Top hiring employers</h3></div>
          <p className="muted small card-sub">Postings per employer, name variants merged</p>
          {s.top_employers.slice(0, 8).map((e, i) => (
            <div key={e.name} className="emp-row">
              <span className="rank">{i + 1}</span>
              <span className="emp-name">{e.name}</span>
              <span className="emp-bar"><span style={{ width: `${(e.postings / maxEmployer) * 100}%` }} /></span>
              <span className="num">{e.postings}</span>
            </div>
          ))}
        </section>
      </div>

      {/* ---- run notes: what the agent asked, searched and assumed */}
      <section className="card notes">
        <div className="card-head"><h3>How this brief was made</h3></div>
        <dl className="facts">
          {notes.clarifications.map((c, i) => (
            <div key={i} className="fact"><dt>Asked</dt><dd><span className="muted-2">{c.question}</span> <b className="answer-chip">{c.answer}</b></dd></div>
          ))}
          {plan?.title_variants ? (
            <>
              <div className="fact"><dt>Titles searched</dt><dd>{plan.title_variants.join(" · ")}</dd></div>
              <div className="fact"><dt>Where</dt><dd>{plan.location ?? "Whole country"} ({plan.country_code.toUpperCase()})</dd></div>
              <div className="fact"><dt>Window</dt><dd>Last {plan.max_days_old} days</dd></div>
              <div className="fact"><dt>Counted as the role</dt><dd>{plan.counts_as.join(", ")}</dd></div>
              {plan.does_not_count.length > 0 && <div className="fact"><dt>Filtered out</dt><dd>{plan.does_not_count.join(", ")}</dd></div>}
            </>
          ) : <div className="fact"><dt>Search</dt><dd>No search was run</dd></div>}
          <div className="fact"><dt>Postings</dt><dd>{notes.postings_fetched} fetched · {notes.postings_analysed} classified · {notes.relevant_postings} relevant</dd></div>
          <div className="fact"><dt>Agent</dt><dd>{plural(notes.tool_calls, "tool call")} · <span className="mono">{notes.llm_model}</span></dd></div>
          {s.total_available_in_market > 0 && (
            <div className="fact"><dt>Market size</dt><dd>{fmt(s.total_available_in_market)} ads on Adzuna for the largest single title search</dd></div>
          )}
        </dl>
        {notes.assumptions.length > 0 && (
          <div className="note-block"><div className="k">Assumptions</div><ul>{notes.assumptions.map((a, i) => <li key={i}>{a}</li>)}</ul></div>
        )}
        {notes.warnings.length > 0 && (
          <div className="note-block warn-block"><div className="k">Warnings</div><ul>{notes.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul></div>
        )}
      </section>
    </article>
  );
}

function Stat({ v, k, sub }: { v: string; k: string; sub: string }) {
  return (
    <div className="stat">
      <div className="stat-v">{v}</div>
      <div className="stat-k">{k}</div>
      <div className="stat-s">{sub}</div>
    </div>
  );
}

// min ─── [p25 ███ median ███ p75] ─── max, drawn on one axis.
function PayRange({ d }: { d: SalaryDistribution }) {
  const span = Math.max(1, d.max - d.min);
  const at = (x: number) => ((x - d.min) / span) * 100;
  return (
    <div className="range">
      <div className="range-track">
        <div className="range-iqr" style={{ left: `${at(d.p25)}%`, width: `${at(d.p75) - at(d.p25)}%` }} />
        <div className="range-median" style={{ left: `${at(d.median)}%` }} />
      </div>
      <div className="range-labels">
        <span>min {fmt(d.min)}</span>
        <span className="mid">median {fmt(d.median)}</span>
        <span>max {fmt(d.max)}</span>
      </div>
    </div>
  );
}
