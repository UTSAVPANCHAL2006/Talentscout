"use client";

// The "composer": one big input for the hiring request, optional details as pill
// selects, and example chips. Submitting starts a new graph run.

import { useState } from "react";
import type { StartRunInput } from "@/lib/api";

// Requests verified end to end on real data (evals/): clear, ambiguous (pauses), non-English market
const EXAMPLES = ["Data Analyst, Bangalore", "Engineer, Texas", "Registered Nurse, London", "Chef, Paris"];
// Every currency the agent can convert to (scout/analysis/metrics.py COUNTRY_CURRENCY / FX_PER_USD)
const CURRENCIES = ["INR", "USD", "GBP", "EUR", "AUD", "CAD", "SGD", "NZD", "CHF", "PLN", "BRL", "MXN", "ZAR"];
// Adzuna's 19 countries (scout/agent/schemas.py SUPPORTED_COUNTRIES)
const COUNTRIES = "India, US, UK, Canada, Australia, New Zealand, Singapore, South Africa, Germany, France, " +
  "Netherlands, Belgium, Austria, Switzerland, Italy, Spain, Poland, Brazil, Mexico";

interface Props {
  busy: boolean;
  userId: string;
  rememberedCurrency?: string;
  onSubmit: (input: StartRunInput) => void;
}

export default function RequestForm({ busy, userId, rememberedCurrency, onSubmit }: Props) {
  const [text, setText] = useState("");
  const [seniority, setSeniority] = useState("");
  const [workMode, setWorkMode] = useState("");
  const [currency, setCurrency] = useState("");
  const [reviewPlan, setReviewPlan] = useState(false);

  function submit(e: React.FormEvent) {
    e.preventDefault();
    onSubmit({
      request_text: text,
      seniority: seniority || undefined,
      work_mode: workMode || undefined,
      currency: currency || undefined,
      review_plan: reviewPlan,
      user_id: userId,
    });
  }

  return (
    <>
      <form className="composer" onSubmit={submit}>
        <input
          className="composer-input"
          aria-label="Hiring request"
          placeholder="Role and location, e.g. Data Analyst, Bangalore"
          value={text}
          onChange={(e) => setText(e.target.value)}
          disabled={busy}
          required
          autoFocus
        />
        <div className="composer-bar">
          <div className="selects">
            <select className="select-pill" aria-label="Seniority" value={seniority} onChange={(e) => setSeniority(e.target.value)} disabled={busy}>
              <option value="">Any seniority</option>
              <option value="intern">Intern</option>
              <option value="junior">Junior</option>
              <option value="mid">Mid</option>
              <option value="senior">Senior</option>
              <option value="lead">Lead</option>
            </select>
            <select className="select-pill" aria-label="Work mode" value={workMode} onChange={(e) => setWorkMode(e.target.value)} disabled={busy}>
              <option value="">Any work mode</option>
              <option value="remote">Remote</option>
              <option value="hybrid">Hybrid</option>
              <option value="onsite">On-site</option>
            </select>
            <select className="select-pill" aria-label="Currency" value={currency} onChange={(e) => setCurrency(e.target.value)} disabled={busy}>
              <option value="">{rememberedCurrency ? `${rememberedCurrency} (remembered)` : "Local currency"}</option>
              {CURRENCIES.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
            <label className="toggle">
              <input type="checkbox" checked={reviewPlan} onChange={(e) => setReviewPlan(e.target.checked)} disabled={busy} />
              Review plan first
            </label>
          </div>
          <button className="send" type="submit" disabled={busy || !text.trim()}
                  aria-label={busy ? "Scouting" : "Scout market"} title="Scout market">
            {busy ? <span className="spinner light" /> : (
              <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden><path d="M8 13V3M3.5 7.5 8 3l4.5 4.5" stroke="currentColor" strokeWidth="1.8" fill="none" strokeLinecap="round" strokeLinejoin="round" /></svg>
            )}
          </button>
        </div>
      </form>
      <div className="chips">
        <span className="chips-label">Try</span>
        {EXAMPLES.map((ex) => (
          <button type="button" key={ex} className="chip" onClick={() => setText(ex)} disabled={busy}>{ex}</button>
        ))}
      </div>
      <p className="coverage">Live postings from Adzuna in 19 countries: {COUNTRIES}.</p>
    </>
  );
}
