"""End-to-end graph tests with the offline fakes from conftest.py."""

from langgraph.store.memory import InMemoryStore

from scout.agent import runner
from scout.agent.graph import build_graph


def run_to_pause(app, config, payload):
    list(runner.step(app, config, payload))
    return runner.pending_interrupt(app, config)


def test_clear_request_goes_straight_through(fake_llm, fake_adzuna):
    app, cfg = build_graph(), runner.new_thread()
    pause = run_to_pause(app, cfg, runner.start_payload("Data Analyst, Bangalore", {}, "u1", False))
    assert pause is None  # no clarifying pause
    state = app.get_state(cfg).values
    brief = state["brief"]
    assert brief["run_notes"]["clarifications"] == []
    assert brief["hiring_outlook"]["rating"] == "Competitive"
    assert state["stats"]["relevant_postings"] > 0
    # guardrails: counts clamped, fake ids dropped, unknown skills removed, postgres merged
    n = state["stats"]["relevant_postings"]
    assert all(i["postings_behind_it"] <= n for i in brief["insights"])
    assert all("made-up-id" not in i["evidence_posting_ids"] for i in brief["insights"])
    assert "Underwater Basket Weaving" not in brief["recommendations"]["lead_skills"]
    assert "PostgreSQL" in [s["skill"] for s in state["stats"]["top_skills"]]
    assert brief["recommendations"]["salary_band"]["currency"] == "INR"


def test_ambiguous_request_pauses_and_resumes(fake_llm, fake_adzuna):
    app, cfg = build_graph(), runner.new_thread()
    pause = run_to_pause(app, cfg, runner.start_payload("Engineer, Texas", {}, "u2", False))
    assert pause["type"] == "clarify" and len(pause["questions"]) == 2
    answers = {pause["questions"][0]: "Software", pause["questions"][1]: "Austin"}
    pause = run_to_pause(app, cfg, runner.resume(answers))
    assert pause is None
    brief = app.get_state(cfg).values["brief"]
    assert [c["answer"] for c in brief["run_notes"]["clarifications"]] == ["Software", "Austin"]
    assert brief["role"] == "Software Engineer"


def test_vague_answer_triggers_second_round(fake_llm, fake_adzuna):
    app, cfg = build_graph(), runner.new_thread()
    pause = run_to_pause(app, cfg, runner.start_payload("Engineer, Texas", {}, "u3", False))
    pause = run_to_pause(app, cfg, runner.resume({q: "not sure" for q in pause["questions"]}))
    assert pause["type"] == "clarify" and pause["round"] == 2
    pause = run_to_pause(app, cfg, runner.resume({pause["questions"][0]: "Software"}))
    assert pause is None


def test_plan_review_edit(fake_llm, fake_adzuna):
    app, cfg = build_graph(), runner.new_thread()
    pause = run_to_pause(app, cfg, runner.start_payload("Data Analyst, Bangalore", {}, "u4", True))
    assert pause["type"] == "plan_review"
    run_to_pause(app, cfg, runner.resume({"action": "edit", "plan": {"max_days_old": 14}}))
    assert all(c["max_days_old"] == 14 for c in fake_adzuna.calls)


def test_too_few_postings_broadens_at_most_twice(fake_llm, fake_adzuna):
    fake_adzuna.city_pool, fake_adzuna.country_pool = 3, 3
    app, cfg = build_graph(), runner.new_thread()
    run_to_pause(app, cfg, runner.start_payload("Data Analyst, Bangalore", {}, "u5", False))
    state = app.get_state(cfg).values
    assert state["search_round"] == 2
    assert {r["round"] for r in state["search_log"]} == {0, 1, 2}
    assert state["plan"]["location"] is None  # retry 2 went country-wide
    assert any("directional" in w for w in state["brief"]["run_notes"]["warnings"])


def test_many_postings_are_batched_in_parallel(fake_llm, fake_adzuna):
    fake_adzuna.city_pool = 200  # 2 variants x 4 pages... capped by pages=2 -> up to 200 per variant
    app, cfg = build_graph(), runner.new_thread()
    run_to_pause(app, cfg, runner.start_payload("Data Analyst, Bangalore", {}, "u6", False))
    state = app.get_state(cfg).values
    assert len(state["postings"]) > 100
    assert state["stats"]["batches"] == len(state["batch_results"]) >= 3


def test_api_down_does_not_crash(fake_llm, fake_adzuna):
    fake_adzuna.fail = True
    app, cfg = build_graph(), runner.new_thread()
    run_to_pause(app, cfg, runner.start_payload("Data Analyst, Bangalore", {}, "u7", False))
    brief = app.get_state(cfg).values["brief"]
    assert brief["run_notes"]["relevant_postings"] == 0
    assert "API" in brief["summary"]


