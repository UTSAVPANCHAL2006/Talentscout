"""Graph nodes, one module per pipeline stage. Each node reads the state and returns only the
fields it changes; graph.py wires them together.

    request.py     intake, clarify (pause)                    understand the request
    planning.py    plan_search, review_plan (pause)           search plan + relevance rubric
    search.py      fetch_postings, broaden_search             tool calling, bounded retries
    classify.py    analyse_batch (parallel), assess_coverage  is each posting the target role?
    statistics.py  normalise_skills, aggregate                skill taxonomy, numbers in code
    brief.py       write_brief                                wording + grounding guardrails
"""

from .brief import write_brief
from .classify import analyse_batch, assess_coverage, route_after_coverage
from .planning import plan_search, review_plan, route_after_plan
from .request import clarify, intake, route_after_intake
from .search import broaden_search, fetch_postings, route_after_fetch
from .statistics import aggregate, normalise_skills

__all__ = [
    "intake", "route_after_intake", "clarify",
    "plan_search", "route_after_plan", "review_plan",
    "fetch_postings", "route_after_fetch", "broaden_search",
    "analyse_batch", "assess_coverage", "route_after_coverage",
    "normalise_skills", "aggregate", "write_brief",
]
