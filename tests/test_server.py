"""The HTTP API: background runs, live polling, both pauses and the finished brief."""

import time

from fastapi.testclient import TestClient


def wait_until_done(client, view, timeout=20):
    start = time.monotonic()
    while view["status"] == "running" and time.monotonic() - start < timeout:
        time.sleep(0.05)
        view = client.get(f"/api/runs/{view['thread_id']}").json()
    return view


def test_api_full_flow_with_both_pauses(fake_llm, fake_adzuna, monkeypatch):
    from scout.api import server
    client = TestClient(server.api)
    view = client.post("/api/runs", json={"request_text": "Engineer, Texas", "review_plan": True}).json()
    assert view["status"] == "running"
    view = wait_until_done(client, view)
    assert view["status"] == "needs_input" and view["pause"]["type"] == "clarify"
    answers = {q: "Software engineer in Austin" for q in view["pause"]["questions"]}
    view = wait_until_done(client, client.post(f"/api/runs/{view['thread_id']}/resume", json={"answers": answers}).json())
    assert view["pause"]["type"] == "plan_review"
    view = wait_until_done(client, client.post(f"/api/runs/{view['thread_id']}/resume", json={"action": "approve"}).json())
    assert view["status"] == "done" and view["brief"]["run_notes"]["relevant_postings"] > 0
    assert [s["node"] for s in view["steps"]][-1] == "write_brief"


def test_api_reports_agent_errors_instead_of_hanging(fake_llm, fake_adzuna, monkeypatch):
    from scout.api import server
    monkeypatch.setattr(server.runner, "step", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    client = TestClient(server.api)
    view = wait_until_done(client, client.post("/api/runs", json={"request_text": "Data Analyst, Bangalore"}).json())
    assert view["status"] == "error" and "boom" in view["error"]
