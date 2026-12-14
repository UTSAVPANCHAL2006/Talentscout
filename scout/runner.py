"""Shared driver used by the CLI and the web UI: start a run, step until it pauses or ends."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any, Callable, Iterator

from langgraph.types import Command

from .config import get_settings

NODE_LABELS = {
    "intake": "Reading the request",
    "clarify": "Waiting for your answers",
    "plan_search": "Planning the search",
    "review_plan": "Waiting for plan approval",
    "fetch_postings": "Fetching postings (tool calls)",
    "broaden_search": "Too few postings - broadening the search",
    "analyse_batch": "Classifying a batch of postings",
    "assess_coverage": "Checking we have enough of the right postings",
    "normalise_skills": "Merging skill names",
    "aggregate": "Computing market statistics",
    "write_brief": "Writing the brief",
}


def new_thread() -> dict:
    # max_concurrency caps how many parallel branches (classification batches) run at once,
    # which keeps the fan-out under the LLM provider's rate limit.
    return {"configurable": {"thread_id": str(uuid.uuid4())},
            "max_concurrency": get_settings().max_parallel_llm_calls}


def step(app, config: dict, payload: Any) -> Iterator[tuple[str, dict]]:
    """Run until the next pause or the end, yielding (node_name, update) as nodes finish."""
    for chunk in app.stream(payload, config, stream_mode="updates"):
        for node, update in chunk.items():
            if node != "__interrupt__":
                yield node, update or {}


def pending_interrupt(app, config: dict) -> dict | None:
    snap = app.get_state(config)
    for task in snap.tasks:
        if task.interrupts:
            return task.interrupts[0].value
    return None


def start_payload(request_text: str, options: dict | None, user_id: str, review_plan: bool) -> dict:
    return {"request_text": request_text, "request_options": options or {}, "user_id": user_id,
            "review_plan": review_plan, "clarifications": [], "clarify_rounds": 0}


def resume(value: Any) -> Command:
    return Command(resume=value)


def save_run(out_dir: str | Path, state: dict, transcript: list[str]) -> Path:
    """Write brief.json, brief.md, postings.json (traceability) and run_log.md."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "brief.json").write_text(json.dumps(state["brief"], indent=2, ensure_ascii=False))
    (out / "brief.md").write_text(state["brief_markdown"])
    relevant = {s["id"]: s for br in state.get("batch_results", []) for s in br["signals"]}
    rows = [{"id": p["id"], "title": p["title"], "company": p["company"], "location": p["location"],
             "created": p["created"], "salary_min": p["salary_min"], "salary_max": p["salary_max"],
             "salary_is_adzuna_estimate": p["salary_is_predicted"], "url": p["url"],
             "match": relevant.get(p["id"], {}).get("match"),
             "match_reason": relevant.get(p["id"], {}).get("match_reason"),
             "skills": relevant.get(p["id"], {}).get("skills")} for p in state.get("postings", [])]
    (out / "postings.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False))
    log = ["# Run log", "", f"Request: `{state['request_text']}`", ""] + transcript + [
        "", "## Search log (one row per search_jobs tool call)", "",
        "| Round | Query | Returned | Market total | Error |", "|---|---|---|---|---|"]
    for r in state.get("search_log", []):
        q = ", ".join(f"{k}={v}" for k, v in r["args"].items() if v not in (None, ""))
        log.append(f"| {r['round']} | {q} | {r['returned']} | {r['total_available']} | {r['error'] or ''} |")
    (out / "run_log.md").write_text("\n".join(log) + "\n")
    return out


def describe(node: str, update: dict) -> str:
    label = NODE_LABELS.get(node, node)
    if node == "intake" and "assessment" in update:
        a = update["assessment"]
        return f"{label}: role='{a['role']}', location='{a['location']}', clear={a['is_clear']}"
    if node == "fetch_postings":
        return f"{label}: {len(update.get('postings', []))} unique postings so far"
    if node == "assess_coverage":
        return f"{label}: {update.get('relevant_count')} postings are the target role"
    if node == "broaden_search":
        return f"{label}: {update.get('assumptions', [''])[0]}"
    if node == "analyse_batch":
        br = update.get("batch_results", [{}])[0]
        return f"{label} #{br.get('batch_id')}: {len(br.get('signals', []))} postings"
    if node == "plan_search":
        p = update["plan"]
        return f"{label}: {p['title_variants']} in {p.get('location') or p['country_code']}"
    return label


Printer = Callable[[str], None]
