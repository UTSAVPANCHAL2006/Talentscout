"""HTTP API for the Next.js UI (FastAPI).

The web page never talks to LangGraph directly. It calls these endpoints:

    POST /api/runs                      start a run (runs in the background) -> "running"
    POST /api/runs/{thread_id}/resume   answer the pause (runs in the background) -> "running"
    GET  /api/runs/{thread_id}          poll: "running" (live steps), "needs_input", "done" or "error"
    GET  /api/health                    is the server configured?

Each run is one LangGraph *thread*. The checkpointer saves the thread after every node,
so when the graph pauses at interrupt(), the HTTP request can finish; the next request
resumes the same thread with Command(resume=...).

Run it:  uvicorn scout.api.server:api --reload --port 8000
"""

from __future__ import annotations

import os
import threading
import time
from typing import Any, Literal, Optional

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from scout.agent import runner  # noqa: E402
from scout.agent.graph import build_graph  # noqa: E402
from scout.agent.memory import load_preferences, open_store  # noqa: E402
from scout.config import get_settings, missing_config  # noqa: E402
from scout.llm.client import failures, model_label  # noqa: E402

# One graph for the whole server. MemorySaver (inside build_graph) keeps paused runs in RAM,
# so they survive between HTTP requests but not a server restart.
store = open_store(get_settings().memory_db_path)
graph = build_graph(store=store)
progress: dict[str, list[dict]] = {}  # thread_id -> [{"node": ..., "text": ...}], shown in the UI
# A run executes in a background thread so the UI can poll real progress (which node is
# running now) instead of waiting on one long HTTP request. thread_id -> "running" | "error: ..."
activity: dict[str, str] = {}
runs_lock = threading.Lock()

api = FastAPI(title="Talent Market Scout API")
api.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("FRONTEND_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(","),
    allow_methods=["*"], allow_headers=["*"],
)


# ------------------------------------------------------------------ request / response shapes
class StartRun(BaseModel):
    request_text: str
    seniority: Optional[Literal["intern", "junior", "mid", "senior", "lead"]] = None
    work_mode: Optional[Literal["remote", "hybrid", "onsite"]] = None
    currency: Optional[str] = None
    review_plan: bool = False
    user_id: str = "default"


class ResumeRun(BaseModel):
    # For a clarify pause: {"answers": {"question": "answer", ...}}
    answers: Optional[dict[str, str]] = None
    # For a plan pause: {"action": "approve"} or {"action": "edit", "plan": {...}}
    action: Optional[Literal["approve", "edit"]] = None
    plan: Optional[dict[str, Any]] = None


class RunView(BaseModel):
    thread_id: str
    status: Literal["running", "needs_input", "done", "error"]
    error: Optional[str] = None
    pause: Optional[dict[str, Any]] = None      # what the agent is asking, when paused
    steps: list[dict[str, str]]                  # progress log: [{"node", "text"}]
    brief: Optional[dict[str, Any]] = None
    brief_markdown: Optional[str] = None


# ------------------------------------------------------------------ helpers
def run_config(thread_id: str) -> dict:
    return {**runner.new_thread(), "configurable": {"thread_id": thread_id}}


def drive_run(thread_id: str, payload: Any) -> None:
    """Background worker: run the graph until it pauses or finishes, recording each node."""
    steps = progress.setdefault(thread_id, [])
    last = time.monotonic()
    try:
        for node, update in runner.step(graph, run_config(thread_id), payload):
            now = time.monotonic()  # seconds this step took (parallel batches: time since the previous one)
            steps.append({"node": node, "text": runner.describe(node, update), "secs": f"{now - last:.1f}"})
            last = now
        activity.pop(thread_id, None)
    except Exception as exc:  # last-resort guard: report it to the UI, never crash the server
        activity[thread_id] = f"error: Agent error: {type(exc).__name__}: {str(exc)[:300]}"


def launch_run(thread_id: str, payload: Any) -> RunView:
    with runs_lock:
        if activity.get(thread_id) == "running":
            raise HTTPException(status_code=409, detail="This run is already working.")
        activity[thread_id] = "running"
    threading.Thread(target=drive_run, args=(thread_id, payload), daemon=True).start()
    return run_view(thread_id)


def run_view(thread_id: str) -> RunView:
    state = activity.get(thread_id, "")
    steps = progress.get(thread_id, [])
    if state == "running":
        return RunView(thread_id=thread_id, status="running", steps=steps)
    if state.startswith("error: "):
        return RunView(thread_id=thread_id, status="error", error=state[len("error: "):], steps=steps)
    snap = graph.get_state(run_config(thread_id))
    if not snap.values:
        raise HTTPException(status_code=404, detail="Unknown run")
    pause = runner.pending_interrupt(graph, run_config(thread_id))
    values = snap.values
    return RunView(thread_id=thread_id, status="needs_input" if pause else "done", pause=pause,
                   steps=steps, brief=values.get("brief"), brief_markdown=values.get("brief_markdown"))


# ------------------------------------------------------------------ endpoints
@api.get("/api/health")
def health() -> dict:
    s = get_settings()
    return {"ok": True, "model": model_label(), "adzuna_configured": bool(s.adzuna_app_id and s.adzuna_app_key),
            "missing": missing_config(), "max_parallel": s.max_parallel_llm_calls,
            "llm_failures_since_start": dict(failures),
            # which commit is live: Render sets RENDER_GIT_COMMIT on every deploy
            "version": os.getenv("RENDER_GIT_COMMIT", "local")[:7]}


@api.post("/api/runs", response_model=RunView)
def start_run(body: StartRun) -> RunView:
    if not body.request_text.strip():
        raise HTTPException(status_code=422, detail="Please type a role and a location.")
    missing = missing_config()
    if missing:
        raise HTTPException(status_code=503, detail="Server is missing settings: " + ", ".join(missing))
    thread_id = runner.new_thread()["configurable"]["thread_id"]
    options = {k: v for k, v in {"seniority": body.seniority, "work_mode": body.work_mode,
                                 "currency": (body.currency or "").upper() or None}.items() if v}
    payload = runner.start_payload(body.request_text.strip(), options, body.user_id, body.review_plan)
    return launch_run(thread_id, payload)


@api.post("/api/runs/{thread_id}/resume", response_model=RunView)
def resume_run(thread_id: str, body: ResumeRun) -> RunView:
    view = run_view(thread_id)
    if view.status != "needs_input":
        raise HTTPException(status_code=409, detail="This run is not waiting for input.")
    if view.pause["type"] == "clarify":
        value: Any = body.answers or {}
    else:
        value = {"action": body.action or "approve", "plan": body.plan or {}}
    return launch_run(thread_id, runner.resume(value))


@api.get("/api/runs/{thread_id}", response_model=RunView)
def get_run(thread_id: str) -> RunView:
    return run_view(thread_id)


@api.get("/api/preferences/{user_id}")
def preferences(user_id: str) -> dict:
    return load_preferences(store, user_id)
