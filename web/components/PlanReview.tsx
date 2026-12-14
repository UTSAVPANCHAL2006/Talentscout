"use client";

// Second (optional) pause: approve the search plan, or edit a few fields first.

import { useState } from "react";
import type { SearchPlan } from "@/lib/api";

interface Props {
  plan: SearchPlan;
  busy: boolean;
  onApprove: () => void;
  onEdit: (changes: Partial<SearchPlan>) => void;
}

export default function PlanReview({ plan, busy, onApprove, onEdit }: Props) {
  const [titles, setTitles] = useState(plan.title_variants.join(", "));
  const [location, setLocation] = useState(plan.location ?? "");
  const [days, setDays] = useState(plan.max_days_old);
  const [target, setTarget] = useState(plan.target_postings);

  function saveEdits() {
    onEdit({
      title_variants: titles.split(",").map((t) => t.trim()).filter(Boolean),
      location: location.trim() || null, // empty = whole country
      max_days_old: Number(days),
      target_postings: Number(target),
    });
  }

  return (
    <div className="card pause">
      <div className="pause-tag">Paused · review the search plan</div>
      <h3>Search plan</h3>
      <p className="muted small" style={{ marginTop: -6 }}>{plan.rationale}</p>

      {/* The relevance rubric: every fetched posting is classified against this */}
      <div className="rubric">
        <div><span className="label">This role is</span> {plan.role_definition}</div>
        <div><span className="label">Counts as</span> {plan.counts_as.join(" · ")}</div>
        {plan.does_not_count.length > 0 && (
          <div><span className="label">Filtered out</span> {plan.does_not_count.join(" · ")}</div>
        )}
      </div>

      <label className="label">Job titles to search (comma separated)</label>
      <input className="input" value={titles} onChange={(e) => setTitles(e.target.value)} disabled={busy} />

      <div className="grid3">
        <div>
          <label className="label">Location · {plan.country_code.toUpperCase()} (empty = whole country)</label>
          <input className="input" value={location} onChange={(e) => setLocation(e.target.value)} disabled={busy} />
        </div>
        <div>
          <label className="label">Posted in last N days</label>
          <input className="input" type="number" min={1} max={365} value={days} onChange={(e) => setDays(Number(e.target.value))} disabled={busy} />
        </div>
        <div>
          <label className="label">Target postings</label>
          <input className="input" type="number" min={20} max={500} value={target} onChange={(e) => setTarget(Number(e.target.value))} disabled={busy} />
        </div>
      </div>

      <div className="actions">
        <button className="btn primary" onClick={onApprove} disabled={busy}>Approve plan ↗</button>
        <button className="btn" onClick={saveEdits} disabled={busy}>Save edits & run</button>
      </div>
    </div>
  );
}
