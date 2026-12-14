"""The graph state.

Values are plain dicts/lists (Pydantic models are dumped) so the checkpointer can
serialise every snapshot. Fields with a reducer (`operator.add`) are append-only logs
that several nodes (or parallel `Send` branches) write to; every other field is
overwritten by the node that owns it.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict


class ScoutState(TypedDict, total=False):
    # ---- input (set by the caller)
    request_text: str              # free text, e.g. "Engineer, Texas"
    request_options: dict          # optional structured hints: seniority, work_mode, currency
    user_id: str                   # namespace for long-term memory (preferences)
    review_plan: bool              # True -> second pause to approve/edit the search plan

    # ---- understanding the request (intake <-> clarify loop)
    preferences: dict              # loaded from the LangGraph Store, e.g. {"currency": "INR"}
    assessment: dict               # RequestAssessment; rewritten on every intake pass
    clarifications: list[dict]     # [{question, answer, round}] in the order asked
    clarify_rounds: int            # how many times we paused to ask (max 2)

    # ---- search (plan -> fetch <-> broaden loop)
    plan: dict                     # SearchPlan currently in force
    plan_feedback: str             # what the user did at the plan review pause
    search_round: int              # 0 = first fetch, 1..2 = broadened retries
    postings: list[dict]           # normalised, de-duplicated postings (overwritten each fetch)
    relevant_count: int            # postings the classifier judged to be the target role
    total_available: int           # largest market size Adzuna reported for any query
    tool_calls: int                # how many search_jobs calls the model made in total
    search_log: Annotated[list[dict], operator.add]   # one row per tool call

    # ---- analysis (fan-out with Send, fan-in in aggregate)
    batch_results: Annotated[list[dict], operator.add]   # classifier output, accumulates over rounds
    skill_map: dict                # raw skill spelling -> canonical name (LLM taxonomy step)
    stats: dict                    # MarketStats computed in code

    # ---- output
    brief: dict                    # MarketBrief (JSON form)
    brief_markdown: str
    warnings: Annotated[list[str], operator.add]
    assumptions: Annotated[list[str], operator.add]


class BatchInput(TypedDict):
    """Payload of one parallel `analyse_batch` branch (sent with the Send API)."""

    batch_id: int
    postings: list[dict[str, Any]]
    rubric: str                    # role definition + counts / does-not-count examples
