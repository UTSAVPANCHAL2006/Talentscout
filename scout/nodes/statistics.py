"""Stage 5 - merge skill names (LLM taxonomy) and compute every statistic in code."""

from __future__ import annotations

import json

from langchain_core.messages import HumanMessage, SystemMessage

from .. import analysis, prompts
from ..llm import LLMError, structured_call
from ..schemas import SkillTaxonomy
from ..state import ScoutState


# ====================================================================== 6. skill taxonomy
def normalise_skills(state: ScoutState) -> dict:
    """One LLM call merges the raw skill spellings of the relevant postings into a taxonomy
    ("MS Excel", "Excel" -> "Excel"). Validated: only spellings we sent are mapped."""
    raw: dict[str, str] = {}
    for br in state.get("batch_results", []):
        for sig in br["signals"]:
            if analysis.is_relevant(sig):
                for s in sig.get("skills", []):
                    if s.strip():
                        raw.setdefault(analysis.skill_key(s), s.strip())
    if not raw:
        return {"skill_map": {}}
    try:
        tax = structured_call(SkillTaxonomy, [SystemMessage(prompts.TAXONOMY),
                                              HumanMessage(json.dumps(sorted(raw.values()), ensure_ascii=False))])
    except LLMError as exc:
        return {"skill_map": {}, "warnings": [f"Skill taxonomy step failed ({exc}); skills are counted as written."]}
    mapping = {}
    for g in tax.groups:
        if not g.specific:  # vague area ("AI", "Data Analytics"): left out of the skill ranking
            for v in [*g.variants, g.canonical]:
                if analysis.skill_key(v) in raw:
                    mapping[analysis.skill_key(v)] = analysis.GENERIC_SKILL
            continue
        for v in [*g.variants, g.canonical]:
            if analysis.skill_key(v) in raw and g.canonical.strip():
                mapping[analysis.skill_key(v)] = g.canonical.strip()
    return {"skill_map": mapping}


# ====================================================================== 7. statistics
def aggregate(state: ScoutState) -> dict:
    """Fan-in: merge all batch signals and compute the statistics in code."""
    signals: dict[str, dict] = {}
    warnings = []
    for br in state.get("batch_results", []):
        for sig in br["signals"]:
            signals[sig["id"]] = sig
        if br["unanalysed"]:
            warnings.append(f"Batch {br['batch_id']}: the model gave no verdict for {br['unanalysed']} postings "
                            f"({br['error'] or 'ids skipped'}); they are left out of every statistic.")
    analysed = [p for p in state["postings"]
                if signals.get(p["id"], {}).get("match", "unanalysed") != "unanalysed"]
    stats = analysis.compute_stats(analysed, signals, state["plan"], _target_currency(state),
                                   state.get("total_available", 0), skill_map=state.get("skill_map", {}))
    stats["batches"] = len(state.get("batch_results", []))
    return {"stats": stats, "warnings": warnings}


def _target_currency(state: ScoutState) -> str:
    local = analysis.COUNTRY_CURRENCY.get(state["plan"]["country_code"], "USD")
    wanted = (state.get("assessment") or {}).get("currency") or local
    wanted = str(wanted).upper()
    return wanted if wanted in analysis.FX_PER_USD else local
