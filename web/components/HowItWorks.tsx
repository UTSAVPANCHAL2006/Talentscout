// "How it works" tab: one real run, step by step, in plain language. Every visual is built
// from the two saved sample runs (lib/samples.ts), so nothing here is invented.

import Icon, { type IconName } from "./Icon";
import { CountUp, Reveal } from "./Motion";
import { asked, clear, fmt, money } from "@/lib/samples";

const LABEL = { exact: "The job", synonym: "Same job, other name", adjacent: "Nearby role", different: "Something else" } as const;

export default function HowItWorks() {
  const qa = asked.brief.run_notes.clarifications;
  const plan = asked.brief.run_notes.search_plan;
  const notes = asked.brief.run_notes;
  const band = asked.brief.recommendations.salary_band;
  const s = asked.brief.market_stats;

  return (
    <section className="how">
      <div className="hero">
        <span className="eyebrow-pill"><b>How it works</b> One request, five steps</span>
        <h1>From one line to a brief<br />you can defend.</h1>
        <p>You type a role and a place. The agent works out what you mean, reads live job ads, checks each one really
          is the job, and only then counts. Here is a real run, step by step.</p>
      </div>

      <div className="steps-list">
        <Step n={1} title="It understands what you asked"
              body="Your words become a role, a place and a country, plus any details you gave: seniority, remote or on-site, currency. A currency you picked before is remembered.">
          <div className="frag">
            <div className="parse-in">“Engineer, Texas”</div>
            <div className="parse-rows">
              <div><span>Role</span><b>Engineer</b><em>which kind?</em></div>
              <div><span>Place</span><b>Texas</b><em>state or city?</em></div>
              <div><span>Country</span><b>United States</b></div>
              <div><span>Currency</span><b>USD</b></div>
            </div>
          </div>
        </Step>

        <Step n={2} title="It asks when it isn't sure" flip
              body="“Engineer” could be software or civil; “Texas” could be the state or one city. Instead of guessing, it pauses with up to three questions and carries on from the same point once you answer. You can also review its search plan before anything is fetched.">
          <div className="frag">
            <span className="pause-tag">Waiting for you</span>
            {qa.map((c, i) => (
              <div key={c.question} className="frag-qa">
                <div className="q">{c.question}</div>
                <span className="answer pop" style={{ "--d": `${500 + i * 350}ms` } as React.CSSProperties}>{c.answer}</span>
              </div>
            ))}
          </div>
        </Step>

        <Step n={3} title="It searches live job ads"
              body="It drafts a plan (job titles to try, where, how recent) and then decides for itself which searches to run and how deep to go. Duplicates are removed. If too few ads turn out to be the real job, it widens the search, at most twice, and tells you.">
          <div className="frag">
            <div className="k">Plan · {plan.location ?? "whole country"} · last {plan.max_days_old} days</div>
            <div className="frag-chips">
              {plan.title_variants.map((t, i) => <span key={t} className="skill stagger" style={{ "--d": `${i * 120}ms` } as React.CSSProperties}>{t}</span>)}
            </div>
            <div className="frag-row"><span>Searches run</span><span className="num">{notes.tool_calls}</span></div>
            <div className="frag-row"><span>Ads read</span><span className="num">{fmt(notes.postings_fetched)}</span></div>
            <div className="frag-row"><span>Really the job</span><span className="num">{fmt(notes.relevant_postings)}</span></div>
          </div>
        </Step>

        <Step n={4} title="It checks every ad is really the job" flip
              body="A title search pulls in look-alikes: a “Data Analyst” ad can turn out to be procurement work. So each ad is read and labelled, and only the job itself and its other names are counted. Big searches are split into batches that are read at the same time.">
          <div className="frag verdicts">
            {clear.verdicts.map((v, i) => (
              <div key={v.title} className="verdict-row stagger" style={{ "--d": `${i * 140}ms` } as React.CSSProperties}>
                <div className="vr-top">
                  <span className="vr-title">{v.title}</span>
                  <span className={`vr-tag ${v.match}`}>{LABEL[v.match]}</span>
                </div>
                <div className="vr-reason">{v.reason}</div>
              </div>
            ))}
            <div className="frag-sub">Real labels from the Data Analyst, Bangalore run</div>
          </div>
        </Step>

        <Step n={5} title="It counts first, then writes"
              body="Every number comes from code, not from the model: demand, pay range, skills, top employers. The model writes the summary and the hiring outlook, and any number it uses must match the counts. Each insight says how many ads back it.">
          <div className="frag">
            {band && <>
              <div className="k">Pay band · {asked.brief.role}, {asked.brief.location}</div>
              <div className="frag-stat"><b className="band-text">{money(band.currency, band.low)} – {fmt(band.high)}</b></div>
              <div className="frag-sub">{band.basis}</div>
            </>}
            <div className="frag-row"><span>Relevant ads</span><span className="num">{fmt(s.relevant_postings)}</span></div>
            <div className="frag-row"><span>Posted in the last 7 days</span><span className="num">{s.recency.posted_last_7_days}</span></div>
            <div className="frag-row"><span>Hiring outlook</span><span className="num">{asked.brief.hiring_outlook.rating}</span></div>
          </div>
        </Step>
      </div>

      <Reveal className="section-head"><h2>It won't make things up</h2><span className="muted small">what happens when the data is thin or a service fails</span></Reveal>
      <div className="edges">
        {EDGES.map(([icon, title, body], i) => (
          <Reveal key={title} className="edge" delay={i * 70}>
            <span className="ins-icon"><Icon name={icon} size={15} /></span>
            <div className="edge-title">{title}</div>
            <div className="edge-body">{body}</div>
          </Reveal>
        ))}
      </div>

      <Reveal className="stats">
        <Stat v={<CountUp to={98} suffix="%" />} k="Right on hand-checked ads" s="49 real postings labelled by hand" />
        <Stat v={<CountUp to={24} />} k="Real requests tested" s="end to end, 12 of them unseen while building" />
        <Stat v={<CountUp to={15} />} k="Countries tested" s="in 13 currencies" />
        <Stat v={<CountUp to={31} />} k="Automated tests" s="run without any keys" />
      </Reveal>

      <Reveal className="hood">
        <div>
          <div className="k">Under the hood</div>
          <h3>Built as an explicit LangGraph agent</h3>
          <p>Each step above is a node in one graph. Two decisions route it: is the request clear, and are there enough
            real postings. The run can pause for you and resume exactly where it stopped.</p>
        </div>
        <div className="hood-chips">
          {HOOD.map((h, i) => <span key={h} className="stagger" style={{ "--d": `${i * 60}ms` } as React.CSSProperties}>{h}</span>)}
        </div>
      </Reveal>
    </section>
  );
}

