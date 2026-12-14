"""Stage 6 - write the brief: LLM wording, then guardrails that keep every number grounded."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.store.base import BaseStore

from .. import analysis, prompts
from ..llm import LLMError, model_label, structured_call
from ..memory import save_preferences
from ..render import render_markdown
from ..schemas import (QA, BriefDraft, HiringOutlook, Insight, MarketBrief, Recommendations,
                       RunNotes, SalaryBand, SUPPORTED_COUNTRIES)
from ..state import ScoutState
from .statistics import _target_currency


# ====================================================================== 8. write the brief
def _evidence(state: ScoutState, limit: int = 40) -> list[dict]:
    sig_ids = {s["id"] for br in state.get("batch_results", []) for s in br["signals"] if analysis.is_relevant(s)}
    rows = [p for p in state.get("postings", []) if p["id"] in sig_ids][:limit]
    return [{"id": p["id"], "title": p["title"], "company": p["company"], "location": p["location"],
             "salary_min": p.get("salary_min"), "salary_max": p.get("salary_max"),
             "salary_is_estimate": p.get("salary_is_predicted")} for p in rows]


def _fallback_draft(stats: dict, role: str) -> BriefDraft:
    n = stats["relevant_postings"]
    skills = [s["skill"] for s in stats["top_skills"][:5]]  # may be fewer than 3: never padded
    sal = stats["salary"]
    dist = sal.get("disclosed") or sal.get("adzuna_estimated")
    insights = [
        Insight(dimension="demand", finding=f"{n} relevant postings found; "
                f"{stats['recency']['posted_last_7_days']} were posted in the last 7 days.",
                confidence=analysis.evidence_confidence(n), postings_behind_it=n),
        Insight(dimension="compensation",
                finding=(f"Median annual pay {dist['median']:,.0f} {sal['currency']} (n={dist['count']})."
                         if dist else "Too few postings disclose pay to estimate a range."),
                confidence=analysis.evidence_confidence(dist["count"] if dist else 0),
                postings_behind_it=dist["count"] if dist else 0),
        Insight(dimension="skills", finding=(f"Most requested skills: {', '.join(skills)}." if skills
                                             else "Too few snippets list skills to rank them."),
                confidence=analysis.evidence_confidence(n), postings_behind_it=n),
    ]
    outlook = "Competitive" if n >= 50 else ("Hard to fill" if n < 10 else "Favourable")
    return BriefDraft(summary=f"Automatic summary (writer model unavailable): {n} relevant {role} postings analysed.",
                      insights=insights, suggested_job_title=role, lead_skills=skills[:5],
                      salary_band_comment="Band is the middle 50% of observed pay." if dist else "No reliable pay data.",
                      hiring_outlook=HiringOutlook(rating=outlook, reason=f"Rule-based on {n} relevant postings."))


def _ungrounded_numbers(draft: BriefDraft, allowed: set[float]) -> list[float]:
    texts = [draft.summary, draft.salary_band_comment, draft.hiring_outlook.reason,
             *(i.finding for i in draft.insights)]
    return [n for t in texts for n in analysis.ungrounded(t, allowed)]


def _drop_ungrounded(draft: BriefDraft, allowed: set[float], stats: dict, role: str) -> tuple[BriefDraft, int]:
    """Last line of defence after the repair round: remove insights that still cite figures
    that are not in the stats, and swap any other such text for the rule-based version."""
    keep = [i for i in draft.insights if not analysis.ungrounded(i.finding, allowed)]
    dropped = len(draft.insights) - len(keep)
    safe = _fallback_draft(stats, role)
    draft.insights = keep or safe.insights
    for field_name in ("summary", "salary_band_comment"):
        if analysis.ungrounded(getattr(draft, field_name), allowed):
            setattr(draft, field_name, getattr(safe, field_name))
            dropped += 1
    if analysis.ungrounded(draft.hiring_outlook.reason, allowed):
        draft.hiring_outlook.reason = safe.hiring_outlook.reason
        dropped += 1
    return draft, dropped


def _no_search_brief(state: ScoutState) -> dict:
    """The run stopped before searching (model unavailable, or no supported location after the
    clarifying rounds). Say so plainly; publish no market figures."""
    a = state["assessment"]
    llm_down = a.get("stop_reason") == "llm_unavailable"
    role = (a.get("role") if a.get("role_known", True) else "") or state["request_text"]
    summary = ("The language model was unavailable (rate limit, quota or outage), so the request could not be "
               "read and no postings were searched. Nothing here describes the market - please rerun shortly."
               if llm_down else
               f"The request '{state['request_text']}' and the answers did not name a "
               + ("job role" if not a.get("role_known", True) else "location")
               + " to research, so no postings were searched rather than guessing one. Please rerun with e.g. "
               "'Data Analyst, Bangalore'."
               if not a.get("role_known", True) or not a.get("location_known", True) else
               f"No location the jobs API covers could be agreed for '{state['request_text']}', so no postings were "
               "searched. Supported countries: " + ", ".join(SUPPORTED_COUNTRIES.values()) + ".")
    plan = {"title_variants": [role], "location": None, "country_code": a.get("country_code") or "us"}
    stats = analysis.compute_stats([], {}, plan, "USD", 0)
    brief = MarketBrief(
        role=role, location=a.get("location") or "(not set)",
        generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"), summary=summary,
        insights=[Insight(dimension="other", finding="No postings were searched, so there are no findings.",
                          confidence="Low", postings_behind_it=0)],
        recommendations=Recommendations(suggested_job_title=role, salary_band=None,
                                        salary_band_comment="No pay data.", lead_skills=[]),
        hiring_outlook=HiringOutlook(rating="Hard to fill", reason="Placeholder only: no data was collected."),
        market_stats=stats,
        run_notes=RunNotes(
            clarifications=[QA(question=c["question"], answer=c["answer"]) for c in state.get("clarifications", [])],
            search_plan={}, search_rounds=0, tool_calls=0, postings_fetched=0, postings_analysed=0,
            relevant_postings=0, assumptions=list(dict.fromkeys(state.get("assumptions", []))),
            warnings=list(dict.fromkeys(state.get("warnings", []))), llm_model=model_label()),
    )
    data = brief.model_dump(mode="json")
    return {"brief": data, "brief_markdown": render_markdown(data), "stats": stats}


def write_brief(state: ScoutState, *, store: BaseStore) -> dict:
    if "plan" not in state:  # stopped before planning: see route_after_intake
        return _no_search_brief(state)
    plan, a = state["plan"], state["assessment"]
    # the brief speaks the user's language: "Nurse", not the local search title "Verpleegkundige"
    role = a.get("role") or plan["title_variants"][0]
    country = SUPPORTED_COUNTRIES.get(plan["country_code"], plan["country_code"])
    location = a.get("location") or plan.get("location") or country
    if state.get("search_round", 0) >= 2 and a.get("location") and not plan.get("location"):
        location = f"{location} (search broadened to all of {country})"
    stats = state.get("stats") or analysis.compute_stats([], {}, plan, _target_currency(state),
                                                         state.get("total_available", 0))
    warnings = list(state.get("warnings", []))
    n = stats["relevant_postings"]

    if n == 0:
        api_failed = any("Every jobs API call failed" in w for w in warnings)
        model_failed = bool(state.get("postings")) and stats["postings_analysed"] == 0
        draft = BriefDraft(
            summary=(f"No relevant {role} postings could be confirmed for {location}. "
                     + ("The jobs API was failing, so this says nothing about the market." if api_failed else
                        f"{len(state['postings'])} postings were fetched but the language model could not classify "
                        "them, so this says nothing about the market - rerun later." if model_failed else
                        "The role appears to be very rarely advertised here.")),
            insights=[Insight(dimension="demand", finding="0 relevant postings were found after broadening the search.",
                              confidence="Low", postings_behind_it=0)] * 3,  # schema needs 3; trimmed below
            suggested_job_title=role, lead_skills=["(no data)"] * 3,
            salary_band_comment="No pay data.",
            hiring_outlook=HiringOutlook(rating="Hard to fill", reason=(
                "No data: a service was unavailable - rating is a placeholder, rerun later."
                if api_failed or model_failed else
                "Almost no employers advertise this role here, so expect a niche, slow search.")))
        draft.insights = draft.insights[:1]
    else:
        payload = {"role": role, "location": location, "request": state["request_text"],
                   "clarifications": state.get("clarifications", []), "stats": stats,
                   "display": analysis.display_strings(stats),
                   "salary_band": analysis.salary_band_from_stats(stats),  # what the brief will publish
                   "example_postings": _evidence(state)}
        messages = [SystemMessage(prompts.BRIEF), HumanMessage(json.dumps(payload, ensure_ascii=False))]
        allowed = analysis.allowed_numbers(stats)
        try:
            draft = structured_call(BriefDraft, messages)
            bad = _ungrounded_numbers(draft, allowed)
            if bad:  # one repair round: show the model exactly which figures are not in the stats
                messages.append(HumanMessage(
                    f"These numbers in your brief are not in the stats: {sorted(set(bad))}. Rewrite the brief "
                    "using only figures from `stats` or `display`."))
                draft = structured_call(BriefDraft, messages)
                draft, dropped = _drop_ungrounded(draft, allowed, stats, role)
                if dropped:
                    warnings.append(f"Removed {dropped} sentence(s) whose numbers were not in the computed stats.")
        except LLMError as exc:
            warnings.append(f"Brief writer failed ({exc}); used a rule-based brief.")
            draft = _fallback_draft(stats, role)

    # ---- guardrails: the model cannot overstate evidence
    known_ids = {p["id"] for p in state.get("postings", [])}
    for ins in draft.insights:
        ins.postings_behind_it = min(ins.postings_behind_it, n)
        ins.confidence = analysis.cap_confidence(ins.confidence, ins.postings_behind_it)
        ins.evidence_posting_ids = [i for i in ins.evidence_posting_ids if i in known_ids]
    # lead skills must be real top skills (matched case-insensitively), never invented ones
    top = {analysis.skill_key(s["skill"]): s["skill"] for s in stats["top_skills"] if s["postings"] >= 2}
    lead = list(dict.fromkeys(top[k] for k in map(analysis.skill_key, draft.lead_skills) if k in top))
    lead = lead or list(top.values())[:5]
    band = analysis.salary_band_from_stats(stats)
    if band is None:  # fixed wording: the advice must not depend on the model's phrasing
        sal = stats["salary"]
        draft.salary_band_comment = (
            f"No band: only {sal['disclosed_count']} of "
            f"{stats['relevant_postings']} postings disclose pay, fewer than the {analysis.MIN_PAY_SAMPLE} needed "
            "for a reliable range. Use your internal bands or a salary survey for this role and location.")

    brief = MarketBrief(
        role=role, location=str(location),
        generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        summary=draft.summary, insights=draft.insights,
        recommendations=Recommendations(suggested_job_title=draft.suggested_job_title,
                                        salary_band=SalaryBand(**band) if band else None,
                                        salary_band_comment=draft.salary_band_comment, lead_skills=lead),
        hiring_outlook=draft.hiring_outlook, market_stats=stats,
        run_notes=RunNotes(
            clarifications=[QA(question=c["question"], answer=c["answer"]) for c in state.get("clarifications", [])],
            search_plan=plan, search_rounds=state.get("search_round", 0) + 1,
            tool_calls=state.get("tool_calls", 0), postings_fetched=len(state.get("postings", [])),
            postings_analysed=stats["postings_analysed"], relevant_postings=n,
            assumptions=list(dict.fromkeys(state.get("assumptions", []))),
            warnings=list(dict.fromkeys(warnings)), llm_model=model_label()),
    )
    # Remember only what the user chose themselves (form field or words in the request), never a
    # default derived from the country - otherwise an India run would force INR on a US run.
    chosen = (state.get("request_options") or {}).get("currency") or a.get("currency_requested")
    if chosen:
        save_preferences(store, state.get("user_id", "default"), {"currency": str(chosen).upper()})
    data = brief.model_dump(mode="json")
    return {"brief": data, "brief_markdown": render_markdown(data)}