def test_classifier_failure_is_reported_not_guessed(fake_llm, fake_adzuna):
    fake_llm.broken_batches = True
    app, cfg = build_graph(), runner.new_thread()
    run_to_pause(app, cfg, runner.start_payload("Data Analyst, Bangalore", {}, "u8", False))
    state = app.get_state(cfg).values
    # no keyword guessing: unclassified postings are excluded and the brief says why
    assert state["stats"]["relevant_postings"] == 0
    assert any("no verdict" in w for w in state["brief"]["run_notes"]["warnings"])
    assert "could not classify" in state["brief"]["summary"]


def test_relevance_comes_from_the_classifier(fake_llm, fake_adzuna):
    app, cfg = build_graph(), runner.new_thread()
    run_to_pause(app, cfg, runner.start_payload("Data Analyst, Bangalore", {}, "u9", False))
    stats = app.get_state(cfg).values["stats"]
    assert stats["filtered_as_irrelevant"] > 0          # the "- Chef" postings
    assert stats["relevant_postings"] + stats["filtered_as_irrelevant"] == stats["postings_analysed"]


def test_broadened_rounds_only_classify_new_postings(fake_llm, fake_adzuna):
    fake_adzuna.city_pool, fake_adzuna.country_pool = 3, 3
    app, cfg = build_graph(), runner.new_thread()
    run_to_pause(app, cfg, runner.start_payload("Data Analyst, Bangalore", {}, "u10", False))
    state = app.get_state(cfg).values
    ids = [s["id"] for br in state["batch_results"] for s in br["signals"]]
    assert len(ids) == len(set(ids))  # no posting was sent to the model twice


def test_currency_preference_is_remembered(fake_llm, fake_adzuna):
    store = InMemoryStore()
    app = build_graph(store=store)
    cfg = runner.new_thread()
    run_to_pause(app, cfg, runner.start_payload("Data Analyst, Bangalore", {"currency": "USD"}, "same-user", False))
    assert app.get_state(cfg).values["stats"]["salary"]["currency"] == "USD"
    cfg2 = runner.new_thread()  # new run, no currency given
    run_to_pause(app, cfg2, runner.start_payload("Data Analyst, Bangalore", {}, "same-user", False))
    assert app.get_state(cfg2).values["stats"]["salary"]["currency"] == "USD"


def test_country_default_currency_is_not_remembered(fake_llm, fake_adzuna):
    """An India run (INR by default) must not force INR on a later US run by the same user."""
    app = build_graph(store=InMemoryStore())
    cfg = runner.new_thread()
    run_to_pause(app, cfg, runner.start_payload("Data Analyst, Bangalore", {}, "traveller", False))
    assert app.get_state(cfg).values["stats"]["salary"]["currency"] == "INR"
    cfg2 = runner.new_thread()
    pause = run_to_pause(app, cfg2, runner.start_payload("Engineer, Texas", {}, "traveller", False))
    run_to_pause(app, cfg2, runner.resume({pause["questions"][0]: "Software", pause["questions"][1]: "Austin"}))
    assert app.get_state(cfg2).values["stats"]["salary"]["currency"] == "USD"


def test_llm_outage_gives_an_honest_brief_without_searching(fake_llm, fake_adzuna):
    fake_llm.down = True
    app, cfg = build_graph(), runner.new_thread()
    pause = run_to_pause(app, cfg, runner.start_payload("Data Analyst, Bangalore", {}, "u11", False))
    assert pause is None                      # no pointless questions
    brief = app.get_state(cfg).values["brief"]
    assert fake_adzuna.calls == []            # no guessed search
    assert "unavailable" in brief["summary"] and brief["run_notes"]["relevant_postings"] == 0


def test_unsupported_location_is_not_replaced_by_a_guess(fake_llm, fake_adzuna):
    app, cfg = build_graph(), runner.new_thread()
    pause = run_to_pause(app, cfg, runner.start_payload("Software Engineer, Tokyo", {}, "u12", False))
    assert pause["type"] == "clarify"
    pause = run_to_pause(app, cfg, runner.resume({q: "not sure" for q in pause["questions"]}))
    assert pause["type"] == "clarify"         # second, sharper round
    pause = run_to_pause(app, cfg, runner.resume({q: "not sure" for q in pause["questions"]}))
    assert pause is None and fake_adzuna.calls == []
    assert "No location the jobs API covers" in app.get_state(cfg).values["brief"]["summary"]


def test_nonsense_request_is_not_turned_into_a_guessed_market(fake_llm, fake_adzuna):
    app, cfg = build_graph(), runner.new_thread()
    pause = run_to_pause(app, cfg, runner.start_payload("asdfgh qwerty", {}, "u13", False))
    for _ in range(2):
        assert pause["type"] == "clarify"
        pause = run_to_pause(app, cfg, runner.resume({q: "not sure" for q in pause["questions"]}))
    assert pause is None and fake_adzuna.calls == []
    assert "did not name a job role" in app.get_state(cfg).values["brief"]["summary"]
