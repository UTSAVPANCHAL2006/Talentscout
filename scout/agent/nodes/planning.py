"""Planning the search (job titles, filters, what counts as the role), and the optional pause
where the user can approve or edit that plan."""

from __future__ import annotations

import json

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.types import interrupt
from pydantic import ValidationError

from scout.agent import prompts
from scout.agent.schemas import SearchPlan
from scout.agent.state import ScoutState
from scout.llm.client import LLMError, structured_call


def plan_search(state: ScoutState) -> dict:
    a = state["assessment"]
    msg = (f"Request assessment:\n{json.dumps(a, indent=1)}\n"
           f"Clarifications: {json.dumps(state.get('clarifications', []))}")
    assumptions: list[str] = []
    try:
        plan = structured_call(SearchPlan, [SystemMessage(prompts.PLAN), HumanMessage(msg)])
    except LLMError as exc:
        role = a["role"] or state["request_text"]
        plan = SearchPlan(title_variants=[role], location=a["location"] or None,
                          country_code=a["country_code"] or "us", role_definition=f"The job of a {role}.",
                          counts_as=[role], rationale="Fallback plan (planner model failed).")
        assumptions.append(f"Planner model failed ({exc}); used the role and location as given.")
    if a.get("country_code") and plan.country_code != a["country_code"]:
        plan.country_code = a["country_code"]  # the country agreed at intake wins
    if a.get("location_scope") == "country":
        plan.location = None  # a country-wide search sends no `where` to Adzuna
    if not a.get("country_code"):
        assumptions.append(f"Country not confirmed by the user; searched country code '{plan.country_code}'.")
    return {"plan": plan.model_dump(), "search_round": 0, "postings": [], "tool_calls": 0,
            "total_available": 0, "assumptions": assumptions + list(a.get("assumptions", []))}


def route_after_plan(state: ScoutState) -> str:
    return "review_plan" if state.get("review_plan") else "fetch_postings"


def review_plan(state: ScoutState) -> dict:
    """Second pause (only if the user ticked 'Review plan first'): approve the plan or edit it."""
    decision = interrupt({"type": "plan_review", "plan": state["plan"]})
    if not isinstance(decision, dict) or decision.get("action", "approve") == "approve":
        return {"assumptions": ["Search plan approved by you as proposed."]}
    edits = decision.get("plan") or {}
    try:
        plan = SearchPlan.model_validate({**state["plan"], **edits})
    except ValidationError as exc:
        return {"warnings": [f"Plan edit ignored, original plan kept: {exc.errors()[0]['msg']}"]}
    # The UI sends the whole plan back, so work out which fields really changed.
    changed = sorted(key for key, value in edits.items() if state["plan"].get(key) != value)
    if changed:
        note = f"Search plan edited by you: {', '.join(changed)}."
    else:
        note = "Search plan approved by you as proposed."
    return {"plan": plan.model_dump(), "assumptions": [note]}
