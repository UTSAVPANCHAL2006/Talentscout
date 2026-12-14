"use client";

// The single page of the app. It is a small state machine:
//
//   idle ──submit──▶ working ──▶ paused (clarify / plan_review) ──answer──▶ working ──▶ done
//
// The Python backend runs the LangGraph graph in the background. We poll the run every
// second and show the agent's real steps as they finish. When the graph hits interrupt()
// the run reports "needs_input" and we show a form; answering calls /resume.

import { useEffect, useState } from "react";
import BriefView from "@/components/BriefView";
import ClarifyForm from "@/components/ClarifyForm";
import HowItWorks from "@/components/HowItWorks";
import Landing from "@/components/Landing";
import PlanReview from "@/components/PlanReview";
import RequestForm from "@/components/RequestForm";
import Sidebar from "@/components/Sidebar";
import {
  ApiError, answerQuestions, getHealth, getPreferences, getRun, reviewPlan, startRun,
  type MarketBrief, type RunView, type SearchPlan, type StartRunInput,
} from "@/lib/api";

const POLL_MS = 1000;
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

export default function Home() {
  const [run, setRun] = useState<RunView | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<"scout" | "how">("scout");
  const [health, setHealth] = useState<{ model: string; adzuna_configured: boolean } | null>(null);
  const [backendDown, setBackendDown] = useState(false);
  const [prefs, setPrefs] = useState<Record<string, string>>({});
  const [recent, setRecent] = useState<{ brief: MarketBrief; markdown: string }[]>([]);
  const [shown, setShown] = useState<{ brief: MarketBrief; markdown: string } | null>(null);
  const userId = "default"; // one user is enough for this demo; long-term memory is keyed by it

  // On load: check the backend is up and read remembered preferences (LangGraph Store).
  // If the backend is down, keep checking every 5 s, so starting it later just works.
  useEffect(() => {
    let stop = false;
    async function check() {
      try {
        setHealth(await getHealth());
        setBackendDown(false);
        getPreferences(userId).then(setPrefs).catch(() => {});
      } catch {
        setBackendDown(true);
        if (!stop) setTimeout(check, 5000);
      }
    }
    check();
    return () => { stop = true; };
  }, []);

  // Wraps every API call: starts the work, then polls until the agent pauses or finishes.
  async function act(fn: () => Promise<RunView>) {
    setBusy(true);
    setError(null);
    setTab("scout");
    try {
      let view = await fn();
      setRun(view);
      while (view.status === "running") {
        await sleep(POLL_MS);
        view = await getRun(view.thread_id);
        setRun(view); // live: the sidebar and the trace update as each node finishes
      }
      if (view.status === "error") throw new Error(view.error ?? "The agent stopped with an error.");
      if (view.status === "done" && view.brief && view.brief_markdown) {
        const item = { brief: view.brief, markdown: view.brief_markdown };
        setShown(item);
        setRecent((r) => [item, ...r].slice(0, 8));
        getPreferences(userId).then(setPrefs).catch(() => {});
      } else {
        setShown(null);
      }
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) {
        // paused runs live in server memory (MemorySaver): a backend restart forgets them
        setRun(null);
        setError("This run is no longer on the server (the backend was restarted). Please start the brief again.");
      } else {
        setError(e instanceof Error ? e.message : String(e));
      }
      if (e instanceof ApiError && (e.status === 0 || e.status >= 500)) setBackendDown(true);
    } finally {
      setBusy(false);
    }
  }

  const pause = run?.status === "needs_input" ? run.pause : null;

  return (
    <div className="shell">
      <Sidebar
        run={run}
        busy={busy}
        health={health}
        backendDown={backendDown}
        recent={recent.map((r) => r.brief)}
        onOpenRecent={(i) => { setShown(recent[i]); setTab("scout"); }}
      />

      <main className="main">
        <nav className="topbar">
          <div className="pills">
            <button className={`pill ${tab === "scout" ? "on" : ""}`} onClick={() => setTab("scout")}>Scout</button>
            <button className={`pill ${tab === "how" ? "on" : ""}`} onClick={() => setTab("how")}>How it works</button>
          </div>
          {(shown || pause) && !busy && (
            <button className="btn" onClick={() => { setRun(null); setShown(null); setError(null); }}>+ New brief</button>
          )}
        </nav>

        <div className="content">
          {tab === "how" ? <HowItWorks /> : (
            <>
              {!pause && !shown && (
                <section className="hero">
                  <span className="eyebrow-pill"><b>Agent</b> Live Adzuna postings · asks before it guesses</span>
                  <h1>Know the talent market<br />before you post the job.</h1>
                  <p>Type a role and a location. The agent asks what it needs, reads live job postings, and returns demand, pay and skills you can trace back to real ads.</p>
                </section>
              )}

              {backendDown && (
                <div className="card error">Backend not reachable. Start it with <code>uvicorn scout.server:api --port 8000</code></div>
              )}

              {!pause && !shown && (
                <RequestForm busy={busy} userId={userId} rememberedCurrency={prefs.currency}
                             onSubmit={(input: StartRunInput) => act(() => startRun(input))} />
              )}

              {!pause && !shown && !busy && <Landing onOpen={(s) => setShown({ brief: s.brief, markdown: s.markdown })} />}

              {pause?.type === "clarify" && run && (
                <ClarifyForm key={`${run.thread_id}-${pause.round}`} questions={pause.questions} ambiguities={pause.ambiguities}
                             round={pause.round} busy={busy}
                             onSubmit={(answers) => act(() => answerQuestions(run.thread_id, answers))} />
              )}

              {pause?.type === "plan_review" && run && (
                <PlanReview plan={pause.plan} busy={busy}
                            onApprove={() => act(() => reviewPlan(run.thread_id, "approve"))}
                            onEdit={(changes: Partial<SearchPlan>) => act(() => reviewPlan(run.thread_id, "edit", changes))} />
              )}

              {busy && (
                <div className="card">
                  <div className="working"><div className="spinner" /> <b>{run?.steps.at(-1)?.text ?? "Reading the request…"}</b> <span className="muted small">{run?.steps.length ?? 0} steps done · usually 20–60 seconds</span></div>
                  <div className="shimmer" style={{ marginTop: 16, width: "80%" }} />
                  <div className="shimmer" style={{ marginTop: 8, width: "55%" }} />
                </div>
              )}

              {error && <div className="card error">⚠️ {error}</div>}

              {shown && <BriefView brief={shown.brief} markdown={shown.markdown} />}

              {run && run.steps.length > 0 && (
                <details className="card steps">
                  <summary><span>Agent trace</span><span className="muted small">{run.steps.length} steps ▾</span></summary>
                  <ol>{run.steps.map((s, i) => <li key={i}><span className="mono">{s.node}</span><span>{s.text}</span></li>)}</ol>
                </details>
              )}
            </>
          )}
        </div>
      </main>
    </div>
  );
}
