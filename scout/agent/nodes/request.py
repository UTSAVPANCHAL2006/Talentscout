"""Understanding the request: the model reads it, and if something is unclear we pause and ask the user."""

from __future__ import annotations

import json

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.store.base import BaseStore
from langgraph.types import interrupt

from scout.agent import prompts
from scout.agent.memory import load_preferences
from scout.agent.schemas import RequestAssessment
from scout.agent.state import ScoutState
from scout.analysis import metrics
from scout.config import get_settings
from scout.llm.client import LLMError, structured_call


def intake(state: ScoutState, *, store: BaseStore) -> dict:
    """Read the request (plus any answers so far) and decide whether it is clear."""
    s = get_settings()
    prefs = load_preferences(store, state.get("user_id", "default"))
    opts = state.get("request_options") or {}
    rounds = state.get("clarify_rounds", 0)
    qa_lines = [f"- Q: {c['question']}\n  A: {c['answer']}" for c in state.get("clarifications", [])]
    user_msg = (
        f"Hiring request: {state['request_text']!r}\n"
        f"Structured options from the form: {json.dumps(opts) if opts else 'none'}\n"
        f"Remembered user preferences: {json.dumps(prefs) if prefs else 'none'}\n"
        f"Clarifications so far:\n{chr(10).join(qa_lines) or '- none'}\n"
        f"Clarification rounds used: {rounds} of {s.max_clarify_rounds}."
    )
    if rounds >= s.max_clarify_rounds:
        user_msg += " No rounds left: do not ask again, make and record assumptions."
    try:
        a = structured_call(RequestAssessment, [SystemMessage(prompts.INTAKE), HumanMessage(user_msg)])
    except LLMError as exc:
        # Without the model we cannot read the request, and guessing a role or a country would
        # produce a confident-looking brief about the wrong market. Stop and say why.
        return {"assessment": {"role": "", "location": "", "country_code": None, "is_clear": False,
                               "questions": [], "ambiguities": [], "assumptions": [], "seniority": "any",
                               "work_mode": "any", "currency": None, "location_scope": "unknown",
                               "stop_reason": "llm_unavailable"},
                "warnings": [f"Language model unavailable at intake: {str(exc)[:160]}"]}

    # Did the user really ask for this currency? Models like to fill in the local one, so we only
    # count it if it came from the form or appears in the user's own words.
    said = [state["request_text"]] + [c["answer"] for c in state.get("clarifications", [])]
    explicit_currency = opts.get("currency")
    if not explicit_currency and metrics.currency_mentioned(a.currency, said):
        explicit_currency = a.currency

    # Whatever the user picked in the form beats what the model guessed.
    for key in ("seniority", "work_mode", "currency"):
        if opts.get(key):
            setattr(a, key, opts[key])
    if not a.currency and prefs.get("currency"):
        a.currency = prefs["currency"]
        a.assumptions.append(f"Currency {a.currency} taken from your saved preferences.")
    if a.is_clear and a.country_code is None:  # clear, but a country Adzuna doesn't cover
        a.is_clear = False
        a.questions = a.questions or ["That location is outside the countries the jobs API covers. "
                                      "Which city in a supported country should I use?"]
    a.questions = a.questions[:3]
    return {"assessment": {**a.model_dump(), "currency_requested": explicit_currency}}


def route_after_intake(state: ScoutState) -> str:
    """Clear -> plan the search. Unclear -> ask (a limited number of rounds).
    We go straight to the brief, without searching, if the model is down or if after every round
    we still have no role or no place we can search. Searching the wrong market would be worse."""
    a = state["assessment"]
    if a.get("stop_reason"):
        return "write_brief"
    if a["is_clear"]:
        return "plan_search"
    if state.get("clarify_rounds", 0) < get_settings().max_clarify_rounds:
        return "clarify"
    if a.get("country_code") is None or not a.get("role_known", True) or not a.get("location_known", True):
        return "write_brief"
    return "plan_search"  # out of rounds: go ahead on the assumptions we recorded


def clarify(state: ScoutState) -> dict:
    """Pause the run and ask the user.

    On resume LangGraph runs this node again from the top, so nothing before interrupt() may
    have side effects. The user's answers come back as interrupt()'s return value.
    """
    a = state["assessment"]
    questions = a["questions"] or ["Could you give the exact job title and the city to search?"]
    answer = interrupt({
        "type": "clarify",
        "questions": questions,
        "ambiguities": a["ambiguities"],
        "round": state.get("clarify_rounds", 0) + 1,
    })
    # Accept {question: answer}, [answers...] or one free-text string.
    if isinstance(answer, dict):
        pairs = [(q, str(answer.get(q, "")).strip()) for q in questions]
    elif isinstance(answer, list):
        pairs = [(q, str(x).strip()) for q, x in zip(questions, answer)]
    else:
        pairs = [(" / ".join(questions), str(answer).strip())]
    round_number = state.get("clarify_rounds", 0) + 1
    new_qa = [{"question": q, "answer": ans or "(no answer)", "round": round_number} for q, ans in pairs]
    return {"clarifications": state.get("clarifications", []) + new_qa, "clarify_rounds": round_number}
