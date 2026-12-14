"""Classifying postings: is each one really the role we want? Then: do we have enough?"""

from __future__ import annotations

import json

from langchain_core.messages import HumanMessage, SystemMessage

from scout.agent import prompts
from scout.agent.schemas import BatchAnalysis
from scout.agent.state import BatchInput, ScoutState
from scout.analysis import metrics
from scout.config import get_settings
from scout.llm.client import LLMError, structured_call


def classify_postings(postings: list[dict], rubric: str) -> dict[str, dict]:
    """One LLM call for a list of postings. Returns {real posting id: verdict}.

    The model sees short ids (p1, p2, ...) instead of Adzuna's long ones: fewer tokens to write,
    and nothing long to copy wrong. We map them back here.
    """
    real_id = {}
    compact = []
    for number, posting in enumerate(postings, 1):
        short_id = f"p{number}"
        real_id[short_id] = posting["id"]
        compact.append({"id": short_id, "title": posting["title"], "company": posting["company"],
                        "text": posting.get("description", "")[:700]})

    message = f"{rubric}\n\nPostings ({len(compact)}):\n{json.dumps(compact, ensure_ascii=False)}"
    result = structured_call(BatchAnalysis, [SystemMessage(prompts.BATCH), HumanMessage(message)], fast=True)

    verdicts: dict[str, dict] = {}
    for signal in result.postings:
        short_id = signal.id.strip()
        if short_id not in real_id:  # an id we never sent
            continue
        verdicts[real_id[short_id]] = {**signal.model_dump(), "id": real_id[short_id]}
    return verdicts


def analyse_batch(payload: BatchInput) -> dict:
    """One parallel branch. If something goes wrong we try, in order:
    1. classify the whole batch (llm/client.py already retries and switches model);
    2. if that fails, split the batch in half and try each half;
    3. send any postings the model skipped one more time;
    4. whatever still has no verdict is marked 'unanalysed' and kept OUT of the stats.
    We never fall back to guessing from keywords."""
    postings, rubric = payload["postings"], payload["rubric"]
    verdicts: dict[str, dict] = {}
    errors: list[str] = []

    def attempt(chunk: list[dict], splits_left: int) -> None:
        try:
            verdicts.update(classify_postings(chunk, rubric))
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
    signals = []
    for posting in postings:
        verdict = verdicts.get(posting["id"])
        if verdict is None:
            verdict = {"id": posting["id"], "match": "unanalysed", "evidence": "no model verdict", "skills": []}
        signals.append(verdict)
    unanalysed = sum(1 for s in signals if s["match"] == "unanalysed")
    return {"batch_results": [{"batch_id": payload["batch_id"], "signals": signals,
                               "unanalysed": unanalysed, "error": errors[0] if errors else None}]}


def assess_coverage(state: ScoutState) -> dict:
    """All batches are back: count how many postings really are the role."""
    verdict_by_id = {}
    for batch in state.get("batch_results", []):
        for signal in batch["signals"]:
            verdict_by_id[signal["id"]] = signal
    relevant = sum(metrics.is_relevant(verdict_by_id.get(p["id"])) for p in state.get("postings", []))
    warnings = []
    rnd, plan = state.get("search_round", 0), state["plan"]
    if relevant < plan["min_relevant_postings"] and rnd >= get_settings().max_search_retries:
        warnings.append(f"Only {relevant} postings matched the role after {rnd} broadened search(es) "
                        f"(target {plan['min_relevant_postings']}); the brief is directional.")
    return {"relevant_count": relevant, "warnings": warnings}


def route_after_coverage(state: ScoutState) -> str:
    """Enough matching postings? If not, widen the search (at most twice)."""
    if (state.get("relevant_count", 0) < state["plan"]["min_relevant_postings"]
            and state.get("search_round", 0) < get_settings().max_search_retries):
        return "broaden_search"
    return "normalise_skills"
