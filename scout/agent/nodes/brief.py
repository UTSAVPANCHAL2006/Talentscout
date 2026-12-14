"""Last step: write the brief. The model writes the words; code checks every number."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.store.base import BaseStore

from scout.agent import prompts
from scout.agent.memory import save_preferences
from scout.agent.nodes.statistics import pick_currency
from scout.agent.schemas import (QA, BriefDraft, HiringOutlook, Insight, MarketBrief, Recommendations,
                       RunNotes, SalaryBand, SUPPORTED_COUNTRIES)
from scout.agent.state import ScoutState
from scout.analysis import metrics
from scout.analysis.markdown import render_markdown
from scout.llm.client import LLMError, model_label, structured_call


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def unique(items: list) -> list:
    """Drop repeats but keep the order."""
    return list(dict.fromkeys(items))


def clarifications_as_qa(state: ScoutState) -> list[QA]:
    return [QA(question=c["question"], answer=c["answer"]) for c in state.get("clarifications", [])]


def pick_evidence(state: ScoutState, limit: int = 40) -> list[dict]:
    """A few relevant postings the writer can quote as examples."""
    relevant_ids = set()
    for batch in state.get("batch_results", []):
        for signal in batch["signals"]:
            if metrics.is_relevant(signal):
                relevant_ids.add(signal["id"])

    examples = []
    for posting in state.get("postings", []):
        if posting["id"] not in relevant_ids:
            continue
        examples.append({"id": posting["id"], "title": posting["title"], "company": posting["company"],
                         "location": posting["location"], "salary_min": posting.get("salary_min"),
                         "salary_max": posting.get("salary_max"),
                         "salary_is_estimate": posting.get("salary_is_predicted")})
        if len(examples) == limit:
            break
    return examples


def simple_draft(stats: dict, role: str) -> BriefDraft:
    """A plain brief built from the stats alone. Used when the writer model fails."""
    n = stats["relevant_postings"]
    skills = [s["skill"] for s in stats["top_skills"][:5]]  # can be fewer than 3; we never pad it
    salary = stats["salary"]
    pay = salary.get("disclosed") or salary.get("adzuna_estimated")
    pay_count = pay["count"] if pay else 0

    if pay:
        pay_text = f"Median annual pay {pay['median']:,.0f} {salary['currency']} (n={pay['count']})."
    else:
        pay_text = "Too few postings disclose pay to estimate a range."
    if skills:
        skills_text = f"Most requested skills: {', '.join(skills)}."
    else:
        skills_text = "Too few snippets list skills to rank them."
    recent = stats["recency"]["posted_last_7_days"]

    insights = [
        Insight(dimension="demand", finding=f"{n} relevant postings found; {recent} were posted in the last 7 days.",
                confidence=metrics.evidence_confidence(n), postings_behind_it=n),
        Insight(dimension="compensation", finding=pay_text,
                confidence=metrics.evidence_confidence(pay_count), postings_behind_it=pay_count),
        Insight(dimension="skills", finding=skills_text,
                confidence=metrics.evidence_confidence(n), postings_behind_it=n),
    ]

    if n >= 50:
        outlook = "Competitive"
    elif n < 10:
        outlook = "Hard to fill"
    else:
        outlook = "Favourable"

    return BriefDraft(
        summary=f"Automatic summary (writer model unavailable): {n} relevant {role} postings analysed.",
        insights=insights, suggested_job_title=role, lead_skills=skills,
        salary_band_comment="Band is the middle 50% of observed pay." if pay else "No reliable pay data.",
        hiring_outlook=HiringOutlook(rating=outlook, reason=f"Rule-based on {n} relevant postings."))


def find_made_up_numbers(draft: BriefDraft, allowed: set[float]) -> list[float]:
    """Numbers in the draft's text that are not in our computed stats."""
    texts = [draft.summary, draft.salary_band_comment, draft.hiring_outlook.reason]
    texts += [insight.finding for insight in draft.insights]
    bad = []
    for text in texts:
        bad += metrics.ungrounded(text, allowed)
    return bad


def remove_made_up_numbers(draft: BriefDraft, allowed: set[float], stats: dict, role: str) -> tuple[BriefDraft, int]:
    """Used if the model still invents numbers after we asked it to fix them: drop those
    insights, and replace any other such text with the plain version from simple_draft()."""
    safe = simple_draft(stats, role)
    removed = 0

    good_insights = [i for i in draft.insights if not metrics.ungrounded(i.finding, allowed)]
    removed += len(draft.insights) - len(good_insights)
    draft.insights = good_insights or safe.insights

    if metrics.ungrounded(draft.summary, allowed):
        draft.summary = safe.summary
        removed += 1
    if metrics.ungrounded(draft.salary_band_comment, allowed):
        draft.salary_band_comment = safe.salary_band_comment
        removed += 1
    if metrics.ungrounded(draft.hiring_outlook.reason, allowed):
        draft.hiring_outlook.reason = safe.hiring_outlook.reason
        removed += 1
    return draft, removed


