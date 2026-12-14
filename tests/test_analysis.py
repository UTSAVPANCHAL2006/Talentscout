from scout.analysis import metrics
from scout.tools.adzuna import dedupe


def test_confidence_thresholds():
    assert [metrics.evidence_confidence(n) for n in (0, 9, 10, 29, 30)] == ["Low", "Low", "Medium", "Medium", "High"]
    assert metrics.cap_confidence("High", 12) == "Medium"   # cannot overstate
    assert metrics.cap_confidence("Low", 100) == "Low"      # may understate


def test_pay_uses_stated_period_then_adzuna_annual():
    no_text = {"stated_pay_period": "none"}
    # text states the pay: the employer's period is used, not guessed
    hourly = {"stated_pay_min": 40, "stated_pay_max": 60, "stated_pay_period": "hour"}
    assert metrics.annual_pay({}, hourly, "USD") == (50 * 2080, "stated")
    lpa = {"stated_pay_min": 1_200_000, "stated_pay_max": 1_800_000, "stated_pay_period": "year"}
    assert metrics.annual_pay({}, lpa, "INR") == (1_500_000, "stated")
    # otherwise Adzuna's (annual) fields; predicted ones are labelled as estimates
    assert metrics.annual_pay({"salary_min": 800_000, "salary_max": None}, no_text, "INR") == (800_000, "adzuna")
    est = {"salary_min": 900_000, "salary_max": 1_100_000, "salary_is_predicted": True}
    assert metrics.annual_pay(est, no_text, "INR") == (1_000_000, "estimate")
    assert metrics.annual_pay({}, no_text, "USD") == (None, "none")
    assert metrics.annual_pay({"salary_min": 9e9}, no_text, "USD")[1] == "implausible"


def test_only_exact_and_synonym_count_as_relevant():
    assert metrics.is_relevant({"match": "exact"}) and metrics.is_relevant({"match": "synonym"})
    assert not metrics.is_relevant({"match": "adjacent"}) and not metrics.is_relevant({"match": "unanalysed"})


def test_dedupe_by_id_and_fingerprint():
    a = {"id": "1", "title": "Data Analyst", "company": "Acme", "location": "Pune, MH"}
    b = {"id": "2", "title": "data analyst", "company": "ACME", "location": "Pune"}
    c = {"id": "1", "title": "x", "company": "y", "location": "z"}
    kept, dropped = dedupe([a, b, c])
    assert kept == [a] and dropped == 2


def test_skills_counted_once_per_posting():
    plan = {"country_code": "in", "title_variants": ["Data Analyst"]}
    postings = [{"id": "p1", "title": "Data Analyst", "company": "A", "created": None,
                 "salary_min": None, "salary_max": None}]
    signals = {"p1": {"match": "exact", "skills": ["SQL", "sql", "Postgres", "PostgreSQL"]}}
    taxonomy = {"sql": "SQL", "postgres": "PostgreSQL", "postgresql": "PostgreSQL"}  # from the LLM step
    stats = metrics.compute_stats(postings, signals, plan, "INR", 10, skill_map=taxonomy)
    counts = {s["skill"]: s["postings"] for s in stats["top_skills"]}
    assert counts == {"SQL": 1, "PostgreSQL": 1}


def test_numeric_grounding_flags_invented_figures():
    stats = {"relevant_postings": 38, "salary": {"median": 1450000.0, "disclosure_share": 0.079}}
    allowed = metrics.allowed_numbers(stats)
    ok = "There are 38 postings; median pay is INR 1,450,000 and 8% disclose pay (top 5 employers)."
    assert metrics.ungrounded(ok, allowed) == []
    assert metrics.ungrounded("Pay averages INR 2,000,000 across 41 postings.", allowed) == [2_000_000, 41]


def test_employer_spellings_are_merged():
    from scout.analysis.metrics import employer_key
    assert employer_key("Oracle Corporation") == employer_key("ORACLE, Inc.") == "oracle"
    assert employer_key("Co") == "co"  # never strip a name down to nothing
    assert employer_key("Bank of America") == "bank of america"


def test_currency_counts_as_asked_only_when_the_user_wrote_it():
    from scout.analysis.metrics import currency_mentioned as m
    assert m("USD", ["Data Scientist, Hyderabad, salaries in USD"]) and m("EUR", ["pay in euros please"])
    assert m("GBP", ["budget around £50k"])
    assert not m("CAD", ["Accountant, Toronto"])          # inferred from the city: not asked
    assert not m("EUR", ["Chef, Paris"]) and not m(None, ["x"])
    assert not m("ZAR", ["Strand Street, Cape Town"])     # whole words only


def test_rule_based_draft_works_with_fewer_than_three_skills():
    # regression: the writer model failed (quota) and only 2 skills existed -> crashed before
    from scout.analysis import metrics
    from scout.agent.nodes.brief import simple_draft
    plan = {"title_variants": ["Teacher"], "location": "Auckland", "country_code": "nz"}
    stats = metrics.compute_stats([], {}, plan, "NZD", 0)
    stats["top_skills"] = [{"skill": "CELTA", "postings": 3}, {"skill": "TESOL", "postings": 2}]
    draft = simple_draft(stats, "Teacher")
    assert draft.lead_skills == ["CELTA", "TESOL"] and len(draft.insights) == 3
