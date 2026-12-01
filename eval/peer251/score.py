"""Offline paired analysis of a locked assignment and redacted episode receipts."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
from collections import Counter
from pathlib import Path

from .delivery import delivery_fields, delivery_summary, paired_delivery_gate
from .meter import ASTRA, LUNA, SCALE, charge
from .subroute import LUNA_CAP, RAW_ID

CORE = ("solo", "spot", "oracle")
METRICS = ("total_usd", "advisor_tokens", "advisor_usd")


def mcnemar(wins, losses):
    n = wins + losses
    return sum(math.comb(n, k) for k in range(wins, n + 1)) / 2**n


def binomial_lower(k, n, alpha):
    if k == 0:
        return 0.0
    lo, hi = 0.0, 1.0
    for _ in range(65):
        p = (lo + hi) / 2
        upper_tail = sum(
            math.comb(n, j) * p**j * (1 - p) ** (n - j) for j in range(k, n + 1)
        )
        if upper_tail > alpha:
            hi = p
        else:
            lo = p
    return lo


def paired_lower(wins, losses, n):
    return binomial_lower(wins, n, 0.025) - (1 - binomial_lower(n - losses, n, 0.025))


def ratio(pairs, metric):
    s = sum(row[0]["success"] for row in pairs)
    o = sum(row[1]["success"] for row in pairs)
    total = sum(row[1][metric] for row in pairs)
    if not s or not o or not total:
        return math.inf
    return sum(row[0][metric] for row in pairs) * o / (total * s)


def contrast(rows, stage):
    families = sorted({r["family"] for r in rows})
    cells = {(r["family"], r["arm"]): r for r in rows}
    spot_solo = [
        (cells[f, "spot"]["success"], cells[f, "solo"]["success"]) for f in families
    ]
    pairs = [(cells[f, "spot"], cells[f, "oracle"]) for f in families]
    solo_w = sum(a and not b for a, b in spot_solo)
    solo_l = sum(b and not a for a, b in spot_solo)
    wins = sum(a["success"] and not b["success"] for a, b in pairs)
    losses = sum(b["success"] and not a["success"] for a, b in pairs)
    n = len(families)
    points = {m: ratio(pairs, m) for m in METRICS}
    lower = paired_lower(wins, losses, n)
    p = mcnemar(solo_w, solo_l)
    upper = {}
    if stage == "main":
        rng = random.Random(251)
        strata = [
            [pair for pair in pairs if pair[0]["domain"] == domain]
            for domain in ("lookup", "repair")
        ]
        samples = {m: [] for m in METRICS}
        for _ in range(20000):
            draw = [
                pair for group in strata for pair in rng.choices(group, k=len(group))
            ]
            for m in METRICS:
                samples[m].append(ratio(draw, m))
        upper = {m: sorted(values)[18999] for m, values in samples.items()}
        passed = (
            solo_w - solo_l >= 0.05 * n
            and p <= 0.05
            and lower > -0.05
            and all(v <= 0.90 for v in upper.values())
        )
    else:
        passed = (
            solo_w - solo_l >= 1
            and wins >= losses
            and all(v < 1 for v in points.values())
        )

    def finite(values):
        return {m: v if math.isfinite(v) else None for m, v in values.items()}

    return {
        "families": n,
        "successes": {a: sum(cells[f, a]["success"] for f in families) for a in CORE},
        "spot_solo_wins_losses_ties": [solo_w, solo_l, n - solo_w - solo_l],
        "mcnemar_one_sided": p,
        "spot_oracle_wins_losses_ties": [wins, losses, n - wins - losses],
        "paired_quality_lower": lower,
        "ratios_per_success": finite(points),
        "main_upper_95": finite(upper),
        "pass": passed,
    }


def qualified_grade(grade, episode, family):
    domain = family["domain"]
    verdicts = {
        "lookup": {"cited_source_pass", "citation_or_answer_failed"},
        "repair": {"passed", "verifier_failed", "patch_rejected"},
    }
    verdict = grade.get("verdict")
    elapsed = episode.get("elapsed_seconds")
    if verdict not in verdicts.get(domain, set()):
        raise ValueError("The blind verifier did not produce a qualified outcome")
    if (
        grade.get("family") != family["family"]
        or episode.get("family") != family["family"]
        or episode.get("domain") != domain
        or grade.get("output_sha256") != episode.get("output_sha256")
        or type(grade.get("success")) is not bool
        or grade["success"] != (verdict in {"passed", "cited_source_pass"})
    ):
        raise ValueError("Blind grade does not cover this output")
    if (
        type(elapsed) not in (int, float)
        or not math.isfinite(elapsed)
        or elapsed < 0
        or not isinstance(episode.get("first_action"), str)
    ):
        raise ValueError("Missing timing or action trace")
    success = grade["success"] and elapsed <= (300 if domain == "lookup" else 900)
    if type(episode.get("success")) is not bool or episode["success"] != success:
        raise ValueError("Episode success differs from its grade and deadline")
    return success


def score(roster, episodes, receipts, evidence_dir):
    families = {r["family"]: r for r in roster}
    if len(families) != len(roster) or Counter(
        (r["split"], r["domain"]) for r in roster
    ) != {
        ("main", "lookup"): 24,
        ("main", "repair"): 24,
        ("confirmation", "lookup"): 8,
        ("confirmation", "repair"): 8,
    }:
        raise ValueError("Roster does not match the registered independent families")
    if any(type(r.get("routine")) is not bool for r in roster) or Counter(
        r["domain"] for r in roster if r["routine"]
    ) != {"lookup": 8, "repair": 8}:
        raise ValueError("Routine allocation mismatch")
    expected = {(f, arm) for f in families for arm in CORE}
    seen_cells, spent, ids, rows = set(), set(), set(), []
    ledger = {r["id"]: r for r in receipts}
    if len(ledger) != len(receipts):
        raise ValueError("Duplicate dispatch")
    for e in episodes:
        key = (e["family"], e["arm"])
        if key not in expected or key in seen_cells or e.get("closed") is not True:
            raise ValueError("Unexpected, duplicate or unclosed episode")
        seen_cells.add(key)
        family = families[e["family"]]
        root = Path(evidence_dir).resolve()
        artifact = (root / e["blind_grade"]).resolve()
        if (
            root not in artifact.parents
            or hashlib.sha256(artifact.read_bytes()).hexdigest() != e["grade_sha256"]
        ):
            raise ValueError("Blind grade digest mismatch")
        grade = json.loads(artifact.read_bytes())
        success = qualified_grade(grade, e, family)
        output_name = (
            "model.patch" if family["domain"] == "repair" else "submission.json"
        )
        output = (
            (root / e["output_artifact"]).resolve()
            if "output_artifact" in e
            else artifact.parent / output_name
        )
        if root not in output.parents:
            raise ValueError("Submitted artifact is outside the evidence directory")
        if hashlib.sha256(output.read_bytes()).hexdigest() != e["output_sha256"]:
            raise ValueError("Submitted artifact differs from the blind grade")
        total = tokens = frontier = executors = advisors = 0
        native_receipts = []
        for attempt in e["attempts"]:
            log = ledger[attempt]
            if attempt in spent or (log["family"], log["arm"]) != key:
                raise ValueError("Crossed or reused attempt")
            spent.add(attempt)
            receipt = log["receipt"]
            if not isinstance(receipt, dict) or not RAW_ID.fullmatch(
                receipt.get("provider_id", "")
            ):
                raise ValueError("Unsettled dispatch")
            if receipt["provider_id"] in ids:
                raise ValueError("Duplicated provider ID")
            ids.add(receipt["provider_id"])
            native_receipts.append(receipt)
            model = receipt["model"]
            if (model, receipt["effort"]) not in {(LUNA, "max"), (ASTRA, "high")}:
                raise ValueError("Unmatched primary route")
            if model == LUNA and receipt.get("output_cap") != LUNA_CAP:
                raise ValueError("Executor receipt differs from the registered output ceiling")
            amount = charge(model, receipt["usage"])
            total += amount
            if model == ASTRA:
                advisors += 1
                tokens += receipt["usage"]["total_tokens"]
                frontier += amount
            else:
                executors += 1
        if (
            not executors
            or (key[1] == "solo" and advisors)
            or (advisors and not e["opportunities"])
            or (key[1] == "solo" and e["opportunities"])
            or not 0 <= e["opportunities"] <= 5
        ):
            raise ValueError("Invalid executor/advisor dispatch or opportunity count")
        if "artifact_passed" in e and (type(e["artifact_passed"]) is not bool or e["artifact_passed"] != grade["success"]):
            raise ValueError("Artifact outcome differs from its blind grade")
        if family["domain"] == "repair" and "patch_passed" in e and (type(e["patch_passed"]) is not bool or e["patch_passed"] != grade["success"]):
            raise ValueError("Patch outcome differs from its blind grade")
        if e.get("terminal_provider_id") and e["terminal_provider_id"] not in {r["provider_id"] for r in native_receipts}:
            raise ValueError("Terminal provider ID is absent from the settled receipts")
        delivery = delivery_fields(
            {**e, "observed_grade": success, "artifact_passed": grade["success"],
             "patch_passed": grade["success"] if family["domain"] == "repair" else None},
            native_receipts,
        )
        if "delivered_success" in e and (type(e["delivered_success"]) is not bool or e["delivered_success"] != delivery["delivered_success"]):
            raise ValueError("Delivered outcome differs from terminal, submission or grade evidence")
        rows.append(
            {
                **family,
                "arm": key[1],
                "success": success,
                "first_action": e["first_action"],
                "elapsed_seconds": e["elapsed_seconds"],
                "total_usd": total / SCALE,
                "advisor_tokens": tokens,
                "advisor_usd": frontier / SCALE,
                **delivery,
            }
        )
    if seen_cells != expected or spent != set(ledger):
        raise ValueError("Missing assignments or unmatched ledger attempts")
    results = {
        s: contrast([r for r in rows if r["split"] == s], s)
        for s in ("main", "confirmation")
    }
    strata = {}
    for split in ("main", "confirmation"):
        for domain in ("lookup", "repair"):
            for subset in ("all", "routine"):
                group = [
                    r
                    for r in rows
                    if r["split"] == split
                    and r["domain"] == domain
                    and (subset == "all" or r["routine"])
                ]
                strata[f"{split}/{domain}/{subset}"] = {}
                for arm in CORE:
                    arm_rows = [r for r in group if r["arm"] == arm]
                    n = sum(r["success"] for r in arm_rows)
                    strata[f"{split}/{domain}/{subset}"][arm] = {
                        "success": n,
                        "assigned": len(arm_rows),
                        "per_success": {
                            k: sum(r[k] for r in arm_rows) / n if n else None
                            for k in METRICS
                        },
                        "first_actions": dict(
                            Counter(r["first_action"] for r in arm_rows)
                        ),
                    }
    delivery = {}
    for split in ("main", "confirmation"):
        group = [row for row in rows if row["split"] == split]
        assigned = sorted({row["family"] for row in group})
        delivery[split] = {
            "outcomes": delivery_summary(group, CORE),
            "spot_vs_solo": paired_delivery_gate(group, "spot", "solo", assigned),
            "spot_vs_oracle": paired_delivery_gate(group, "spot", "oracle", assigned),
            "scope": "Matched observations only; tier selection needs its own registered comparison.",
        }
    return {
        "results": results,
        "strata": strata,
        "delivery": delivery,
        "passed_primary_gates": all(r["pass"] for r in results.values()),
        "episodes": rows,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("registration", type=Path)
    p.add_argument("episodes", type=Path)
    p.add_argument("receipts", type=Path)
    p.add_argument("grades", type=Path)
    a = p.parse_args()
    print(
        json.dumps(
            score(
                *(
                    json.loads(f.read_bytes())
                    for f in (a.registration, a.episodes, a.receipts)
                ),
                a.grades,
            ),
            indent=2,
            allow_nan=False,
        )
    )


if __name__ == "__main__":
    main()