def brief_without_search(state: ScoutState) -> dict:
    """The run stopped before any search: the model was down, or we never got a role or a
    location we can search. Say so plainly and publish no market numbers."""
    a = state["assessment"]
    request = state["request_text"]
    role_known = a.get("role_known", True)
    location_known = a.get("location_known", True)

    if a.get("stop_reason") == "llm_unavailable":
        summary = ("The language model was unavailable (rate limit, quota or outage), so the request could not be "
                   "read and no postings were searched. Nothing here describes the market - please rerun shortly.")
    elif not role_known or not location_known:
        missing = "job role" if not role_known else "location"
        summary = (f"The request '{request}' and the answers did not name a {missing} to research, so no postings "
                   "were searched rather than guessing one. Please rerun with e.g. 'Data Analyst, Bangalore'.")
    else:
        countries = ", ".join(SUPPORTED_COUNTRIES.values())
        summary = (f"No location the jobs API covers could be agreed for '{request}', so no postings were "
                   f"searched. Supported countries: {countries}.")

    role = (a.get("role") if role_known else "") or request
    plan = {"title_variants": [role], "location": None, "country_code": a.get("country_code") or "us"}
    stats = metrics.compute_stats([], {}, plan, "USD", 0)

    brief = MarketBrief(
        role=role, location=a.get("location") or "(not set)", generated_at=now_iso(), summary=summary,
        insights=[Insight(dimension="other", finding="No postings were searched, so there are no findings.",
                          confidence="Low", postings_behind_it=0)],
        recommendations=Recommendations(suggested_job_title=role, salary_band=None,
                                        salary_band_comment="No pay data.", lead_skills=[]),
        hiring_outlook=HiringOutlook(rating="Hard to fill", reason="Placeholder only: no data was collected."),
        market_stats=stats,
        run_notes=RunNotes(
            clarifications=clarifications_as_qa(state), search_plan={}, search_rounds=0, tool_calls=0,
            postings_fetched=0, postings_analysed=0, relevant_postings=0,
            assumptions=unique(state.get("assumptions", [])), warnings=unique(state.get("warnings", [])),
            llm_model=model_label()),
    )
    data = brief.model_dump(mode="json")
    return {"brief": data, "brief_markdown": render_markdown(data), "stats": stats}


def no_postings_draft(state: ScoutState, stats: dict, role: str, location: str, warnings: list[str]) -> BriefDraft:
    """Nothing relevant was found. Tell apart 'a service failed' from 'the role is rare here'."""
    api_failed = any("Every jobs API call failed" in w for w in warnings)
    model_failed = bool(state.get("postings")) and stats["postings_analysed"] == 0

    if api_failed:
        reason = "The jobs API was failing, so this says nothing about the market."
    elif model_failed:
        reason = (f"{len(state['postings'])} postings were fetched but the language model could not classify "
                  "them, so this says nothing about the market - rerun later.")
    else:
        reason = "The role appears to be very rarely advertised here."

    if api_failed or model_failed:
        outlook_reason = "No data: a service was unavailable - rating is a placeholder, rerun later."
    else:
        outlook_reason = "Almost no employers advertise this role here, so expect a niche, slow search."

    only_insight = Insight(dimension="demand", finding="0 relevant postings were found after broadening the search.",
                           confidence="Low", postings_behind_it=0)
    # BriefDraft asks for at least 3 insights and 3 skills, so build it full and trim afterwards.
    draft = BriefDraft(summary=f"No relevant {role} postings could be confirmed for {location}. {reason}",
                       insights=[only_insight] * 3, suggested_job_title=role, lead_skills=["(no data)"] * 3,
                       salary_band_comment="No pay data.",
                       hiring_outlook=HiringOutlook(rating="Hard to fill", reason=outlook_reason))
    draft.insights = [only_insight]
    return draft


