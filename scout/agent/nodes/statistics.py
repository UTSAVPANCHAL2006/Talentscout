"""Merging skill names (the model groups spellings) and computing every number in plain code."""

from __future__ import annotations

import json

from langchain_core.messages import HumanMessage, SystemMessage

from scout.agent import prompts
from scout.agent.schemas import SkillTaxonomy
from scout.agent.state import ScoutState
from scout.analysis import metrics
from scout.llm.client import LLMError, structured_call


def normalise_skills(state: ScoutState) -> dict:
    """One model call groups different spellings of a skill ("MS Excel", "Excel" -> "Excel").
    We only accept mappings for spellings we actually sent."""
    raw: dict[str, str] = {}
    for batch in state.get("batch_results", []):
        for signal in batch["signals"]:
            if not metrics.is_relevant(signal):
                continue
            for skill in signal.get("skills", []):
                if skill.strip():
                    raw.setdefault(metrics.skill_key(skill), skill.strip())
    if not raw:
        return {"skill_map": {}}
    skill_list = json.dumps(sorted(raw.values()), ensure_ascii=False)
    try:
        taxonomy = structured_call(SkillTaxonomy, [SystemMessage(prompts.TAXONOMY), HumanMessage(skill_list)])
    except LLMError as exc:
        return {"skill_map": {}, "warnings": [f"Skill taxonomy step failed ({exc}); skills are counted as written."]}

    mapping = {}
    for group in taxonomy.groups:
        if group.specific:
            name = group.canonical.strip()
        else:
            name = metrics.GENERIC_SKILL  # vague areas like "AI" are left out of the skill ranking
        if not name:
            continue
        for spelling in [*group.variants, group.canonical]:
            key = metrics.skill_key(spelling)
            if key in raw:
                mapping[key] = name
    return {"skill_map": mapping}


def aggregate(state: ScoutState) -> dict:
    """Put every batch's verdicts together and compute the numbers in code (no model here)."""
    signals: dict[str, dict] = {}
    warnings = []
    for batch in state.get("batch_results", []):
        for signal in batch["signals"]:
            signals[signal["id"]] = signal
        if batch["unanalysed"]:
            warnings.append(f"Batch {batch['batch_id']}: the model gave no verdict for {batch['unanalysed']} "
                            f"postings ({batch['error'] or 'ids skipped'}); they are left out of every statistic.")

    analysed = []
    for posting in state["postings"]:
        match = signals.get(posting["id"], {}).get("match", "unanalysed")
        if match != "unanalysed":
            analysed.append(posting)
    stats = metrics.compute_stats(analysed, signals, state["plan"], pick_currency(state),
                                   state.get("total_available", 0), skill_map=state.get("skill_map", {}))
    stats["batches"] = len(state.get("batch_results", []))
    return {"stats": stats, "warnings": warnings}


def pick_currency(state: ScoutState) -> str:
    """The currency the user asked for, if we can convert to it; otherwise the country's own."""
    local = metrics.COUNTRY_CURRENCY.get(state["plan"]["country_code"], "USD")
    wanted = (state.get("assessment") or {}).get("currency") or local
    wanted = str(wanted).upper()
    return wanted if wanted in metrics.FX_PER_USD else local
