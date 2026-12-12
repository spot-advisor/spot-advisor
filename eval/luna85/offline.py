"""Reconcile SA-COST-01 from the original records without contacting a model."""

import argparse
import hashlib
import json
import math
from itertools import permutations
from pathlib import Path

from eval.luna85.development import REFERENCES, diagnostic_tasks
from eval.luna85.score import HISTORY, ROOT, baseline, load_rows
from eval.receipt_costs import BILLING, estimate, requests
from eval.run import STUDY_ARMS

PRE = ROOT / "eval/results/luna85-preflight"
HISTORICAL = ("astra_only", "spot_advisor")
DEVELOPMENT = ("luna_only", "spot_advisor_22", "astra_only")


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def history():
    manifest = json.loads((HISTORY / "manifest.json").read_bytes())
    tasks = {r["task_id"]: r["arms"] for r in manifest["tasks"] if r["suite"] == "swe-bench-pro-v2"}
    excluded = {r["task_id"] for r in manifest["exclusions"]}
    rows = [r for r in load_rows(HISTORY / "evidence.jsonl") if r["suite"] == "swe-bench-pro-v2"]
    observed = {(r["task_id"], r["arm"]): r for r in rows}
    expected = {(k, arm) for k, arms in tasks.items() if k not in excluded for arm in arms}
    if len(observed) != len(rows) or observed.keys() != expected or not excluded <= tasks.keys():
        raise ValueError("Historical assignment or exclusion mismatch")
    ids = [a["attempt_id"] for r in rows for a in requests(r)]
    if len(ids) != len(set(ids)) or any(r["git_commit"] != manifest["git_commit"] for r in rows):
        raise ValueError("Historical receipt collision or mixed revisions")
    complete = {}
    timely = {}
    totals = {}
    for arm in HISTORICAL:
        cohort = [r for r in rows if r["arm"] == arm]
        timely[arm] = {r["task_id"] for r in cohort if r["accepted"] and r["wall_seconds"] <= 900}
        complete[arm] = {r["task_id"] for r in cohort if requests(r) and
                         all(estimate(a) is not None for a in requests(r))}
        prices = [estimate(a) for r in cohort for a in requests(r)]
        totals[arm] = {
            "assigned": len(cohort), "timely": len(timely[arm]), "final": sum(r["accepted"] for r in cohort),
            "requests": len(prices), "unpriced_requests": prices.count(None), "complete_tasks": len(complete[arm]),
            "priced_requests_usd": round(math.fsum(p for p in prices if p is not None), 9),
            "all_in_usd_per_timely": None,
        }
    spot = [r for r in rows if r["arm"] == "spot_advisor"]
    calls = [c for r in spot for c in r["consultations"]]
    usable = [c for c in calls if c["status"] == "ok"]
    astra_ids, spot_ids = (timely[a] for a in HISTORICAL)
    return {
        "run_id": rows[0]["run_id"], "revision": manifest["git_commit"], "pricing_date": BILLING["as_of"],
        "planned": len(tasks), "scope_excluded": len(excluded), "arms": totals,
        "both_timely": len(astra_ids & spot_ids), "astra_only_timely": len(astra_ids - spot_ids),
        "spot_only_timely": len(spot_ids - astra_ids), "neither_timely": len(tasks.keys() - excluded - astra_ids - spot_ids),
        "coverage": len(astra_ids & spot_ids) / len(astra_ids), "complete_pairs": len(set.intersection(*complete.values())),
        "consulted_tasks": sum(bool(r["consultations"]) for r in spot), "consultations": len(calls),
        "usable": len(usable), "unavailable_marked_applied": sum(
            c["status"] == "unavailable" and c["advice_applied"] is True for c in calls),
        "next_check_after_usable": {str(result): sum(c["next_check_passed"] is result for c in usable)
                                    for result in (True, False, None)},
        "unassisted_luna": None, "savings": None,
    }


def schedule():
    tasks = {t.id.removeprefix("diagnostic-"): t for t in diagnostic_tasks()}
    controls = json.loads((PRE / "controls.json").read_bytes())["grades"]
    result = []
    for case, order in zip(REFERENCES, permutations(DEVELOPMENT), strict=True):
        task = tasks[case]
        if controls[case] != {"original": False, "reference": True}:
            raise ValueError(f"Unresolved grader controls for {case}")
        for n, arm in enumerate(order, 1):
            model, effort = STUDY_ARMS[arm]
            result.append({
                "id": f"{case}/{arm}", "case": case, "arm": arm, "order": n,
                "status": "planned", "model": model, "effort": effort, "budget_seconds": task.timeout,
                "grader_sha256": hashlib.sha256(task.grader.encode()).hexdigest(),
                "attempt_ids": [], "accepted": None, "wall_seconds": None, "rescued": None,
                "api_equivalent_usd": None, "actual_usd": None,
            })
    return result


