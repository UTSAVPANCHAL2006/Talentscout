"""End-to-end scenario suite: run many different requests against the REAL APIs and check
that every one finishes with a sensible brief.

    python -m evals.scenarios                 # all scenarios in evals/scenarios.json
    python -m evals.scenarios --only nurse    # names containing "nurse"

Unit tests (tests/) prove the graph logic with fakes. This suite proves the agent copes with
real, messy inputs: different roles, countries and currencies, vague requests, unsupported
places, niche roles and nonsense. It writes a report to evals/SCENARIO_REPORT.md.
"""

from __future__ import annotations

import argparse
import json
import time
import traceback
from pathlib import Path

from dotenv import load_dotenv

EVAL_DIR = Path(__file__).resolve().parent
DATA_DIR = EVAL_DIR / "data"
MAX_PAUSES = 4  # safety net: a run that keeps asking is a failure


def run_one(app, sc: dict) -> dict:
    from scout.agent import runner

    config = runner.new_thread()
    payload = runner.start_payload(sc["request"], sc.get("options"), "scenario-suite", False)
    pauses, started = 0, time.monotonic()
    while True:
        list(runner.step(app, config, payload))
        pause = runner.pending_interrupt(app, config)
        if pause is None:
            break
        pauses += 1
        if pauses > MAX_PAUSES:
            raise RuntimeError("agent kept pausing")
        payload = runner.resume({q: sc.get("answer", "not sure") for q in pause["questions"]})
    state = app.get_state(config).values
    brief = state["brief"]
    return {"seconds": round(time.monotonic() - started), "pauses": pauses, "brief": brief,
            "relevant": brief["run_notes"]["relevant_postings"], "fetched": brief["run_notes"]["postings_fetched"], "rounds": brief["run_notes"]["search_rounds"],
            "currency": brief["market_stats"]["salary"]["currency"], "outlook": brief["hiring_outlook"]["rating"],
            "warnings": brief["run_notes"]["warnings"], "location": brief["location"], "role": brief["role"]}


def check(result: dict, expect: dict) -> list[str]:
    """Return the failed expectations (empty list = pass)."""
    problems = []
    if "pauses" in expect and result["pauses"] != expect["pauses"]:
        problems.append(f"expected {expect['pauses']} pauses, got {result['pauses']}")
    if "pauses_at_least" in expect and result["pauses"] < expect["pauses_at_least"]:
        problems.append(f"expected a clarifying pause, got {result['pauses']}")
    if "min_relevant" in expect and result["relevant"] < expect["min_relevant"]:
        problems.append(f"only {result['relevant']} relevant postings (wanted {expect['min_relevant']}+)")
    if "min_fetched" in expect and result["fetched"] < expect["min_fetched"]:
        problems.append(f"only {result['fetched']} postings fetched (wanted {expect['min_fetched']}+)")
    if "max_fetched" in expect and result["fetched"] > expect["max_fetched"]:
        problems.append(f"{result['fetched']} postings fetched (wanted at most {expect['max_fetched']}: should not guess)")
    if "currency" in expect and result["currency"] != expect["currency"]:
        problems.append(f"currency {result['currency']} (wanted {expect['currency']})")
    if len(result["brief"]["insights"]) == 0:
        problems.append("brief has no insights")
    return problems


def main() -> None:
    load_dotenv(Path.cwd() / ".env")
    from scout.config import get_settings, missing_config
    from scout.agent.graph import build_graph
    from scout.agent.memory import open_store

    ap = argparse.ArgumentParser(description="Run end-to-end scenarios against the real APIs.")
    ap.add_argument("--only", help="Run only scenarios whose name contains this text")
    ap.add_argument("--file", default="scenarios.json", help="Scenario file in evals/data/")
    args = ap.parse_args()
    if missing_config():
        raise SystemExit("Missing settings in .env: " + ", ".join(missing_config()))

    scenarios = json.loads((DATA_DIR / args.file).read_text())["scenarios"]
    if args.only:
        scenarios = [s for s in scenarios if args.only.lower() in s["name"].lower()]
    app = build_graph(store=open_store(":memory:"))
    rows, passed = [], 0
    for sc in scenarios:
        print(f"> {sc['name']}: {sc['request']!r} ...", flush=True)
        try:
            r = run_one(app, sc)
            problems = check(r, sc.get("expect", {}))
        except Exception as exc:  # a crash is exactly what this suite exists to catch
            r, problems = None, [f"CRASH {type(exc).__name__}: {exc}"]
            traceback.print_exc()
        ok = not problems
        passed += ok
        print(f"  {'PASS' if ok else 'FAIL'} {'; '.join(problems)}", flush=True)
        if r:
            print(f"  {r['role']} @ {r['location']} | {r['relevant']} relevant | {r['rounds']} round(s) | "
                  f"{r['pauses']} pause(s) | {r['currency']} | {r['outlook']} | {r['seconds']}s", flush=True)
        rows.append((sc, r, problems))

    lines = ["# Scenario report", "", f"Model: `{get_settings().llm_model}` · {passed}/{len(rows)} passed", "",
             "| Scenario | Request | Result | Brief for | Relevant | Rounds | Pauses | Currency | Outlook | Time | Notes |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for sc, r, problems in rows:
        if r is None:
            lines.append(f"| {sc['name']} | `{sc['request']}` | FAIL | | | | | | | | {'; '.join(problems)} |")
            continue
        notes = "; ".join(problems) or (r["warnings"][0][:90] if r["warnings"] else "")
        lines.append(f"| {sc['name']} | `{sc['request']}` | {'PASS' if not problems else 'FAIL'} | "
                     f"{r['role']} · {r['location']} | {r['relevant']} | {r['rounds']} | {r['pauses']} | "
                     f"{r['currency']} | {r['outlook']} | {r['seconds']}s | {notes} |")
    report = EVAL_DIR / ("SCENARIO_REPORT.md" if args.file == "scenarios.json" else f"REPORT_{Path(args.file).stem}.md")
    report.write_text("\n".join(lines) + "\n")
    print(f"\n{passed}/{len(rows)} scenarios passed. Report: evals/{report.name}")


if __name__ == "__main__":
    main()
