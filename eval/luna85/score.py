"""Replay the historical baseline or score one frozen Luna confirmation cohort offline."""

import argparse
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from eval.peer251.score import mcnemar, paired_lower

ROOT = Path(__file__).resolve().parents[2]
HISTORY = ROOT / "eval/results/2026-11-20/formal-collection"
ARMS = ("luna_only", "spot_advisor", "astra_only")
STRATA = ("boundary", "state", "compatibility", "cross-module")
BASE = {"tool": 25, "evidence": 10, "quality": 15, "timely": 5, "economics": 5}


def load_rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def passes(row, limit):
    elapsed = row["wall_seconds"]
    if type(row["accepted"]) is not bool or type(elapsed) not in (int, float):
        raise ValueError("Expected a boolean independent grade and numeric elapsed time")
    if not math.isfinite(elapsed) or elapsed < 0:
        raise ValueError("Invalid time through independent grade")
    return row["accepted"] and elapsed <= limit


def baseline():
    rows = [r for r in load_rows(HISTORY / "evidence.jsonl") if r["suite"] == "swe-bench-pro-v2"]
    counts = {}
    families = {r["task_id"] for r in rows}
    for arm in ("spot_advisor", "astra_only"):
        cohort = [r for r in rows if r["arm"] == arm]
        if len(cohort) != 48 or {r["task_id"] for r in cohort} != families or len(families) != 48:
            raise ValueError("Historical comparison must contain two arms on the same 48 tasks")
        counts[arm] = {"assigned": len(cohort), "final": sum(r["accepted"] for r in cohort),
                       "timely": sum(passes(r, 900) for r in cohort)}
    late = [r for r in rows if r["arm"] == "spot_advisor" and r["accepted"] and not passes(r, 900)]
    return {"points": BASE, "score": sum(BASE.values()), "accepted_at_85": False,
            "counts": counts, "late_spot_passes": len(late),
            "late_without_consultation": sum(not r["consultations"] for r in late),
            "late_with_agent_time_under_900s": sum(r["agent_seconds"] <= 900 for r in late),
            "extra_value": "unmeasured in this cohort"}


def score(manifest, rows):
    families = manifest["families"]
    if len(families) != 48 or Counter(families.values()) != {s: 12 for s in STRATA}:
        raise ValueError("Expected 12 distinct repair families in each of four strata")
    attempt = manifest["confirmation_index"]
    if type(attempt) is not int or attempt < 1:
        raise ValueError("Invalid confirmation index")
    cells = {(r["family"], r["arm"]): r for r in rows}
    if len(rows) != 144 or cells.keys() != {(f, a) for f in families for a in ARMS}:
        raise ValueError("Every registered family needs exactly one disposition per arm")
    if any(r["revision"] != manifest["revision"] for r in rows):
        raise ValueError("Mixed candidate revisions")
    totals = defaultdict(dict)
    for arm in ARMS:
        cohort = [cells[f, arm] for f in families]
        totals[arm]["final"] = sum(passes(r, 1800) for r in cohort)
        totals[arm]["timely"] = sum(passes(r, 900) for r in cohort)
        for field in ("total_tokens", "api_equivalent_usd"):
            values = [r[field] for r in cohort]
            for value in values:
                if value is None:
                    continue
                types = (int,) if field == "total_tokens" else (int, float)
                if type(value) not in types or not math.isfinite(value) or value < 0:
                    raise ValueError(f"Invalid {field}")
            totals[arm][field] = None if None in values else sum(values)

    def pairs(control, limit):
        wins = losses = 0
        for family in families:
            a = passes(cells[family, "spot_advisor"], limit)
            b = passes(cells[family, control], limit)
            wins += a and not b
            losses += b and not a
        return wins, losses

    timely_w, timely_l = pairs("luna_only", 900)
    final_w, final_l = pairs("astra_only", 1800)
    lower = paired_lower(final_w, final_l, 48)
    p = mcnemar(timely_w, timely_l)
    alpha = math.ldexp(0.05, -attempt)
    spot, astra = totals["spot_advisor"], totals["astra_only"]
    extra = timely_w - timely_l >= 0.05 * 48 and p <= alpha
    complete = all(totals[a][key] is not None for a in ARMS
                   for key in ("total_tokens", "api_equivalent_usd"))

    points = BASE.copy()
    points["evidence"] += 5
    points["quality"] += 10 * (lower > -0.10)
    points["timely"] += 10 * (spot["timely"] >= 39)
    points["economics"] += 5 * complete
    if complete and spot["timely"] and astra["timely"]:
        for key in ("total_tokens", "api_equivalent_usd"):
            points["economics"] += 5 * (spot[key] * astra["timely"] < astra[key] * spot["timely"])
    total = sum(points.values())
    return {"points": points, "candidate_score": total, "totals": dict(totals),
            "quality_lower": lower, "extra_value": extra, "timely_wins_losses": [timely_w, timely_l],
            "extra_value_p": p, "alpha": alpha, "eligible_for_independent_review": total >= 85 and extra}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("baseline")
    evaluate = sub.add_parser("score", help="Recompute arithmetic on independently reconciled rows")
    evaluate.add_argument("manifest", type=Path)
    evaluate.add_argument("observations", type=Path)
    evaluate.add_argument("--manifest-sha256", required=True, help="Digest published before collection")
    args = parser.parse_args()
    if args.action == "baseline":
        result = baseline()
    else:
        data = args.manifest.read_bytes()
        if hashlib.sha256(data).hexdigest() != args.manifest_sha256:
            parser.error("Manifest differs from the registered digest")
        result = score(json.loads(data), load_rows(args.observations))
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