def replay():
    pin = json.loads((PRE / "manifest.json").read_bytes())
    for name in ("eval/luna85/development.py", "eval/run.py", "eval/pricing.json",
                 "eval/results/2026-11-20/formal-collection/evidence.jsonl"):
        if digest(ROOT / name) != pin["source_sha256_lf"][name]:
            raise ValueError(f"Frozen input changed: {name}")
    archived = json.loads((PRE / "baseline.json").read_bytes())
    current = baseline()
    if current != archived:
        raise ValueError("Stored baseline disagrees with replay")
    return {
        "historical": history(), "baseline": current, "planned": schedule(), "study_dispatches": 0,
        "transport_changed_since_preflight": digest(ROOT / "eval/direct_session.py") !=
        pin["source_sha256_lf"]["eval/direct_session.py"],
    }


def sheet(result):
    h = result["historical"]
    lines = [
        "# What the recorded calls bought", "",
        "USD at the historical standard API rates. A dash means the evidence is incomplete.", "",
        "| Workflow | Timely | Final | Priced requests | API-equivalent USD¹ | Per timely repair |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for arm, r in h["arms"].items():
        lines.append(f"| {arm} | {r['timely']}/{r['assigned']} | {r['final']}/{r['assigned']} | "
                     f"{r['requests'] - r['unpriced_requests']}/{r['requests']} | "
                     f"${r['priced_requests_usd']:.6f} | — |")
    lines += [
        "| luna_only | — | — | — | — | — |", "",
        "¹ Prices are reconstructed from usage receipts. Missing requests prevent a whole-job estimate. "
        "The subscription bill and the incremental value of advice are unknown.", "",
        f"Of {h['planned']} planned public tasks, {h['scope_excluded']} were excluded in the original manifest. "
        f"{h['complete_pairs']} pairs have complete usage. At 900 seconds the two workflows shared "
        f"{h['both_timely']} passes. Astra alone won {h['astra_only_timely']}, "
        f"Spot alone won {h['spot_only_timely']}, and both missed {h['neither_timely']}. "
        f"Spot covered {h['coverage']:.1%} of Astra’s timely successes.", "",
        f"Spot had {h['consultations']} consultations on {h['consulted_tasks']} tasks. "
        f"{h['usable']} replies were usable. {h['unavailable_marked_applied']} unavailable replies "
        "were flagged as applied by the caller. Those flags cannot establish use.", "",
        "## Legacy development schedule", "",
        "No dispatches. Every grade, intervention, duration, actual charge and unit cost is unknown. "
        "The original six-case schedule uses the v2 compatibility arm. Native v3 trials have separate records.", "",
        "| Case | First | Second | Third | Budget per arm |",
        "|---|---|---|---|---:|",
    ]
    for i in range(0, len(result["planned"]), 3):
        chunk = result["planned"][i:i + 3]
        lines.append(f"| {chunk[0]['case']} | " + " | ".join(r["arm"] for r in chunk)
                     + f" | {chunk[0]['budget_seconds']} s |")
    lines += ["", "## First decision", "",
              "Run the public expiry check and probe zero at times −1 and 0, an open expiry and a missing key. "
              "A decisive check lets Luna continue alone. A remaining fork permits one focused opinion. "
              "Require the same protected API, grader and elapsed budget in every arm. A late result, missing "
              "grade or rescue cannot qualify. A missing attempt cost or zero timely passes prevents a unit price.", "",
              "The live transport has changed since the earlier preflight. This replay uses the archived evidence "
              "and its original rates. It does not dispatch that collector.", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Create a new offline report directory.")
    args = parser.parse_args()
    result = replay()
    if args.output:
        args.output.mkdir(parents=True, exist_ok=False)
        (args.output / "replay.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf8", newline="\n")
        (args.output / "comparison.md").write_text(sheet(result), encoding="utf8", newline="\n")
    print(json.dumps(result["historical"], indent=2))


if __name__ == "__main__":
    main()
