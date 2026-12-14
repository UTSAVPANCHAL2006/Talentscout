"""Stage 1 - understand the request: intake (the LLM reads it) and clarify (human-in-the-loop pause)."""

from __future__ import annotations

import json

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.store.base import BaseStore
from langgraph.types import interrupt

from .. import analysis, prompts
from ..config import get_settings
from ..llm import LLMError, structured_call
from ..memory import load_preferences
from ..schemas import RequestAssessment
from ..state import ScoutState


# ====================================================================== 1. intake
def intake(state: ScoutState, *, store: BaseStore) -> dict:
    """Read the request (plus any answers so far) and decide whether it is clear."""
    s = get_settings()
    prefs = load_preferences(store, state.get("user_id", "default"))
    opts = state.get("request_options") or {}
    rounds = state.get("clarify_rounds", 0)
    qa = "\n".join(f"- Q: {c['question']}\n  A: {c['answer']}" for c in state.get("clarifications", []))
    user_msg = (
        f"Hiring request: {state['request_text']!r}\n"
        f"Structured options from the form: {json.dumps(opts) if opts else 'none'}\n"
        f"Remembered user preferences: {json.dumps(prefs) if prefs else 'none'}\n"
        f"Clarifications so far:\n{qa or '- none'}\n"
        f"Clarification rounds used: {rounds} of {s.max_clarify_rounds}."
        + (" No rounds left: do not ask again, make and record assumptions." if rounds >= s.max_clarify_rounds else "")
    )
    try:
        a = structured_call(RequestAssessment, [SystemMessage(prompts.INTAKE), HumanMessage(user_msg)])
    except LLMError as exc:
        # Without the model we cannot read the request, and guessing a role or a country would
        # produce a confident-looking brief about the wrong market. Stop and say why.
        return {"assessment": {"role": "", "location": "", "country_code": None, "is_clear": False,
                               "questions": [], "ambiguities": [], "assumptions": [], "seniority": "any",
                               "work_mode": "any", "currency": None, "location_scope": "unknown",
                               "stop_reason": "llm_unavailable"},
                "preferences": prefs, "warnings": [f"Language model unavailable at intake: {str(exc)[:160]}"]}

    # Explicit = chosen in the form, or written by the user. The model's claim is checked against
    # the user's own words, because models tend to fill in the local currency.
    said = [state["request_text"]] + [c["answer"] for c in state.get("clarifications", [])]
    explicit_currency = opts.get("currency") or (a.currency if analysis.currency_mentioned(a.currency, said) else None)
    # Explicit form fields beat anything inferred.
    for key in ("seniority", "work_mode", "currency"):
        if opts.get(key):
            setattr(a, key, opts[key])
    if not a.currency and prefs.get("currency"):
        a.currency = prefs["currency"]
        a.assumptions.append(f"Currency {a.currency} taken from your saved preferences.")
    if a.is_clear and a.country_code is None:
        a.is_clear = False
        a.questions = a.questions or [
            "That location is outside the countries the jobs API covers. Which city in a supported country should I use?"]
    a.questions = a.questions[:3]
    return {"assessment": {**a.model_dump(), "currency_requested": explicit_currency}, "preferences": prefs}


def route_after_intake(state: ScoutState) -> str:
    """Decision 1: clear -> plan; unclear -> pause and ask (at most max_clarify_rounds times).
    Two honest exits straight to the brief: the model is down, or after every round there is
    still no location the jobs API covers (searching some other country would be garbage)."""
    a = state["assessment"]
    if a.get("stop_reason"):
        return "write_brief"
    if a["is_clear"]:
        return "plan_search"
    if state.get("clarify_rounds", 0) < get_settings().max_clarify_rounds:
        return "clarify"
    if a.get("country_code") is None or not a.get("role_known", True) or not a.get("location_known", True):
        return "write_brief"  # would have to invent the role or the market: stop honestly
    return "plan_search"  # out of rounds: proceed on the recorded assumptions


# ====================================================================== 2. clarify (HITL pause)
def clarify(state: ScoutState) -> dict:
    """Pause the run and ask the user. Code BEFORE interrupt() re-runs on resume, so it has
    no side effects; the answers come back as interrupt()'s return value."""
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
    rnd = state.get("clarify_rounds", 0) + 1
    qa = [{"question": q, "answer": ans or "(no answer)", "round": rnd} for q, ans in pairs]
    return {"clarifications": state.get("clarifications", []) + qa, "clarify_rounds": rnd}
