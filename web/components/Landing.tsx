// The start screen under the request box. Every number here comes from the two real
// sample runs in samples/ (copied by `npm run sync-samples`), never from hand-typed text:
// each card shows a small piece of a real brief, with a caption saying what the agent did.

import samples from "@/lib/samples.json";
import type { MarketBrief } from "@/lib/api";

export interface Sample { id: string; brief: MarketBrief; markdown: string }

const ALL = samples as unknown as Sample[];
const clear = ALL.find((s) => s.brief.run_notes.clarifications.length === 0) ?? ALL[0];
const asked = ALL.find((s) => s.brief.run_notes.clarifications.length > 0) ?? ALL[ALL.length - 1];

const money = (ccy: string, n: number) => `${ccy} ${Math.round(n).toLocaleString("en-US")}`;
const OUTLOOK_CLASS = { Favourable: "good", Competitive: "warn", "Hard to fill": "bad" } as const;

export default function Landing({ onOpen }: { onOpen: (s: Sample) => void }) {
  const d = clear.brief.market_stats;                     // demand + skills: the clear request
  const a = asked.brief;                                  // questions + pay: the ambiguous one
  const band = a.recommendations.salary_band;
  const sal = clear.brief.market_stats.salary;

  return (
    <div className="landing">
      <div className="section-head">
        <h2>Inside a brief</h2>
        <span className="muted small">Pieces of two real runs, saved in the repo</span>
      </div>

      <div className="bento">
        <Feature title="Asks before it guesses"
                 body="A vague request pauses the run with targeted questions; your answers resume it from the same point.">
          <div className="frag">
            <span className="pause-tag">Paused · needs detail</span>
            {a.run_notes.clarifications.map((c) => (
              <div key={c.question} className="frag-qa">
                <div className="q">{c.question}</div>
                <span className="answer">{c.answer}</span>
              </div>
            ))}
          </div>
        </Feature>

        <Feature title="Demand from live ads"
                 body="Each posting is classified against a role rubric; only real matches are counted.">
          <div className="frag">
            <div className="frag-stat"><b>{d.relevant_postings}</b><span>relevant {clear.brief.role} ads · {clear.brief.location}</span></div>
            <div className="frag-sub">{d.recency.posted_last_7_days} posted in the last 7 days · {d.filtered_as_irrelevant} filtered out</div>
            {d.top_employers.slice(0, 3).map((e) => (
              <div key={e.name} className="frag-row"><span>{e.name}</span><span className="num">{e.postings}</span></div>
            ))}
          </div>
        </Feature>

        <Feature title="Pay it can defend"
                 body="A band only from 5+ disclosed figures. Too few? It says so instead of guessing.">
          <div className="frag">
            {band && (
              <>
                <div className="frag-stat"><b className="band-text">{money(band.currency, band.low)} – {Math.round(band.high).toLocaleString("en-US")}</b></div>
                <div className="frag-sub">{a.role} · {a.location} · {band.basis}</div>
              </>
            )}
            <div className="frag-note">
              {clear.brief.location}: only {sal.disclosed_count} of {d.relevant_postings} ads disclose pay → no band
            </div>
          </div>
        </Feature>

        <Feature title="Skills employers name"
                 body="Counted once per posting, spellings merged (Postgres = PostgreSQL).">
          <div className="frag">
            <div className="frag-chips">
              {d.top_skills.slice(0, 5).map((s) => (
                <span key={s.skill} className="skill">{s.skill}<i>{s.postings}</i></span>
              ))}
            </div>
            <div className="frag-sub">of {d.postings_listing_skills} {clear.brief.role} ads that list skills</div>
          </div>
        </Feature>
      </div>

      <div className="section-head">
        <h2>Sample briefs</h2>
        <span className="muted small">Open one to see the full output</span>
      </div>
      <div className="samples">
        {ALL.map((s) => {
          const st = s.brief.market_stats;
          const band = s.brief.recommendations.salary_band;  // only exists with 5+ pay figures
          return (
            <button key={s.id} className="sample" onClick={() => onOpen(s)}>
              <span className={`odot ${OUTLOOK_CLASS[s.brief.hiring_outlook.rating]}`} />
              <span className="sample-title">{s.brief.role} · {s.brief.location.split(" (")[0]}</span>
              <span className="sample-meta">
                {st.relevant_postings} relevant · {band ? `pay ${money(band.currency, band.low)} – ${Math.round(band.high).toLocaleString("en-US")}` : "too few pay figures for a band"}
                {s.brief.run_notes.clarifications.length > 0 && ` · ${s.brief.run_notes.clarifications.length} questions asked`}
              </span>
              <span className="sample-open">Open →</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}

function Feature({ title, body, children }: { title: string; body: string; children: React.ReactNode }) {
  return (
    <div className="feature">
      <div className="feature-art">{children}</div>
      <div className="feature-title">{title}</div>
      <div className="feature-body">{body}</div>
    </div>
  );
}
