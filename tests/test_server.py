"""The HTTP API the Next.js UI uses: start -> pause -> resume -> brief."""

import os

os.environ["MEMORY_DB"] = ":memory:"

from fastapi.testclient import TestClient  # noqa: E402

from scout.server import api  # noqa: E402


def test_pause_and_resume_over_http(fake_llm, fake_adzuna):
    client = TestClient(api)
    r = client.post("/api/runs", json={"request_text": "Engineer, Texas"})
    assert r.status_code == 200
    run = r.json()
    assert run["status"] == "needs_input" and run["pause"]["type"] == "clarify"

    answers = {q: a for q, a in zip(run["pause"]["questions"], ["Software", "Austin"])}
    r = client.post(f"/api/runs/{run['thread_id']}/resume", json={"answers": answers})
    done = r.json()
    assert done["status"] == "done"
    assert done["brief"]["role"] == "Software Engineer"
    assert done["brief_markdown"].startswith("# Talent Market Brief")
    assert any(s["node"] == "fetch_postings" for s in done["steps"])

    # resuming a finished run is refused, unknown runs are 404
    assert client.post(f"/api/runs/{run['thread_id']}/resume", json={}).status_code == 409
    assert client.get("/api/runs/nope").status_code == 404


def test_empty_request_rejected():
    assert TestClient(api).post("/api/runs", json={"request_text": "  "}).status_code == 422
