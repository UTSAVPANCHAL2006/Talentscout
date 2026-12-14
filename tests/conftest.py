"""Offline test doubles: a scripted chat model and a fake Adzuna API.

They let the whole graph (pauses, retries, Send fan-out, brief) run in tests without
API keys, network or cost. Real behaviour is checked with the sample runs instead.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.runnables import RunnableLambda

from scout.agent.schemas import (BatchAnalysis, BriefDraft, HiringOutlook, Insight, PostingSignals,
                           RequestAssessment, SearchPlan, SkillGroup, SkillTaxonomy)
from scout.llm import client
from scout.tools import adzuna


def messages_text(messages) -> str:
    return "\n".join(str(m.content) for m in messages)


class FakeModel:
    """Answers each schema with a plausible object, based on the prompt text."""

    def __init__(self, broken_batches: bool = False):
        self.broken_batches = broken_batches
        self.down = False  # True: every call fails like a provider outage
        self.tool_rounds = 0

    # ---- structured output
    def with_structured_output(self, schema, include_raw=False):
        def run(messages):
            if self.down:
                raise RuntimeError("503 UNAVAILABLE: model overloaded")
            obj = getattr(self, f"answer_{schema.__name__}")(messages_text(messages))
            if obj is None:
                return {"parsed": None, "raw": None, "parsing_error": ValueError("bad json")}
            return {"parsed": obj, "raw": None, "parsing_error": None}
        return RunnableLambda(run)

    def answer_RequestAssessment(self, t: str):
        req = t.split("Hiring request: '", 1)[1].split("'", 1)[0]
        if "asdfgh" in req:
            return RequestAssessment(role="", location="", location_scope="unknown", country_code=None,
                                     is_clear=False, role_known=False, location_known=False,
                                     questions=["Which job role should I research, and in which city?"])
        if "Tokyo" in req:  # outside Adzuna's countries, and the user never names another place
            return RequestAssessment(role="Software Engineer", location="Tokyo", location_scope="city",
                                     country_code=None, is_clear=False, ambiguities=["Japan is not supported"],
                                     questions=["Which city in a supported country should I search?"])
        answered = "A: software" in t.lower() or "A: Software" in t
        if req.startswith("Engineer") and not answered:
            vague_round = "Clarification rounds used: 1" in t
            return RequestAssessment(role="Engineer", location="Texas", location_scope="region", country_code="us",
                                     is_clear=False, ambiguities=["engineering discipline", "city vs whole state"],
                                     questions=["Which kind of engineer: software, civil or mechanical?",
                                                "Whole Texas, or one city (Austin, Houston, Dallas)?"]
                                     if not vague_round else ["Software, civil or mechanical engineer?"])
        if req.startswith("Engineer"):
            return RequestAssessment(role="Software Engineer", location="Austin, Texas", location_scope="city",
                                     country_code="us", is_clear=True)
        role, _, where = req.partition(",")
        return RequestAssessment(role=role.strip(), location=where.strip(), location_scope="city",
                                 country_code="in", is_clear=True)

    def answer_SearchPlan(self, t: str):
        a = json.loads(t.split("Request assessment:\n", 1)[1].split("\nClarifications:", 1)[0])
        return SearchPlan(title_variants=[a["role"], f"Junior {a['role']}"], location=a["location"],
                          country_code=a["country_code"], target_postings=150, min_relevant_postings=25,
                          role_definition=f"Works as a {a['role']}.", counts_as=[a["role"]],
                          does_not_count=["Chef"], rationale="test")

    def answer_BatchAnalysis(self, t: str):
        if self.broken_batches:
            return None
        rows = json.loads(t.split("\nPostings (", 1)[1].split("):\n", 1)[1])
        # scripted verdicts: the "- Chef" postings are another job; the snippet's tools are skills
        return BatchAnalysis(postings=[PostingSignals(
            id=r["id"], evidence="test", match="different" if "Chef" in r["title"] else "exact",
            skills=(["SQL", "Python", "MS Excel"] if "Python" in r["text"] else ["Tableau", "sql"]) + ["postgres"])
            for r in rows])

    def answer_SkillTaxonomy(self, t: str):
        raw = json.loads(t[t.rindex("["):])
        canon = {"sql": "SQL", "postgres": "PostgreSQL", "ms excel": "Excel"}
        groups: dict[str, list[str]] = {}
        for s in raw:
            groups.setdefault(canon.get(s.lower(), s), []).append(s)
        return SkillTaxonomy(groups=[SkillGroup(canonical=k, variants=v, specific=True) for k, v in groups.items()])

    def answer_BriefDraft(self, t: str):
        stats = json.loads(t[t.index("{\"role\""):])["stats"]
        n = stats["relevant_postings"]
        return BriefDraft(
            summary="Test summary.",
            insights=[Insight(dimension=d, finding=f"{d} finding", confidence="High", postings_behind_it=n + 999,
                              evidence_posting_ids=["adzuna-1", "made-up-id"]) for d in ("demand", "compensation", "skills")],
            suggested_job_title="Data Analyst", lead_skills=["SQL", "Postgres", "Underwater Basket Weaving"],
            salary_band_comment="ok", hiring_outlook=HiringOutlook(rating="Competitive", reason="many employers"))

    # ---- tool calling
    def bind_tools(self, tools):
        def run(messages):
            if isinstance(messages[-1], ToolMessage):
                return AIMessage(content="done")
            plan = json.loads(messages[-1].content.split(":\n", 1)[1].split("\nAlready", 1)[0])
            return AIMessage(content="", tool_calls=[
                {"name": "search_jobs", "id": f"call-{i}", "args": {
                    "what": t, "country": plan["country_code"], "where": plan.get("location"),
                    "max_days_old": plan["max_days_old"], "pages": 2}}
                for i, t in enumerate(plan["title_variants"])])
        return RunnableLambda(run)


def make_results(n: int, title: str, start: int = 0, with_salary: bool = True) -> list[dict]:
    now = datetime.now(timezone.utc)
    out = []
    for i in range(start, start + n):
        out.append({
            "id": i, "title": f"<strong>{title}</strong>" if i % 7 else f"{title} - Chef",
            "company": {"display_name": f"Company {i % 13}" if i < 30 else f"Company {i}"},
            "location": {"display_name": "Bangalore, Karnataka", "area": ["India", "Karnataka", "Bangalore"]},
            "description": "We need SQL, Python, Power BI and MS Excel skills." if i % 2 else "Tableau and SQL.",
            "created": (now - timedelta(days=i % 40)).isoformat().replace("+00:00", "Z"),
            "salary_min": 600000 + 1000 * i if with_salary and i % 3 else None,
            "salary_max": 900000 + 1000 * i if with_salary and i % 3 else None,
            "salary_is_predicted": "1" if i % 5 == 0 else "0",
            "redirect_url": f"https://example.org/{i}",
        })
    return out


class FakeAdzuna:
    """Serves pages from a fixed pool; `city_pool` results when a city is given, `country_pool` otherwise."""

    def __init__(self, city_pool: int = 120, country_pool: int = 120, fail: bool = False):
        self.city_pool, self.country_pool, self.fail = city_pool, country_pool, fail
        self.calls: list[dict] = []

    def __call__(self, country, page, params):
        self.calls.append({"country": country, "page": page, **params})
        if self.fail:
            raise adzuna.JobsAPIError("Adzuna HTTP 503")
        pool = self.city_pool if params.get("where") else self.country_pool
        offset = (len(params["title_only"]) * 37) % 200  # different titles overlap partly -> dedupe matters
        start = (page - 1) * 50
        n = max(0, min(50, pool - start))
        return {"count": pool, "results": make_results(n, params["title_only"], start=offset + start)}


@pytest.fixture
def fake_llm(monkeypatch):
    monkeypatch.setattr("scout.api.server.missing_config", lambda: [], raising=False)
    model = FakeModel()
    monkeypatch.setattr(client, "get_llm", lambda: model)
    monkeypatch.setattr(client, "get_fast_llm", lambda: model)
    monkeypatch.setattr(client, "get_fallback_llms", lambda: ())
    monkeypatch.setattr(client, "paused_until", {})
    monkeypatch.setattr(client.time, "sleep", lambda _s: None)  # retry waits cost no real time
    return model


@pytest.fixture
def fake_adzuna(monkeypatch):
    api = FakeAdzuna()
    monkeypatch.setattr(adzuna, "fetch_page", api)
    return api