const EDGES: [IconName, string, string][] = [
  ["coin", "Too little pay data", "A pay band needs at least five employer figures. With fewer, the brief says so instead of guessing."],
  ["gauge", "Very few ads", "It widens the search twice at most, then writes what it can, with lower confidence and a clear warning."],
  ["chat", "A vague answer", "It asks once more. If it still can't tell, it writes down the assumption it made."],
  ["layers", "Hundreds of ads", "They are split into batches and read at the same time, so big markets stay quick."],
  ["expand", "A service fails", "Job search retries when rate-limited. If an AI model is busy or out of quota, another one takes over."],
  ["info", "Nonsense or unsupported place", "It asks first. If there is still no real role, or no place the job source covers, it stops and says so rather than inventing one."],
];

const HOOD = [
  "LangGraph state graph", "Pause and resume (interrupt)", "Model-driven tool calls", "Typed outputs with Pydantic",
  "Parallel batches (Send)", "Fallback models", "Memory across runs",
];

function Step({ n, title, body, flip, children }:
  { n: number; title: string; body: string; flip?: boolean; children: React.ReactNode }) {
  return (
    <Reveal className={`step ${flip ? "flip" : ""}`}>
      <div className="step-text">
        <span className="step-n">{String(n).padStart(2, "0")}</span>
        <h3>{title}</h3>
        <p>{body}</p>
      </div>
      <div className="feature-art step-art">{children}</div>
    </Reveal>
  );
}

function Stat({ v, k, s }: { v: React.ReactNode; k: string; s: string }) {
  return (
    <div className="stat">
      <div className="stat-v">{v}</div>
      <div className="stat-k">{k}</div>
      <div className="stat-s">{s}</div>
    </div>
  );
}
