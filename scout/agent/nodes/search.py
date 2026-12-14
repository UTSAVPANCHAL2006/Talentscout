"""Getting postings: the model calls the search_jobs tool, we send the results off to be
classified in parallel, and if too few match we widen the search (at most twice)."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langgraph.types import Send

from scout.agent import prompts
from scout.agent.state import BatchInput, ScoutState
from scout.config import get_settings
from scout.llm.client import tool_model
from scout.tools.adzuna import dedupe
from scout.tools.search_jobs import where_or_none, search_jobs


def run_search_tool(tool_call: dict) -> tuple[ToolMessage, dict]:
    """Run one search_jobs call. Returns the message for the model and the raw data for us."""
    try:
        message = search_jobs.invoke({**tool_call, "type": "tool_call"})
        return message, message.artifact or {}
    except Exception as exc:  # the model sent bad arguments
        error = f"invalid arguments: {exc}"[:300]
        message = ToolMessage(json.dumps({"error": error}), tool_call_id=tool_call["id"], status="error")
        return message, {"error": error}


def search_key(args: dict) -> tuple:
    """Two searches with the same key are the same search (page count aside), so we skip repeats."""
    title = str(args.get("what", "")).strip().lower()
    place = str(where_or_none(args.get("where")) or "").lower()
    start_page = int(args.get("start_page") or 1)
    return (title, place, args.get("country"), args.get("max_days_old"), args.get("distance_km"), start_page)


def searches_so_far(search_log: list[dict]) -> str:
    lines = []
    for row in search_log:
        args = row["args"]
        place = args.get("where") or "whole country"
        lines.append(f"- {args.get('what')} | {place} | {args.get('max_days_old')}d -> {row['returned']}")
    return "\n".join(lines) or "- none"


def fetch_postings(state: ScoutState) -> dict:
    """The model decides the search_jobs calls; code runs them and keeps the postings."""
    s = get_settings()
    plan, rnd = state["plan"], state.get("search_round", 0)
    existing = state.get("postings", [])
    done_before = {search_key(r["args"]) for r in state.get("search_log", [])}
    messages: list = [
        SystemMessage(prompts.FETCH),
        HumanMessage(f"Search plan (round {rnd}):\n{json.dumps(plan, indent=1)}\n"
                     f"Already collected: {len(existing)} postings. Target: {plan['target_postings']}.\n"
                     f"Searches already made:\n{searches_so_far(state.get('search_log', []))}"),
    ]
    found: list[dict] = []
    log_rows: list[dict] = []
    warnings: list[str] = []
    total = state.get("total_available", 0)
    calls = 0
    model = tool_model([search_jobs])

    def record(args: dict, result: dict) -> None:
        nonlocal total
        found.extend(result.get("postings", []))
        total = max(total, result.get("total_available", 0) or 0)
        log_rows.append({"round": rnd, "args": args, "returned": len(result.get("postings", [])),
                         "total_available": result.get("total_available"), "error": result.get("error")})

    nudged = False
    for _ in range(8):  # the agent loop: model -> tools -> model -> ...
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
            short_of_target = have < 0.8 * plan["target_postings"] and total > have
            budget_left = calls < s.max_tool_calls_per_round
            if short_of_target and budget_left and not nudged:
                nudged = True
                messages.append(HumanMessage(
                    f"You have {have} unique postings; the target is {plan['target_postings']} and the market "
                    f"reports {total}. Fetch more (use next_start_page on a productive title) or stop if the "
                    "remaining results would be off-target."))
                continue
            break
        replies: dict[str, ToolMessage] = {}
        to_run = []
        for call in ai.tool_calls:
            key = search_key(call.get("args", {}))
            if calls >= s.max_tool_calls_per_round:
                replies[call["id"]] = ToolMessage("Tool budget for this round is used up. Stop.",
                                                  tool_call_id=call["id"])
            elif key in done_before:
                replies[call["id"]] = ToolMessage("Skipped: this exact search was already made. "
                                                  "Try another title or stop.", tool_call_id=call["id"])
            else:
                done_before.add(key)
                calls += 1
                to_run.append(call)

        # The model often asks for several titles at once, so run those searches in parallel.
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = pool.map(run_search_tool, to_run)
            for call, (message, result) in zip(to_run, results):
                replies[call["id"]] = message
                record(call.get("args", {}), result)

        # Reply in the same order the model made the calls.
        for call in ai.tool_calls:
            messages.append(replies[call["id"]])

    if calls == 0:  # the model never searched: run the plan's searches ourselves so we still get data
        warnings.append(f"Model made no tool calls in round {rnd}; executed the plan's searches directly.")
        for title in plan["title_variants"][:4]:
            args = {"what": title, "country": plan["country_code"], "where": plan.get("location"),
                    "max_days_old": plan["max_days_old"], "pages": 2,
                    "distance_km": plan.get("distance_km")}
            _, result = run_search_tool({"name": "search_jobs", "args": args, "id": f"direct-{title}"})
            calls += 1
            record(args, result)

    errors = [r["error"] for r in log_rows if r["error"]]
    if errors and len(errors) == len(log_rows):
        warnings.append(f"Every jobs API call failed in round {rnd}: {errors[0]}")

    postings, dropped = dedupe(existing + found)
    assumptions = []
    if dropped:
        assumptions.append(f"Data cleaning: removed {dropped} duplicate postings "
                           "(same id, or same title + company + city).")
    return {"postings": postings, "total_available": total, "tool_calls": state.get("tool_calls", 0) + calls,
            "search_log": log_rows, "warnings": warnings, "assumptions": assumptions}


def build_rubric(plan: dict, assessment: dict) -> str:
    """What every posting is judged against. The planner wrote these parts."""
    seniority = assessment.get("seniority", "any")
    if seniority == "any":
        seniority_note = "(any seniority counts)"
    else:
        seniority_note = "(other seniorities are 'adjacent')"
    return (f"TARGET ROLE: {plan['title_variants'][0]}\n"
            f"Role definition: {plan['role_definition']}\n"
            f"Counts as this role: {', '.join(plan['counts_as'])}\n"
            f"Does NOT count (adjacent roles): {', '.join(plan.get('does_not_count') or ['-'])}\n"
            f"Requested seniority: {seniority} {seniority_note}")


def already_classified(state: ScoutState) -> set[str]:
    ids = set()
    for batch in state.get("batch_results", []):
        for signal in batch["signals"]:
            ids.add(signal["id"])
    return ids


def route_after_fetch(state: ScoutState):
    """Send each batch of new postings to analyse_batch; LangGraph runs them in parallel.
    Postings classified in an earlier round are skipped, so a wider search only pays for new ones."""
    s = get_settings()
    done = already_classified(state)
    budget = max(0, s.max_postings_analysed - len(done))
    todo = [p for p in state.get("postings", []) if p["id"] not in done][:budget]
    if not todo:
        return "assess_coverage"
    rubric = build_rubric(state["plan"], state["assessment"])
    next_batch_id = len(state.get("batch_results", []))
    sends = []
    for start in range(0, len(todo), s.batch_size):
        batch = todo[start: start + s.batch_size]
        sends.append(Send("analyse_batch", BatchInput(batch_id=next_batch_id, postings=batch, rubric=rubric)))
        next_batch_id += 1
    return sends


def broaden_search(state: ScoutState) -> dict:
    """Fixed steps, so a retry is easy to explain:
    retry 1 looks further back in time and wider around the city; retry 2 searches the whole country."""
    plan = dict(state["plan"])
    rnd = state.get("search_round", 0) + 1
    if rnd == 1:
        plan["max_days_old"] = min(max(plan["max_days_old"] * 2, 60), 180)
        plan["distance_km"] = 50 if plan.get("location") else None
        radius = ", radius 50 km." if plan.get("location") else "."
        note = f"Broadened search (retry 1): last {plan['max_days_old']} days{radius}"
    else:
        old_loc = plan.get("location")
        plan["location"], plan["distance_km"] = None, None
        plan["max_days_old"] = 180
        if old_loc:
            note = f"Broadened search (retry 2): whole country instead of '{old_loc}', last 180 days."
        else:
            note = "Broadened search (retry 2): last 180 days."
    return {"plan": plan, "search_round": rnd, "assumptions": [note]}
