"""Command-line entry point.

    python -m scout.cli "Data Analyst, Bangalore" --out samples/01_data_analyst_bangalore
    python -m scout.cli "Engineer, Texas" --review-plan
"""

from __future__ import annotations

import argparse
import json
import logging
import sys

from dotenv import load_dotenv

load_dotenv()

from scout.agent import runner  # noqa: E402
from scout.agent.graph import build_graph  # noqa: E402
from scout.agent.memory import open_store  # noqa: E402
from scout.config import get_settings, missing_config  # noqa: E402


def ask_user(prompt: str) -> str:
    print(prompt, end="", flush=True)
    line = sys.stdin.readline()
    if not sys.stdin.isatty():
        print(line.rstrip())
    return line.strip()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Talent Market Scout agent")
    ap.add_argument("request", help='Hiring request, e.g. "Data Analyst, Bangalore"')
    ap.add_argument("--seniority", choices=["intern", "junior", "mid", "senior", "lead"])
    ap.add_argument("--work-mode", choices=["remote", "hybrid", "onsite"])
    ap.add_argument("--currency", help="ISO code for the salary figures, e.g. USD")
    ap.add_argument("--user", default="default", help="User id for remembered preferences")
    ap.add_argument("--review-plan", action="store_true", help="Pause to approve/edit the search plan")
    ap.add_argument("--out", help="Folder to save brief.json, brief.md, postings.json, run_log.md")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.ERROR, format="%(levelname)s %(message)s")

    missing = missing_config()
    if missing:
        print("Missing settings in .env: " + ", ".join(missing) + "\nCopy .env.example to .env and fill them in.")
        return 2

    app = build_graph(store=open_store(get_settings().memory_db_path))
    config = runner.new_thread()
    options = {k: v for k, v in {"seniority": args.seniority, "work_mode": args.work_mode,
                                 "currency": args.currency}.items() if v}
    payload = runner.start_payload(args.request, options, args.user, args.review_plan)
    transcript: list[str] = []

    while True:
        for node, update in runner.step(app, config, payload):
            print(f"  · {runner.describe(node, update)}")
        pause = runner.pending_interrupt(app, config)
        if pause is None:
            break
        if pause["type"] == "clarify":
            print(f"\n⏸  The agent needs more detail (round {pause['round']}):")
            for amb in pause.get("ambiguities", []):
                print(f"   - unclear: {amb}")
            answers = {q: ask_user(f"   ? {q}\n     > ") for q in pause["questions"]}
            transcript += [f"## Clarifying questions (round {pause['round']})", ""]
            transcript += [f"- **Q:** {q}\n  **A:** {a}" for q, a in answers.items()] + [""]
            payload = runner.resume(answers)
        else:  # plan_review
            print("\n⏸  Proposed search plan:\n" + json.dumps(pause["plan"], indent=2))
            raw = ask_user("   Press Enter to approve, or type JSON edits (e.g. {\"max_days_old\": 60}):\n     > ")
            decision = {"action": "approve"}
            if raw:
                try:
                    decision = {"action": "edit", "plan": json.loads(raw)}
                except json.JSONDecodeError:
                    print("   (not valid JSON - approving the plan as proposed)")
            transcript += ["## Plan review", "", f"- Proposed: `{json.dumps(pause['plan'])}`",
                           f"- Decision: `{json.dumps(decision)}`", ""]
            payload = runner.resume(decision)
        print()

    state = app.get_state(config).values
    print("\n" + state["brief_markdown"])
    if args.out:
        print(f"Saved to {runner.save_run(args.out, state, transcript)}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
