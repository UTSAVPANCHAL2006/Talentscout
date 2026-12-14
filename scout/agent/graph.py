"""Wires the nodes into a LangGraph StateGraph.

    START -> intake --(clear?)--> plan_search --(review?)--> [review_plan] -> fetch_postings
               ^   \\-- no --> clarify (interrupt) --/
               |____________________|
    fetch_postings --Send x N (new postings only)--> analyse_batch --> assess_coverage
                   (nothing new to classify) ----------------------> assess_coverage
    assess_coverage --(enough relevant?)-- no, retries left --> broaden_search -> fetch_postings
                    yes / retries used --> normalise_skills -> aggregate -> write_brief -> END
"""

from __future__ import annotations

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.store.base import BaseStore
from langgraph.store.memory import InMemoryStore

from scout.agent import nodes
from scout.agent.state import ScoutState


def build_graph(checkpointer: BaseCheckpointSaver | None = None, store: BaseStore | None = None):
    g = StateGraph(ScoutState)

    g.add_node("intake", nodes.intake)
    g.add_node("clarify", nodes.clarify)
    g.add_node("plan_search", nodes.plan_search)
    g.add_node("review_plan", nodes.review_plan)
    g.add_node("fetch_postings", nodes.fetch_postings)
    g.add_node("broaden_search", nodes.broaden_search)
    g.add_node("analyse_batch", nodes.analyse_batch)
    g.add_node("assess_coverage", nodes.assess_coverage)
    g.add_node("normalise_skills", nodes.normalise_skills)
    g.add_node("aggregate", nodes.aggregate)
    g.add_node("write_brief", nodes.write_brief)

    g.add_edge(START, "intake")
    # Decision 1: is the request clear?
    g.add_conditional_edges("intake", nodes.route_after_intake, ["clarify", "plan_search", "write_brief"])
    g.add_edge("clarify", "intake")  # re-assess with the answers (handles vague answers)
    g.add_conditional_edges("plan_search", nodes.route_after_plan, ["review_plan", "fetch_postings"])
    g.add_edge("review_plan", "fetch_postings")
    # Parallel classification: route_after_fetch returns a list of Send (one per batch)
    g.add_conditional_edges("fetch_postings", nodes.route_after_fetch, ["analyse_batch", "assess_coverage"])
    g.add_edge("analyse_batch", "assess_coverage")
    # Decision 2: enough postings that really are this role? (judged by the classifier)
    g.add_conditional_edges("assess_coverage", nodes.route_after_coverage, ["broaden_search", "normalise_skills"])
    g.add_edge("broaden_search", "fetch_postings")
    g.add_edge("normalise_skills", "aggregate")
    g.add_edge("aggregate", "write_brief")
    g.add_edge("write_brief", END)

    return g.compile(checkpointer=checkpointer or MemorySaver(), store=store or InMemoryStore())