def written_draft(state: ScoutState, stats: dict, role: str, location: str, warnings: list[str]) -> BriefDraft:
    """Ask the writer model for the brief, then make sure every number in it is one we computed."""
    payload = {"role": role, "location": location, "request": state["request_text"],
               "clarifications": state.get("clarifications", []), "stats": stats,
               "display": metrics.display_strings(stats),
               "salary_band": metrics.salary_band_from_stats(stats),  # the band the brief will publish
               "example_postings": pick_evidence(state)}
    messages = [SystemMessage(prompts.BRIEF), HumanMessage(json.dumps(payload, ensure_ascii=False))]
    allowed = metrics.allowed_numbers(stats)

    try:
        draft = structured_call(BriefDraft, messages)
        bad = find_made_up_numbers(draft, allowed)
        if bad:
            # One chance to fix it: tell the model exactly which numbers are not in the stats.
            messages.append(HumanMessage(
                f"These numbers in your brief are not in the stats: {sorted(set(bad))}. Rewrite the brief "
                "using only figures from `stats` or `display`."))
            draft = structured_call(BriefDraft, messages)
            draft, removed = remove_made_up_numbers(draft, allowed, stats, role)
            if removed:
                warnings.append(f"Removed {removed} sentence(s) whose numbers were not in the computed stats.")
    except LLMError as exc:
        warnings.append(f"Brief writer failed ({exc}); used a rule-based brief.")
        draft = simple_draft(stats, role)
    return draft


def check_insights(draft: BriefDraft, state: ScoutState, relevant: int) -> None:
    """The model can't claim more evidence than we have."""
    known_ids = {p["id"] for p in state.get("postings", [])}
    for insight in draft.insights:
        insight.postings_behind_it = min(insight.postings_behind_it, relevant)
        insight.confidence = metrics.cap_confidence(insight.confidence, insight.postings_behind_it)
        insight.evidence_posting_ids = [i for i in insight.evidence_posting_ids if i in known_ids]


def pick_lead_skills(draft: BriefDraft, stats: dict) -> list[str]:
    """Keep only skills that really are top skills (case doesn't matter). Never invented ones."""
    top = {}
    for s in stats["top_skills"]:
        if s["postings"] >= 2:
            top[metrics.skill_key(s["skill"])] = s["skill"]

    lead = []
    for skill in draft.lead_skills:
        key = metrics.skill_key(skill)
        if key in top and top[key] not in lead:
            lead.append(top[key])
    return lead or list(top.values())[:5]


def write_brief(state: ScoutState, *, store: BaseStore) -> dict:
    if "plan" not in state:  # stopped before planning (see route_after_intake)
        return brief_without_search(state)

    plan, a = state["plan"], state["assessment"]
    # Use the user's own words for the role: "Nurse", not the local search title "Verpleegkundige".
    role = a.get("role") or plan["title_variants"][0]
    country = SUPPORTED_COUNTRIES.get(plan["country_code"], plan["country_code"])
    location = a.get("location") or plan.get("location") or country
    if state.get("search_round", 0) >= 2 and a.get("location") and not plan.get("location"):
        location = f"{location} (search broadened to all of {country})"

    stats = state.get("stats")
    if not stats:
        stats = metrics.compute_stats([], {}, plan, pick_currency(state), state.get("total_available", 0))
    warnings = list(state.get("warnings", []))
    relevant = stats["relevant_postings"]

    if relevant == 0:
        draft = no_postings_draft(state, stats, role, location, warnings)
    else:
        draft = written_draft(state, stats, role, location, warnings)

    check_insights(draft, state, relevant)
    lead_skills = pick_lead_skills(draft, stats)
    band = metrics.salary_band_from_stats(stats)
    if band is None:
        # Fixed wording, so this advice never depends on how the model phrased it.
        draft.salary_band_comment = (
            f"No band: only {stats['salary']['disclosed_count']} of {relevant} postings disclose pay, "
            f"fewer than the {metrics.MIN_PAY_SAMPLE} needed for a reliable range. "
            "Use your internal bands or a salary survey for this role and location.")

    brief = MarketBrief(
        role=role, location=str(location), generated_at=now_iso(),
        summary=draft.summary, insights=draft.insights,
        recommendations=Recommendations(suggested_job_title=draft.suggested_job_title,
                                        salary_band=SalaryBand(**band) if band else None,
                                        salary_band_comment=draft.salary_band_comment, lead_skills=lead_skills),
        hiring_outlook=draft.hiring_outlook, market_stats=stats,
        run_notes=RunNotes(
            clarifications=clarifications_as_qa(state), search_plan=plan,
            search_rounds=state.get("search_round", 0) + 1, tool_calls=state.get("tool_calls", 0),
            postings_fetched=len(state.get("postings", [])), postings_analysed=stats["postings_analysed"],
            relevant_postings=relevant, assumptions=unique(state.get("assumptions", [])),
            warnings=unique(warnings), llm_model=model_label()),
    )

    # Remember the currency only if the user picked it (form or request text). A default taken
    # from the country would otherwise force INR onto the next US run.
    chosen = (state.get("request_options") or {}).get("currency") or a.get("currency_requested")
    if chosen:
        save_preferences(store, state.get("user_id", "default"), {"currency": str(chosen).upper()})

    data = brief.model_dump(mode="json")
    return {"brief": data, "brief_markdown": render_markdown(data)}
