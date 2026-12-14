"""Stage 4 - classify postings in parallel against the rubric, then decide whether there are enough."""

from __future__ import annotations

import json

from langchain_core.messages import HumanMessage, SystemMessage

from .. import analysis, prompts
from ..config import get_settings
from ..llm import LLMError, structured_call
from ..schemas import BatchAnalysis
from ..state import BatchInput, ScoutState


# ====================================================================== 5. classify (parallel)
def _classify(postings: list[dict], rubric: str) -> dict[str, dict]:
    """One LLM call for a list of postings; returns verdicts by real posting id.
    The model sees short ids (p1, p2, ...) instead of Adzuna's long numeric ids: fewer output
    tokens, and nothing long to copy wrongly. Code maps them back."""
    short = {f"p{i}": p["id"] for i, p in enumerate(postings, 1)}
    compact = [{"id": sid, "title": p["title"], "company": p["company"], "text": p.get("description", "")[:700]}
               for sid, p in zip(short, postings)]
    msg = f"{rubric}\n\nPostings ({len(compact)}):\n{json.dumps(compact, ensure_ascii=False)}"
    result = structured_call(BatchAnalysis, [SystemMessage(prompts.BATCH), HumanMessage(msg)], fast=True)
    out: dict[str, dict] = {}
    for sig in result.postings:
        if sig.id.strip() in short:  # ignore ids we did not send
            out[short[sig.id.strip()]] = {**sig.model_dump(), "id": short[sig.id.strip()]}
    return out


def analyse_batch(payload: BatchInput) -> dict:
    """One parallel branch. Reliability ladder, with no keyword guessing:
    1. classify the batch (structured output, repair retries, fallback model - see llm.py);
    2. if the call fails, split the batch in two and try each half (smaller is easier);
    3. ids the model skipped are sent once more on their own;
    4. anything still without a verdict is marked 'unanalysed' and left OUT of the statistics."""
    postings, rubric = payload["postings"], payload["rubric"]
    verdicts: dict[str, dict] = {}
    errors: list[str] = []

    def attempt(chunk: list[dict], splits_left: int) -> None:
        try:
            verdicts.update(_classify(chunk, rubric))
        except LLMError as exc:
            if splits_left and len(chunk) > 1:
                mid = len(chunk) // 2
                attempt(chunk[:mid], splits_left - 1)
                attempt(chunk[mid:], splits_left - 1)
            else:
                errors.append(str(exc)[:160])

    attempt(postings, splits_left=1)
    missing = [p for p in postings if p["id"] not in verdicts]
    if missing and not errors:  # the model answered but skipped some ids
        attempt(missing, splits_left=0)
    signals = [verdicts.get(p["id"]) or {"id": p["id"], "match": "unanalysed", "evidence": "no model verdict",
                                         "skills": []} for p in postings]
    unanalysed = sum(1 for x in signals if x["match"] == "unanalysed")
    return {"batch_results": [{"batch_id": payload["batch_id"], "signals": signals,
                               "unanalysed": unanalysed, "error": errors[0] if errors else None}]}


def assess_coverage(state: ScoutState) -> dict:
    """Fan-in after classification: count the postings the classifier accepted as the role."""
    signals = {s["id"]: s for br in state.get("batch_results", []) for s in br["signals"]}
    relevant = sum(analysis.is_relevant(signals.get(p["id"])) for p in state.get("postings", []))
    warnings = []
    rnd, plan = state.get("search_round", 0), state["plan"]
    if relevant < plan["min_relevant_postings"] and rnd >= get_settings().max_search_retries:
        warnings.append(f"Only {relevant} postings matched the role after {rnd} broadened search(es) "
                        f"(target {plan['min_relevant_postings']}); the brief is directional.")
    return {"relevant_count": relevant, "warnings": warnings}


def route_after_coverage(state: ScoutState) -> str:
    """Decision 2: enough postings that really are this role? If not, broaden (max twice)."""
    if (state.get("relevant_count", 0) < state["plan"]["min_relevant_postings"]
            and state.get("search_round", 0) < get_settings().max_search_retries):
        return "broaden_search"
    return "normalise_skills"
