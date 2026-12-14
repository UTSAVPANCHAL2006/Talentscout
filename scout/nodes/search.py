"""Stage 3 - collect postings: the tool-calling fetch loop, the fan-out to classification, and
deterministic broadening when too few postings are the target role."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langgraph.types import Send

from .. import prompts
from ..config import get_settings
from ..jobs_api import dedupe
from ..llm import tool_model
from ..state import BatchInput, ScoutState
from ..tools import _where_or_none, search_jobs


# ====================================================================== 4. fetch (tool calling)
def _call_tool(tool_call: dict) -> tuple[ToolMessage, dict]:
    try:
        msg = search_jobs.invoke({**tool_call, "type": "tool_call"})
        return msg, msg.artifact or {}
    except Exception as exc:  # bad arguments from the model
        err = f"invalid arguments: {exc}"[:300]
        return ToolMessage(json.dumps({"error": err}), tool_call_id=tool_call["id"], status="error"), {"error": err}


def _search_key(args: dict) -> tuple:
    """Identity of a search, ignoring page count: used to skip repeated tool calls."""
    return (str(args.get("what", "")).strip().lower(), str(_where_or_none(args.get("where")) or "").lower(),
            args.get("country"), args.get("max_days_old"), args.get("distance_km"), int(args.get("start_page") or 1))


def fetch_postings(state: ScoutState) -> dict:
    """The model decides the search_jobs calls; code runs them and keeps the postings."""
    s = get_settings()
    plan, rnd = state["plan"], state.get("search_round", 0)
    existing = state.get("postings", [])
    done_before = {_search_key(r["args"]) for r in state.get("search_log", [])}
    previous = "\n".join(f"- {r['args'].get('what')} | {r['args'].get('where') or 'whole country'} | "
                         f"{r['args'].get('max_days_old')}d -> {r['returned']}" for r in state.get("search_log", []))
    messages: list = [
        SystemMessage(prompts.FETCH),
        HumanMessage(f"Search plan (round {rnd}):\n{json.dumps(plan, indent=1)}\n"
                     f"Already collected: {len(existing)} postings. Target: {plan['target_postings']}.\n"
                     f"Searches already made:\n{previous or '- none'}"),
    ]
    found: list[dict] = []
    log_rows: list[dict] = []
    warnings: list[str] = []
    total = state.get("total_available", 0)
    calls = 0
    model = tool_model([search_jobs])

    def record(args: dict, art: dict) -> None:
        nonlocal total
        found.extend(art.get("postings", []))
        total = max(total, art.get("total_available", 0) or 0)
        log_rows.append({"round": rnd, "args": args, "returned": len(art.get("postings", [])),
                         "total_available": art.get("total_available"), "error": art.get("error")})

    nudged = False
    for _ in range(8):  # agent loop: model -> tools -> model ...
        try:
            ai = model.invoke(messages)
        except Exception as exc:
            warnings.append(f"Fetch model error in round {rnd}: {type(exc).__name__}")
            break
        messages.append(ai)
        if not ai.tool_calls:
            # One reminder if the model stops well short of the target while more postings exist:
            # the model still decides what to fetch, code only points at the gap.
            have = len({p["id"] for p in existing + found})
            if not nudged and calls < s.max_tool_calls_per_round and have < 0.8 * plan["target_postings"] \
                    and total > have:
                nudged = True
                messages.append(HumanMessage(
                    f"You have {have} unique postings; the target is {plan['target_postings']} and the market "
                    f"reports {total}. Fetch more (use next_start_page on a productive title) or stop if the "
                    "remaining results would be off-target."))
                continue
            break
        replies: dict[str, ToolMessage] = {}
        to_run = []
        for tc in ai.tool_calls:
            key = _search_key(tc.get("args", {}))
            if calls >= s.max_tool_calls_per_round:
                replies[tc["id"]] = ToolMessage("Tool budget for this round is used up. Stop.", tool_call_id=tc["id"])
            elif key in done_before:
                replies[tc["id"]] = ToolMessage("Skipped: this exact search was already made. Try another title "
                                                "or stop.", tool_call_id=tc["id"])
            else:
                done_before.add(key)
                calls += 1
                to_run.append(tc)
        # The model often asks for several titles at once: run those searches in parallel.
        with ThreadPoolExecutor(max_workers=4) as pool:
            for tc, (msg, art) in zip(to_run, pool.map(_call_tool, to_run)):
                replies[tc["id"]] = msg
                record(tc.get("args", {}), art)
        messages.extend(replies[tc["id"]] for tc in ai.tool_calls)  # answers in the order of the calls

    if calls == 0:  # the model did not search at all: run the plan directly so the run still has data
        warnings.append(f"Model made no tool calls in round {rnd}; executed the plan's searches directly.")
        for title in plan["title_variants"][:4]:
            args = {"what": title, "country": plan["country_code"], "where": plan.get("location"),
                    "max_days_old": plan["max_days_old"], "pages": 2,
                    "distance_km": plan.get("distance_km")}
            _, art = _call_tool({"name": "search_jobs", "args": args, "id": f"direct-{title}"})
            calls += 1
            record(args, art)

    errors = [r["error"] for r in log_rows if r["error"]]
    if errors and len(errors) == len(log_rows):
        warnings.append(f"Every jobs API call failed in round {rnd}: {errors[0]}")

    postings, dropped = dedupe(existing + found)
    return {"postings": postings, "total_available": total,
            "tool_calls": state.get("tool_calls", 0) + calls, "search_log": log_rows,
            "warnings": warnings,
            "assumptions": [f"Data cleaning: removed {dropped} duplicate postings (same id, or same title + company + city)."]
            if dropped else []}


def _rubric(plan: dict, assessment: dict) -> str:
    """The relevance rubric every posting is judged against (written by the planner)."""
    seniority = assessment.get("seniority", "any")
    return (f"TARGET ROLE: {plan['title_variants'][0]}\n"
            f"Role definition: {plan['role_definition']}\n"
            f"Counts as this role: {', '.join(plan['counts_as'])}\n"
            f"Does NOT count (adjacent roles): {', '.join(plan.get('does_not_count') or ['-'])}\n"
            f"Requested seniority: {seniority}"
            + (" (other seniorities are 'adjacent')" if seniority != "any" else " (any seniority counts)"))


def _classified_ids(state: ScoutState) -> set[str]:
    return {s["id"] for br in state.get("batch_results", []) for s in br["signals"]}


def route_after_fetch(state: ScoutState):
    """Fan out classification of postings not classified yet: one Send per batch, in parallel.
    Earlier rounds' verdicts are kept, so a broadened search only pays for the new postings."""
    s = get_settings()
    done = _classified_ids(state)
    budget = max(0, s.max_postings_analysed - len(done))
    todo = [p for p in state.get("postings", []) if p["id"] not in done][:budget]
    if not todo:
        return "assess_coverage"
    rubric = _rubric(state["plan"], state["assessment"])
    first = len(state.get("batch_results", []))
    return [Send("analyse_batch", BatchInput(batch_id=first + i // s.batch_size,
                                             postings=todo[i: i + s.batch_size], rubric=rubric))
            for i in range(0, len(todo), s.batch_size)]



# ====================================================================== 5b. broaden
def broaden_search(state: ScoutState) -> dict:
    """Deterministic, bounded broadening so retries are predictable and explainable:
    round 1 widens the time window and radius; round 2 drops the location (country-wide)."""
    plan = dict(state["plan"])
    rnd = state.get("search_round", 0) + 1
    if rnd == 1:
        plan["max_days_old"] = min(max(plan["max_days_old"] * 2, 60), 180)
        plan["distance_km"] = 50 if plan.get("location") else None
        note = (f"Broadened search (retry 1): last {plan['max_days_old']} days"
                + (", radius 50 km." if plan.get("location") else "."))
    else:
        old_loc = plan.get("location")
        plan["location"], plan["distance_km"] = None, None
        plan["max_days_old"] = 180
        note = (f"Broadened search (retry 2): whole country instead of '{old_loc}', last 180 days."
                if old_loc else "Broadened search (retry 2): last 180 days.")
    return {"plan": plan, "search_round": rnd, "assumptions": [note]}
