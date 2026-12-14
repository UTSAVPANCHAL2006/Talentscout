"""MarketBrief (JSON form) -> readable Markdown."""

from __future__ import annotations

CONFIDENCE_BADGE = {"High": "🟢 High", "Medium": "🟡 Medium", "Low": "⚪ Low"}
OUTLOOK_BADGE = {"Favourable": "🟢 Favourable", "Competitive": "🟠 Competitive", "Hard to fill": "🔴 Hard to fill"}


def format_money(x: float | None, ccy: str) -> str:
    return "n/a" if x is None else f"{ccy} {x:,.0f}"


def render_markdown(b: dict) -> str:
    st, rec, notes = b["market_stats"], b["recommendations"], b["run_notes"]
    sal = st["salary"]
    out = [f"# Talent Market Brief: {b['role']} · {b['location']}", "",
           f"_Generated {b['generated_at']} from {notes['relevant_postings']} relevant postings "
           f"({notes['postings_fetched']} fetched) · model {notes['llm_model']}_", "",
           "## Summary", "", b["summary"], "",
           f"## Hiring outlook: {OUTLOOK_BADGE.get(b['hiring_outlook']['rating'], b['hiring_outlook']['rating'])}", "",
           b["hiring_outlook"]["reason"], "", "## Insights", "",
           "| Confidence | Area | Finding | Postings |", "|---|---|---|---|"]
    for i in b["insights"]:
        out.append(f"| {CONFIDENCE_BADGE[i['confidence']]} | {i['dimension']} | {i['finding']} | {i['postings_behind_it']} |")

    out += ["", "## Recommendations", "", f"- **Job title:** {rec['suggested_job_title']}"]
    band = rec.get("salary_band")
    if band:
        out.append(f"- **Salary band:** {format_money(band['low'], band['currency'])} – "
                   f"{format_money(band['high'], band['currency'])} per year ({band['basis']})")
    else:
        out.append("- **Salary band:** not enough pay data")
    out += [f"  - {rec['salary_band_comment']}",
            f"- **Lead the job description with:** {', '.join(rec['lead_skills'])}", ""]

    out += ["## Market data", "", "**Demand**", "",
            f"- Relevant postings analysed: {st['relevant_postings']} (filtered out as off-target: {st['filtered_as_irrelevant']})",
            f"- Adzuna's market size (largest single title search): {st['total_available_in_market']:,} ads "
            "(the fetched set adds other title variants)",
            f"- Posted in last 7 days: {st['recency']['posted_last_7_days']} · last 30 days: "
            f"{st['recency']['posted_last_30_days']} · median age: {st['recency']['median_age_days']} days",
            f"- Distinct employers: {st['distinct_employers']} · top-5 share: {st['top5_employer_share']:.0%}", ""]
    if st["top_employers"]:
        out += ["| Top employers | Postings |", "|---|---|"]
        out += [f"| {e['name']} | {e['postings']} |" for e in st["top_employers"][:8]]
        out.append("")

    out += ["**Compensation** (annualised, " + sal["currency"] + ")", "",
            f"- Postings disclosing pay: {sal['disclosed_count']} ({sal['disclosure_share']:.0%})"]
    for key, label in (("disclosed", "Employer-disclosed"), ("adzuna_estimated", "Adzuna estimates")):
        d = sal.get(key)
        if d:
            out.append(f"- {label}: median {format_money(d['median'], sal['currency'])}, middle 50% "
                       f"{format_money(d['p25'], sal['currency'])} – {format_money(d['p75'], sal['currency'])} (n={d['count']})")
    if sal.get("converted_with_static_fx"):
        out.append(f"- Converted from {sal['source_currency']} with static approximate FX rates.")
    if sal.get("periods_detected"):
        out.append(f"- Pay periods detected and annualised: {sal['periods_detected']}; outliers excluded: {sal['outliers_excluded']}")
    out.append("")

    if st["top_skills"]:
        out += [f"**Skills** (counted once per posting; share of the {st['postings_listing_skills']} postings "
                "whose snippet lists any skill)", "", "| Skill | Postings | Share |", "|---|---|---|"]
        out += [f"| {s['skill']} | {s['postings']} | {s['share_of_skill_postings']:.0%} |"
                for s in st["top_skills"][:12]]
        out.append("")

    out += ["## Run notes", ""]
    if notes["clarifications"]:
        out.append("**Questions asked**")
        out += [f"- Q: {c['question']}\n  - A: {c['answer']}" for c in notes["clarifications"]]
    else:
        out.append("- No clarifying questions were needed.")
    p = notes["search_plan"]
    if p:
        out += ["", f"- Search plan: titles {p['title_variants']}, location `{p.get('location') or 'whole country'}` "
                f"({p['country_code']}), last {p['max_days_old']} days, target {p['target_postings']}"]
        if p.get("does_not_count"):
            out.append(f"- Relevance rubric: counts as {', '.join(p['counts_as'])}; "
                       f"filtered out {', '.join(p['does_not_count'])}")
    else:
        out += ["", "- No search was run."]
    out += [f"- Search rounds: {notes['search_rounds']} · tool calls: {notes['tool_calls']} · "
            f"postings fetched: {notes['postings_fetched']} · analysed: {notes['postings_analysed']}",
            f"- Confidence rule: {st['confidence_rule']}"]
    if notes["assumptions"]:
        out += ["", "**Assumptions**"] + [f"- {x}" for x in notes["assumptions"]]
    if notes["warnings"]:
        out += ["", "**Warnings**"] + [f"- {x}" for x in notes["warnings"]]
    return "\n".join(out) + "\n"
