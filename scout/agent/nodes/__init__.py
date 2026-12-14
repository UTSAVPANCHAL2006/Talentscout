"""The graph's nodes, one file per stage. Each node reads the state and returns only the fields
it changes; graph.py connects them.

    request.py     intake, clarify (pause)                    understand the request
    planning.py    plan_search, review_plan (pause)           search plan + relevance rubric
    search.py      fetch_postings, broaden_search             tool calling, bounded retries
    classify.py    analyse_batch (parallel), assess_coverage  is each posting the target role?
    statistics.py  normalise_skills, aggregate                skill taxonomy, numbers in code
    brief.py       write_brief                                wording + grounding guardrails
"""

from scout.agent.nodes.brief import write_brief
from scout.agent.nodes.classify import analyse_batch, assess_coverage, route_after_coverage
from scout.agent.nodes.planning import plan_search, review_plan, route_after_plan
from scout.agent.nodes.request import clarify, intake, route_after_intake
from scout.agent.nodes.search import broaden_search, fetch_postings, route_after_fetch
from scout.agent.nodes.statistics import aggregate, normalise_skills

__all__ = [
    "intake", "route_after_intake", "clarify",
    "plan_search", "route_after_plan", "review_plan",
    "fetch_postings", "route_after_fetch", "broaden_search",
    "analyse_batch", "assess_coverage", "route_after_coverage",
    "normalise_skills", "aggregate", "write_brief",
]
