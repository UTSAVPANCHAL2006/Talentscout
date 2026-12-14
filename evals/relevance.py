"""Classifier evaluation: how often does the relevance classifier agree with human labels?

Run:  python -m evals.relevance                (all files in evals/)
      python -m evals.relevance --repeat 2     (also measure run-to-run agreement)

Each evals/relevance_*.json file holds one role: the rubric the planner would write, plus real postings
with a hand label `is_role` (true = this is the target job). The classifier sees exactly
what it sees in a live run. We report, for "is the target role":
  accuracy, precision (of the postings it kept, how many were right),
  recall (of the right postings, how many it kept), and the disagreements with reasons.
Precision matters most: a false "yes" puts the wrong job's pay and skills into the brief.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from dotenv import load_dotenv

EVAL_DIR = Path(__file__).resolve().parent
DATA_DIR = EVAL_DIR / "data"


def score_labels(gold: list[bool], pred: list[bool]) -> dict[str, float]:
    tp = sum(g and p for g, p in zip(gold, pred))
    fp = sum(p and not g for g, p in zip(gold, pred))
    fn = sum(g and not p for g, p in zip(gold, pred))
    correct = sum(g == p for g, p in zip(gold, pred))
    return {"accuracy": correct / len(gold),
            "precision": tp / (tp + fp) if tp + fp else 1.0,
            "recall": tp / (tp + fn) if tp + fn else 1.0}


def evaluate(path: Path, repeat: int = 1) -> dict:
    from scout.analysis import metrics
    from scout.config import get_settings
    from scout.agent.nodes.classify import classify_postings
    from scout.agent.nodes.search import build_rubric

    case = json.loads(path.read_text())
    rubric = build_rubric(case["plan"], {"seniority": case.get("seniority", "any")})
    postings = case["postings"]
    size = get_settings().batch_size
    runs = []
    for _ in range(repeat):
        verdicts: dict[str, dict] = {}
        for i in range(0, len(postings), size):
            verdicts.update(classify_postings(postings[i: i + size], rubric))
        runs.append(verdicts)

    gold = [p["is_role"] for p in postings]
    first = runs[0]
    pred = [metrics.is_relevant(first.get(p["id"])) for p in postings]
    report = {"file": path.name, "n": len(postings), **score_labels(gold, pred),
              "missing_verdicts": sum(p["id"] not in first for p in postings),
              "errors": [{"title": p["title"], "gold": g, "model": first.get(p["id"], {}).get("match"),
                          "reason": first.get(p["id"], {}).get("evidence")}
                         for p, g, m in zip(postings, gold, pred) if g != m]}
    if repeat > 1:
        second = runs[1]
        # agreement on the decision that matters (role or not), and on the exact 4-way label
        same = sum(metrics.is_relevant(first.get(p["id"])) == metrics.is_relevant(second.get(p["id"]))
                   for p in postings)
        same_label = sum(first.get(p["id"], {}).get("match") == second.get(p["id"], {}).get("match")
                         for p in postings)
        report["self_agreement"] = same / len(postings)
        report["label_agreement"] = same_label / len(postings)
    return report


def main() -> None:
    load_dotenv(Path.cwd() / ".env")
    ap = argparse.ArgumentParser(description="Evaluate the relevance classifier against labelled postings.")
    ap.add_argument("--repeat", type=int, default=1, help="Run twice to measure run-to-run agreement.")
    args = ap.parse_args()
    for path in sorted(DATA_DIR.glob("relevance_*.json")):
        r = evaluate(path, args.repeat)
        line = (f"{r['file']}: n={r['n']}  accuracy={r['accuracy']:.0%}  precision={r['precision']:.0%}  "
                f"recall={r['recall']:.0%}")
        if "self_agreement" in r:
            line += (f"  run-to-run agreement: role/not={r['self_agreement']:.0%}, "
                     f"4-way label={r['label_agreement']:.0%}")
        print(line)
        for e in r["errors"]:
            print(f"   x {e['title'][:60]!r}: label={'role' if e['gold'] else 'not role'}, "
                  f"model={e['model']} - {e['reason']}")


if __name__ == "__main__":
    main()
