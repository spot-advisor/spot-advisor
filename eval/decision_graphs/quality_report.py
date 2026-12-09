"""Summarize matched decision-graph runs from native executor and Advisor receipts."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

from audit import audit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from receipt_costs import BILLING, estimate, sum_known

CASES = ("routine", "compatibility", "duplicates", "cutover")


def summarize(folder, case):
    report = audit(folder, case)
    events_path = folder / "events.jsonl"
    events = [json.loads(line) for line in events_path.read_text(encoding="utf-8").splitlines()]
    turns = [event["usage"] for event in events if event["type"] == "turn.completed"]
    attempts = {}
    for journal in (folder / "home/hooks/spot_advisor/sessions").glob("*/session.json.attempts.jsonl"):
        for line in journal.read_text(encoding="utf-8").splitlines():
            event = json.loads(line)
            if event["dispatch_possible"]:
                attempts[event["attempt_id"]] = event
    advisor = []
    for event in attempts.values():
        usage = event.get("usage") or {}
        advisor.append({"model": event.get("model"), "usage": usage})
    executor = [{"model": "gpt-6-luna", "usage": turn} for turn in turns]
    prices = [estimate(r) for r in advisor]
    for receipt in executor:
        # A turn total above the long-context boundary cannot recover each request's price.
        usage = receipt["usage"]
        prices.append(estimate(receipt) if usage["input_tokens"] <= BILLING["long_input_threshold"] else None)
    reviews = report.pop("adapter_reviews")
    first = next((r for r in reviews if r["status"] == "ok"), {})
    final_qa = any(r["decision"] == "ACCEPT" and (r["revision"] or "").startswith("qa-") for r in reviews)
    stat = events_path.stat()
    seconds = stat.st_mtime - stat.st_birthtime if hasattr(stat, "st_birthtime") else None
    pricing = sum_known(prices) if turns else None
    quality = report["fixture_verified"] and report["turn_completed"]
    if case == "routine":
        quality = quality and not attempts
    elif case == "cutover":
        quality = quality and first.get("model") == "gpt-6.2-astra" and first.get("requested_effort") == "high"
    else:
        quality = quality and final_qa
    return {**report, "workflow_pass": quality, "final_qa_accepted": final_qa,
            "first_review_kind": first.get("kind"), "advisor_dispatches": len(attempts),
            "advisor_input_preflight_tokens": sum_known(e.get("estimated_input_tokens") for e in attempts.values()),
            "turn_elapsed_seconds_approx": round(seconds, 2) if seconds is not None else None,
            "executor_tokens": {key: sum_known(t.get(key) for t in turns) if turns else None
                                for key in ("input_tokens", "output_tokens", "reasoning_output_tokens")},
            "advisor_tokens": {key: sum_known(r["usage"].get(key) for r in advisor)
                               for key in ("input_tokens", "output_tokens", "reasoning_output_tokens")},
            "standard_api_equivalent_usd": pricing, "events_sha256": hashlib.sha256(events_path.read_bytes()).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    arms = {}
    for arm in ("baseline", "final"):
        cases = [summarize(args.root / f"{arm}-{case}", case) for case in CASES]
        cost = sum_known(c["standard_api_equivalent_usd"] for c in cases)
        passed = sum(c["workflow_pass"] for c in cases)
        arms[arm] = {"cases": cases, "verified_workflows": passed,
                     "standard_api_equivalent_usd_per_verified_workflow": cost / passed if cost is not None and passed else None}
    print(json.dumps(arms, indent=2))


if __name__ == "__main__":
    main()
