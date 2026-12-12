"""Summarize a small, reproducible audit of historical native usability evidence.

This is an offline audit of committed records. It does not run an Advisor call,
replay a study, estimate spend, or infer population-level usability.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
PILOT = Path("eval/results/problem-solving-pilot")
WORKING = Path("eval/results/fast-planning-20261210/working-parent")


def _read_json(relative: Path) -> Any:
    return json.loads((ROOT / relative).read_text(encoding="utf-8"))


def _read_jsonl(relative: Path) -> list[dict[str, Any]]:
    lines = (ROOT / relative).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def _sha256(relative: Path) -> str:
    return hashlib.sha256((ROOT / relative).read_bytes()).hexdigest()


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(f"Historical usability evidence failed reconciliation: {message}")


def _consultation_pilot() -> dict[str, Any]:
    manifest = _read_json(PILOT / "manifest.json")
    scorecard = _read_json(PILOT / "scorecard.json")
    receipts_path = PILOT / "receipts.jsonl"
    receipts = _read_jsonl(receipts_path)

    digest = _sha256(receipts_path)
    _check(digest == scorecard["receipts_sha256"], "pilot receipt digest differs from scorecard")
    _check(digest == manifest["evidence_sha256"]["receipts.jsonl"], "pilot receipt digest differs from manifest")
    _check(len(receipts) == len(scorecard["rows"]) == 4, "pilot must contain four paired observations")

    graded = {row["id"]: row for row in scorecard["rows"]}
    _check(len(graded) == len(scorecard["rows"]), "duplicate pilot scorecard IDs")
    observed: dict[str, dict[str, int]] = {
        "boot_required": {"cases": 0, "calls": 0, "passed": 0},
        "export_free_choice": {"cases": 0, "calls": 0, "passed": 0},
    }
    calls_by_arm: dict[str, int] = {}

    for row in receipts:
        score = graded.get(row["id"])
        _check(score is not None, "pilot raw receipt missing from scorecard")
        advisor = row.get("advisor")
        actual_calls = 0 if advisor is None else advisor.get("live_requests", 0)
        _check(type(actual_calls) is int and actual_calls >= 0, "invalid pilot consultation count")
        _check(score["consultations"] == actual_calls, "pilot consultation count mismatch")
        _check(score["artifact_pass"] is row["correct"], "pilot artifact grade mismatch")
        qualified = (
            row["correct"] is True
            and row["submitted"] is True
            and row["verified_by_deadline"] is True
            and row["error"] is None
        )
        _check(score["qualified"] is qualified, "pilot qualification mismatch")

        if row["case"] == "boot":
            group = observed["boot_required"]
            _check(actual_calls == 1, "each required boot consultation should have one live request")
        elif row["case"] == "export":
            group = observed["export_free_choice"]
            _check(actual_calls == 0, "free-choice exporter unexpectedly consulted")
        else:
            raise ValueError("Historical usability evidence has an unknown pilot case")
        group["cases"] += 1
        group["calls"] += actual_calls
        group["passed"] += int(qualified)
        calls_by_arm[row["arm"]] = calls_by_arm.get(row["arm"], 0) + actual_calls

    _check(observed["boot_required"]["cases"] == 2, "expected one boot case per arm")
    _check(observed["export_free_choice"]["cases"] == 2, "expected one free-choice export per arm")
    _check(
        manifest["qualified_by_arm"]
        == {
            arm: {
                "qualified": sum(
                    int(row["qualified"])
                    for row in scorecard["rows"]
                    if row["id"].endswith(f"{arm}")
                ),
                "assigned": sum(1 for row in scorecard["rows"] if row["id"].endswith(f"{arm}")),
            }
            for arm in ("current_prompt", "candidate_prompt")
        },
        "pilot arm totals differ from manifest",
    )
    _check(scorecard["transfer_outcome_prerequisites"] is False, "unexpected transfer prerequisite result")
    _check(scorecard["transfer_collected"] is False, "unexpected transfer collection")

    return {
        "study": "problem-solving-pilot",
        "observations": len(receipts),
        "required_consultation": observed["boot_required"],
        "free_choice_continuation": observed["export_free_choice"],
        "voluntary_consultations_observed": 0,
        "arm_calls": calls_by_arm,
        "all_qualified": all(row["qualified"] for row in scorecard["rows"]),
        "transfer_prerequisites_met": scorecard["transfer_outcome_prerequisites"],
        "transfer_collected": scorecard["transfer_collected"],
        "interpretation": (
            "The protocol-mandated boot calls were made and the two free-choice exporter cases continued "
            "without consulting. The candidate and current prompt each passed both cases, so the registered "
            "transfer condition was not met. No separate voluntary-discovery task was collected."
        ),
    }


def _working_parent_rework() -> dict[str, Any]:
    original = _read_json(WORKING / "default-high" / "score.json")
    boundary = _read_json(WORKING / "boundary.json")
    repair = _read_json(WORKING / "repair-score.json")
    advisor = _read_json(WORKING / "post-advisor.json")

    control_names = ("solo", "working")
    check_names = tuple(boundary["solo"])
    _check(len(check_names) == 3, "expected three supplemental boundary checks")
    checks_by_snapshot: dict[str, dict[str, int]] = {}
    for name in (*control_names, "high", "repaired"):
        values = boundary[name]
        _check(set(values) == set(check_names), "boundary check set changed")
        checks_by_snapshot[name] = {
            "passed": sum(value is True for value in values.values()),
            "total": len(values),
        }
    _check(checks_by_snapshot["high"]["passed"] == 0, "initial High boundary grade changed")
    _check(checks_by_snapshot["repaired"]["passed"] == 3, "repair boundary grade changed")
    _check(all(checks_by_snapshot[name]["passed"] == 3 for name in control_names), "control boundary grade changed")
    _check(original["default_high"]["arm"]["independent_grade_passed"] is True, "original High grader did not pass")
    _check(repair["corrected_and_controls_pass_extra_checks"] is True, "published repair summary changed")

    attempts = advisor["attempts"]
    repair_attempts = [row for row in attempts if row.get("arm") == "high"]
    shared_attempts = [row for row in attempts if row.get("arm") == "shared"]
    _check(len(shared_attempts) == 1 and len(repair_attempts) == 2, "Advisor attempt count changed")
    invalid_attempts = sum(row.get("status") == "invalid_advice" for row in repair_attempts)
    successful_repair_attempts = sum(row.get("status") == "ok" for row in repair_attempts)
    _check(invalid_attempts == successful_repair_attempts == 1, "repair advice outcomes changed")

    return {
        "study": "fast-planning-20261210/working-parent/default-high-follow-up",
        "independent_original_grade_passed": True,
        "supplemental_checks": checks_by_snapshot,
        "targeted_repair_cycles": 1,
        "repair_calls": {
            "shared_plan_calls": len(shared_attempts),
            "additional_repair_calls": len(repair_attempts),
            "invalid_repair_answers": invalid_attempts,
            "usable_repair_answers": successful_repair_attempts,
        },
        "interpretation": (
            "Independent boundary review found three missed cases after the initial High artifact passed its "
            "original grader. One targeted correction then passed all three. This is one observed rework cycle "
            "on a seen task; it does not attribute the defect or repair to native Advisor usability."
        ),
    }


def historical_usability() -> dict[str, Any]:
    """Return a JSON-serializable audit derived from two committed historical studies."""
    pilot = _consultation_pilot()
    rework = _working_parent_rework()
    source_paths = (
        PILOT / "manifest.json",
        PILOT / "study.json",
        PILOT / "scorecard.json",
        PILOT / "receipts.jsonl",
        WORKING / "README.md",
        WORKING / "default-high" / "protocol.md",
        WORKING / "default-high" / "score.json",
        WORKING / "boundary.json",
        WORKING / "repair-score.json",
        WORKING / "post-advisor.json",
    )
    sources = [{"file": path.as_posix(), "sha256": _sha256(path)} for path in source_paths]
    result = {
        "audit": "historical-native-usability",
        "decision": {
            "accepted_r3": "05bf318da7704235ac86293cb4e70d58",
            "implementation": "e87f0cede3074e26890e1d0dce8d0b0b",
        },
        "scope": "Two historical, single-instance development studies; sanitized aggregate findings only.",
        "findings": {
            "consultation_and_discovery": pilot,
            "regression_and_rework": rework,
            "discovery_limit": (
                "The pilot did not collect its registered separate free-choice discovery task. These records do not "
                "measure first-use skill discovery or establish that callers discover Advisor unaided."
            ),
            "accounting_limit": (
                "Historical request and token receipts exist for the cited calls, but these study artifacts do not "
                "provide actual USD billing or a complete paid-call ledger. Dollar spend and paid-call economics are unknown."
            ),
            "attribution_limit": (
                "No causal or general usability attribution is supported: samples are small, tasks differ, and the "
                "rework defect was found by independent post-hoc checks."
            ),
        },
        "audit_activity": {"new_provider_calls": 0, "new_usd_spend": 0},
        "sources": sources,
        "conclusion": (
            "Historical evidence shows completion of mandated advice and sensible no-call continuation on a clean "
            "control, alongside one initially missed boundary regression that was repaired after independent discovery. "
            "It does not establish automatic discovery, a usability improvement, causal attribution, or general performance."
        ),
    }
    # Fail closed if any accidental non-JSON value is added later.
    json.dumps(result, allow_nan=False)
    return result


if __name__ == "__main__":
    print(json.dumps(historical_usability(), indent=2, sort_keys=True, allow_nan=False))
