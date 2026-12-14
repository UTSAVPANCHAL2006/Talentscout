"use client";

// The "composer": one big input for the hiring request, optional details as pill
// selects, and example chips. Submitting starts a new graph run.

import { useState } from "react";
import type { StartRunInput } from "@/lib/api";

const EXAMPLES = ["Data Analyst, Bangalore", "Engineer, Texas", "Registered Nurse, Manchester", "Rust Developer, Pune"];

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
      <form className="card composer" onSubmit={submit}>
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
              {["INR", "USD", "GBP", "EUR", "AUD", "CAD", "SGD"].map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
            <label className="toggle">
              <input type="checkbox" checked={reviewPlan} onChange={(e) => setReviewPlan(e.target.checked)} disabled={busy} />
              Review plan first
            </label>
          </div>
          <button className="btn primary" type="submit" disabled={busy || !text.trim()}>
            {busy ? "Scouting…" : "Scout market ↗"}
          </button>
        </div>
      </form>
      <div className="chips">
        {EXAMPLES.map((ex) => (
          <button type="button" key={ex} className="chip" onClick={() => setText(ex)} disabled={busy}>{ex}</button>
        ))}
      </div>
    </>
  );
}
