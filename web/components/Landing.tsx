// The start screen under the request box. Every number here comes from the two real
// sample runs (lib/samples.ts, copied by `npm run sync-samples`), never from hand-typed text:
// each card shows a small piece of a real brief, with a caption saying what the agent did.

import { CountUp, Reveal } from "./Motion";
import { SAMPLES, asked, clear, fmt, money, OUTLOOK_CLASS, type Sample } from "@/lib/samples";

export default function Landing({ onOpen }: { onOpen: (s: Sample) => void }) {
  const d = clear.brief.market_stats;                     // demand + skills: the clear request
  const a = asked.brief;                                  // questions + pay: the ambiguous one
  const band = a.recommendations.salary_band;
  const sal = clear.brief.market_stats.salary;

  return (
    <div className="landing">
      <Reveal className="section-head">
        <h2>Inside a brief</h2>
        <span className="muted small">Pieces of two real runs, saved in the repo</span>
      </Reveal>

      <div className="bento">
        <Feature i={0} title="Asks before it guesses"
                 body="When a request could mean two things, it pauses with a few short questions, then carries on where it stopped.">
          <div className="frag">
            <span className="pause-tag">Paused · needs detail</span>
            {a.run_notes.clarifications.map((c, i) => (
              <div key={c.question} className="frag-qa">
                <div className="q">{c.question}</div>
                <span className="answer pop" style={{ "--d": `${600 + i * 350}ms` } as React.CSSProperties}>{c.answer}</span>
              </div>
            ))}
          </div>
        </Feature>

        <Feature i={1} title="Demand from live ads"
                 body="Every ad is read and checked against the role. Look-alike jobs are filtered out before anything is counted.">
          <div className="frag">
            <div className="frag-stat"><b><CountUp to={d.relevant_postings} /></b><span>relevant {clear.brief.role} ads · {clear.brief.location}</span></div>
            <div className="frag-sub">{d.recency.posted_last_7_days} posted in the last 7 days · {d.filtered_as_irrelevant} filtered out</div>
            {d.top_employers.slice(0, 3).map((e, i) => (
              <div key={e.name} className="frag-row stagger" style={{ "--d": `${300 + i * 120}ms` } as React.CSSProperties}><span>{e.name}</span><span className="num">{e.postings}</span></div>
            ))}
          </div>
        </Feature>

        <Feature i={2} title="Pay it can defend"
                 body="A pay band only when at least five employers state pay. With fewer, it says so instead of guessing.">
          <div className="frag">
            {band && (
              <>
                <div className="frag-stat"><b className="band-text">{money(band.currency, band.low)} – {fmt(band.high)}</b></div>
                <div className="frag-sub">{a.role} · {a.location} · {band.basis}</div>
              </>
            )}
            <div className="frag-note">
              {clear.brief.location}: only {sal.disclosed_count} of {d.relevant_postings} ads disclose pay → no band
            </div>
          </div>
        </Feature>

        <Feature i={3} title="Skills employers name"
                 body="Each skill counted once per ad, with spellings merged, so Postgres and PostgreSQL are one skill.">
          <div className="frag">
            <div className="frag-chips">
              {d.top_skills.slice(0, 5).map((s, i) => (
                <span key={s.skill} className="skill stagger" style={{ "--d": `${300 + i * 90}ms` } as React.CSSProperties}>{s.skill}<i>{s.postings}</i></span>
              ))}
            </div>
            <div className="frag-sub">of {d.postings_listing_skills} {clear.brief.role} ads that list skills</div>
          </div>
        </Feature>
      </div>

      <Reveal className="section-head">
        <h2>Sample briefs</h2>
        <span className="muted small">Open one to see the full output</span>
      </Reveal>
      <Reveal className="samples">
        {SAMPLES.map((s) => {
          const st = s.brief.market_stats;
          const band = s.brief.recommendations.salary_band;  // only exists with 5+ pay figures
          return (
            <button key={s.id} className="sample" onClick={() => onOpen(s)}>
              <span className={`odot ${OUTLOOK_CLASS[s.brief.hiring_outlook.rating]}`} />
              <span className="sample-title">{s.brief.role} · {s.brief.location.split(" (")[0]}</span>
              <span className="sample-meta">
                {st.relevant_postings} relevant · {band ? `pay ${money(band.currency, band.low)} – ${fmt(band.high)}` : "too few pay figures for a band"}
                {s.brief.run_notes.clarifications.length > 0 && ` · ${s.brief.run_notes.clarifications.length} questions asked`}
              </span>
              <span className="sample-open">Open →</span>
            </button>
          );
        })}
      </Reveal>
    </div>
  );
}

function Feature({ i, title, body, children }: { i: number; title: string; body: string; children: React.ReactNode }) {
  return (
    <Reveal className="feature" delay={(i % 2) * 90}>
      <div className="feature-art">{children}</div>
      <div className="feature-title">{title}</div>
      <div className="feature-body">{body}</div>
    </Reveal>
  );
}
