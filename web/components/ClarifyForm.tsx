"use client";

// Shown when the graph pauses at interrupt() in the `clarify` node.
// The backend sends the answers back into the graph with Command(resume=answers).

import { useState } from "react";

interface Props {
  questions: string[];
  ambiguities: string[];
  round: number;
  busy: boolean;
  onSubmit: (answers: Record<string, string>) => void;
}

export default function ClarifyForm({ questions, ambiguities, round, busy, onSubmit }: Props) {
  // One answer per question, keyed by the question text.
  const [answers, setAnswers] = useState<Record<string, string>>({});

  return (
    <form
      className="card pause"
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit(answers);
      }}
    >
      <div className="pause-tag">Paused · the agent needs a little more detail{round > 1 && ` (round ${round})`}</div>
      <h3>Help me narrow this down</h3>
      {ambiguities.length > 0 && <p className="muted small" style={{ marginTop: -6 }}>Unclear: {ambiguities.join(" · ")}</p>}
      {questions.map((q, i) => (
        <div key={q}>
          <label className="label" htmlFor={`q${i}`}>{q}</label>
          <input
            id={`q${i}`}
            className="input"
            value={answers[q] ?? ""}
            onChange={(e) => setAnswers({ ...answers, [q]: e.target.value })}
            disabled={busy}
            autoFocus={i === 0}
          />
        </div>
      ))}
      <div className="actions">
        <button className="btn primary" type="submit" disabled={busy}>{busy ? "Resuming…" : "Continue ↗"}</button>
      </div>
    </form>
  );
}
