"""Export a privacy-safe, replayable cost record from the historical 2.2 coding run."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import zipfile
from collections import Counter
from pathlib import Path

from eval import receipt_costs


ARMS = ("luna_only", "spot_advisor", "astra_only", "spot_advisor_22")
DEADLINE_SECONDS = 900
USAGE_FIELDS = ("input_tokens", "output_tokens", "cached_input_tokens", "cache_write_input_tokens",
                "reasoning_output_tokens")
SCHEMA = "spot-advisor.archive22.v1"
ARTIFACTS = {"archive-manifest.json", "pricing.json", "assignments.jsonl", "report.json"}


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _text_sha256(data: bytes) -> str:
    return _sha256(data.replace(b"\r\n", b"\n").replace(b"\r", b"\n"))


def _json_bytes(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def _jsonl_bytes(rows: list[dict]) -> bytes:
    return b"".join(json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8") + b"\n"
                   for row in rows)


def _read_json(path: Path) -> dict:
    value = json.loads(path.read_bytes())
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path.name}")
    return value


def _registered_pricing(source: Path) -> tuple[dict, str, str]:
    archive = source / "run-source.zip"
    if not archive.is_file():
        raise ValueError("Source run lacks run-source.zip")
    with zipfile.ZipFile(archive) as bundle:
        matches = [name for name in bundle.namelist() if name.endswith("eval/pricing.json")]
        if len(matches) != 1:
            raise ValueError("Expected one registered eval/pricing.json in run-source.zip")
        raw = bundle.read(matches[0])
    pricing = json.loads(raw)
    if pricing != receipt_costs.BILLING:
        raise ValueError("Archived pricing differs from eval/receipt_costs billing card")
    return pricing, _sha256(raw), _sha256(archive.read_bytes())


def _hash_key(task_id: str) -> str:
    return _sha256(("spot-advisor/archive22/v1/" + task_id).encode("utf-8"))


def _usage_fields(raw: object) -> dict:
    usage = raw if isinstance(raw, dict) else {}
    clean = {}
    for field in USAGE_FIELDS:
        value = usage.get(field)
        clean[field] = value if type(value) is int and value >= 0 else None
    return clean


def _receipt_cost(attempt: dict, pricing: dict) -> float | None:
    model = attempt.get("model")
    requested = attempt.get("requested_model")
    usage = attempt["usage"]
    counts = [usage[field] for field in USAGE_FIELDS[:4]]
    if (model not in pricing["models"] or model != requested or
            any(type(value) is not int or value < 0 for value in counts)):
        return None
    inputs, outputs, cached, writes = counts
    if inputs + outputs <= 0 or cached + writes > inputs:
        return None
    return receipt_costs.estimate({"model": model, "usage": usage})


def _attempts(row: dict, expected_executor: str, pricing: dict) -> tuple[list[dict], list[str]]:
    result: list[dict] = []
    unresolved: list[str] = []
    seen_ids: set[str] = set()
    model_ids = set(pricing["models"])

    def add(call: dict, kind: str, index: int, expected: str | None) -> None:
        raw_id = call.get("attempt_id")
        if not isinstance(raw_id, str) or not raw_id.strip():
            unresolved.append("missing_attempt_id")
        elif raw_id in seen_ids:
            unresolved.append("duplicate_attempt_id")
        else:
            seen_ids.add(raw_id)

        model = call.get("model")
        requested = call.get("requested_model")
        model_safe = model if isinstance(model, str) and model in model_ids else None
        requested_safe = requested if isinstance(requested, str) and requested in model_ids else None
        usage = _usage_fields(call.get("usage"))
        status = call.get("status")
        safe_status = status if isinstance(status, str) and status in {
            "completed", "ok", "unavailable", "failed", "error"
        } else "other"
        dispatch_possible = call.get("dispatch_possible")
        if dispatch_possible is False:
            # Preflight/undispatched records do not represent billable provider attempts.
            return
        attempt = {
            "kind": kind,
            "ordinal": index,
            "status": safe_status,
            "explicit_role_recorded": isinstance(call.get("role"), str),
            "retry_flag_recorded": "retry" in call or "is_retry" in call,
            "retry_flag_true": call.get("retry") is True or call.get("is_retry") is True,
            "dispatch_possible": dispatch_possible if type(dispatch_possible) is bool else None,
            "model": model_safe,
            "requested_model": requested_safe,
            "expected_model": expected if expected in model_ids else None,
            "usage": usage,
        }
        if model_safe is None or requested_safe is None or model_safe != requested_safe:
            attempt["unresolved"] = ["model_unknown_or_mismatch"]
            unresolved.append("model_unknown_or_mismatch")
        elif expected is not None and requested_safe != expected:
            attempt["unresolved"] = ["model_differs_from_registered_route"]
            unresolved.append("model_differs_from_registered_route")
        else:
            attempt["unresolved"] = []
        if _receipt_cost(attempt, pricing) is None and not attempt["unresolved"]:
            attempt["unresolved"].append("usage_missing_or_ambiguous")
            unresolved.append("usage_missing_or_ambiguous")
        result.append(attempt)

    for index, call in enumerate(row.get("executor_attempts") or [], 1):
        add(call, "executor", index, expected_executor)
    for consultation in row.get("consultations") or []:
        if not isinstance(consultation, dict):
            unresolved.append("malformed_consultation")
            continue
        expected_advisor = row.get("advisor_model")
        expected_advisor = expected_advisor if expected_advisor in model_ids else None
        for index, call in enumerate(consultation.get("attempts") or [], 1):
            if call.get("dispatch_possible") is True:
                add(call, "advisor", index, expected_advisor)
            elif call.get("dispatch_possible") is None:
                unresolved.append("advisor_dispatch_state_unknown")
    return result, sorted(set(unresolved))


def _attempt_log_summary(path: Path) -> dict:
    if not path.is_file():
        return {"present": False, "sha256": None, "events": {}, "unresolved_dispatches": None,
                "finished_receipts": []}
    raw = path.read_bytes()
    events = Counter()
    dispatched_ids: set[str] = set()
    finished_ids: set[str] = set()
    dispatched_id_events = Counter()
    finished_id_events = Counter()
    finished_receipts = []
    ambiguous_ids = False
    for line in raw.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except (json.JSONDecodeError, UnicodeDecodeError):
            events["malformed"] += 1
            ambiguous_ids = True
            continue
        if not isinstance(event, dict):
            events["malformed"] += 1
            ambiguous_ids = True
            continue
        kind = event.get("event")
        safe_kind = kind if kind in {"dispatched", "dispatch", "finished", "error", "completed"} else "other"
        events[safe_kind] += 1
        attempt_id = event.get("attempt_id")
        if isinstance(attempt_id, str) and attempt_id:
            if kind in {"dispatched", "dispatch"}:
                dispatched_ids.add(attempt_id)
                dispatched_id_events[attempt_id] += 1
            elif kind == "finished" and event.get("dispatch_possible", True):
                finished_ids.add(attempt_id)
                finished_id_events[attempt_id] += 1
                finished_receipts.append(event)
        elif kind in {"dispatched", "dispatch", "finished"}:
            ambiguous_ids = True
    unresolved = None if ambiguous_ids else len(dispatched_ids - finished_ids)
    return {"present": True, "sha256": _text_sha256(raw), "events": dict(sorted(events.items())),
            "dispatch_events": sum(dispatched_id_events.values()),
            "unique_dispatched_ids": len(dispatched_ids),
            "finished_events": sum(finished_id_events.values()),
            "unique_finished_ids": len(finished_ids),
            "duplicate_dispatch_id_events": sum(n - 1 for n in dispatched_id_events.values() if n > 1),
            "duplicate_finished_id_events": sum(n - 1 for n in finished_id_events.values() if n > 1),
            "unresolved_dispatches": unresolved,
            "finished_attempt_ids": sorted(finished_ids),
            "finished_receipts": finished_receipts}


def _finite_number(value: object) -> float | None:
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        return None
    return float(value)


def _safe_verdict(value: object) -> str:
    allowed = {"passed", "patch_rejected", "verifier_failed", "incomplete_turn", "infrastructure_error",
               "model_rerouted", "interrupted"}
    return value if isinstance(value, str) and value in allowed else "other"


def _source_row(source: Path, task_id: str, arm: str, assigned: bool, manifest: dict,
                pricing: dict) -> dict:
    folder = source / task_id / arm
    result_path = folder / "result.json"
    attempt_log = _attempt_log_summary(folder / "executor-attempts.jsonl")
    finished_log_calls = attempt_log.pop("finished_receipts", [])
    finished_log_ids = attempt_log.pop("finished_attempt_ids", [])
    base = {"case_key": _hash_key(task_id), "arm": arm, "assigned": assigned,
            "result_present": result_path.is_file(), "attempt_log": attempt_log}
    if not assigned:
        return {**base, "disposition": "not_assigned", "unresolved": ["not_assigned"], "attempts": []}
    if not result_path.is_file():
        unresolved = ["missing_result", "interrupted_or_unfinished_assignment"]
        log = base["attempt_log"]
        if log["unresolved_dispatches"]:
            unresolved.append("unmatched_dispatch_event")
        expected_executor = manifest["models"].get(arm, [None])[0]
        finished = [{**call, "dispatch_possible": True} for call in finished_log_calls]
        attempts, attempt_issues = _attempts({"executor_attempts": finished, "consultations": []},
                                            expected_executor, pricing)
        unresolved.extend(attempt_issues)
        costs = [_receipt_cost(attempt, pricing) if not attempt["unresolved"] else None for attempt in attempts]
        token_counts = [attempt["usage"]["input_tokens"] + attempt["usage"]["output_tokens"]
                        if type(attempt["usage"]["input_tokens"]) is int and
                        type(attempt["usage"]["output_tokens"]) is int else None for attempt in attempts]
        return {**base, "disposition": "missing_result", "accepted": None, "timely": None,
                "wall_seconds": None, "agent_seconds": None, "rerouted": None,
                "executor_calls": len(attempts), "advisor_calls": None, "attempts": attempts,
                "priced_usd": None,
                "priced_usd_subtotal": sum(value for value in costs if value is not None),
                "total_tokens": None,
                "total_tokens_subtotal": sum(value for value in token_counts if value is not None),
                "receipt_complete": False, "unresolved": sorted(set(unresolved))}

    row = _read_json(result_path)
    if row.get("task_id") != task_id or row.get("arm") != arm:
        raise ValueError("Result task or arm conflicts with its unique manifest assignment")
    if row.get("source_sha256") != manifest.get("source_sha256") or row.get("git_commit") != manifest.get("git_commit"):
        raise ValueError("Result revision differs from the frozen source manifest")
    expected_executor = manifest["models"].get(arm, [None])[0]
    attempts, unresolved = _attempts(row, expected_executor, pricing)
    result_attempt_ids = [call.get("attempt_id") for call in row.get("executor_attempts") or []
                          if isinstance(call, dict) and isinstance(call.get("attempt_id"), str)]
    if attempt_log.get("present"):
        log_matches = (len(result_attempt_ids) == len(set(result_attempt_ids)) == len(finished_log_ids)
                       and set(result_attempt_ids) == set(finished_log_ids)
                       and attempt_log.get("duplicate_dispatch_id_events", 0) == 0
                       and attempt_log.get("duplicate_finished_id_events", 0) == 0
                       and attempt_log.get("unresolved_dispatches") == 0)
    else:
        log_matches = None
    base["attempt_log"]["result_receipts_match_log_finishes"] = log_matches
    if log_matches is not True:
        unresolved.append("attempt_log_missing_or_receipt_mismatch")
    reroutes = row.get("reroutes")
    rerouted = bool(reroutes) if isinstance(reroutes, list) else None
    if rerouted:
        unresolved.append("rerouted_work")
    accepted = row.get("accepted") if type(row.get("accepted")) is bool else None
    wall = _finite_number(row.get("wall_seconds"))
    agent = _finite_number(row.get("agent_seconds"))
    timely = accepted and wall is not None and wall <= DEADLINE_SECONDS if accepted is not None and wall is not None else None
    verdict = _safe_verdict(row.get("verdict"))
    if verdict in {"incomplete_turn", "interrupted", "infrastructure_error"}:
        unresolved.append("interrupted_or_incomplete")
    log_unresolved = base["attempt_log"]["unresolved_dispatches"]
    if log_unresolved:
        unresolved.append("unmatched_dispatch_event")
    if not attempts:
        unresolved.append("no_observed_provider_calls")
    costs = [_receipt_cost(attempt, pricing) if not attempt["unresolved"] else None for attempt in attempts]
    token_counts = [
        attempt["usage"]["input_tokens"] + attempt["usage"]["output_tokens"]
        if type(attempt["usage"]["input_tokens"]) is int and type(attempt["usage"]["output_tokens"]) is int
        else None for attempt in attempts
    ]
    priced = all(value is not None for value in costs) and bool(attempts)
    if not priced:
        unresolved.append("incomplete_or_unpriceable_attempts")
    if accepted is None or wall is None:
        unresolved.append("timely_outcome_unknown")
    if rerouted is None:
        unresolved.append("reroute_state_unknown")
    return {
        **base,
        "disposition": verdict,
        "result_sha256": _text_sha256(result_path.read_bytes()),
        "accepted": accepted,
        "timely": timely,
        "wall_seconds": wall,
        "agent_seconds": agent,
        "rerouted": rerouted,
        "executor_calls": sum(a["kind"] == "executor" for a in attempts),
        "advisor_calls": sum(a["kind"] == "advisor" for a in attempts),
        "attempts": attempts,
        "priced_usd": sum(costs) if priced else None,
        "priced_usd_subtotal": sum(value for value in costs if value is not None),
        "receipt_complete": priced and not rerouted and not unresolved,
        "total_tokens": sum(token_counts) if token_counts and all(v is not None for v in token_counts) else None,
        "unresolved": sorted(set(unresolved)),
    }


def _arm_report(rows: list[dict], assigned: int) -> dict:
    assigned_rows = [row for row in rows if row["assigned"]]
    result_rows = [row for row in assigned_rows if row["result_present"]]
    timely_known = [row for row in assigned_rows if row.get("timely") is not None]
    price_complete = [row for row in assigned_rows if row.get("receipt_complete") is True]
    attempts = [attempt for row in assigned_rows for attempt in row.get("attempts", [])]
    return {
        "assigned": assigned,
        "result_records": len(result_rows),
        "missing_results": assigned - len(result_rows),
        "timely_outcomes_known": len(timely_known),
        "timely_successes_observed": sum(row["timely"] is True for row in timely_known),
        "failed_or_not_accepted": sum(row.get("accepted") is False for row in result_rows),
        "late_accepted_after_deadline": sum(row.get("accepted") is True and row.get("wall_seconds") is not None
                                             and row["wall_seconds"] > DEADLINE_SECONDS for row in result_rows),
        "rerouted_assignments": sum(row.get("rerouted") is True for row in assigned_rows),
        "interrupted_or_incomplete_assignments": sum(
            row.get("disposition") in {"incomplete_turn", "interrupted", "infrastructure_error"}
            or "interrupted_or_unfinished_assignment" in row.get("unresolved", []) for row in assigned_rows),
        "unknown_timing_or_outcome": sum(row.get("timely") is None for row in assigned_rows),
        "executor_calls_with_receipts": sum(row["executor_calls"] for row in assigned_rows
                                             if type(row.get("executor_calls")) is int),
        "advisor_calls_dispatched": sum(row["advisor_calls"] for row in assigned_rows
                                         if type(row.get("advisor_calls")) is int),
        "assignments_with_no_advisor_calls": sum(row.get("advisor_calls") == 0 for row in assigned_rows),
        "assignments_with_no_provider_calls": sum(row.get("executor_calls") == 0 and
                                                   row.get("advisor_calls") == 0 for row in assigned_rows),
        "unresolved_dispatch_events": sum(row.get("attempt_log", {}).get("unresolved_dispatches") or 0
                                           for row in assigned_rows),
        "priced_complete_cases": len(price_complete),
        "unpriced_assignments": sum(row.get("priced_usd") is None for row in assigned_rows),
        "unpriced_terminal_attempts": sum(attempt.get("replayed_usd") is None for attempt in attempts),
        "api_equivalent_metered_usd_subtotal_observed": sum(
            row.get("priced_usd_subtotal", 0) or 0 for row in assigned_rows),
        "priced_subtotal_note": "Observed priced receipts only; missing or unresolved assignments may add unpriced usage.",
        "api_equivalent_metered_usd_complete": sum(row["priced_usd"] for row in assigned_rows)
        if len(price_complete) == assigned and all(row.get("priced_usd") is not None for row in assigned_rows) else None,
        "unresolved_assignments": sum(bool(row.get("unresolved")) for row in assigned_rows),
        "parent_executor_attempts": sum(attempt.get("kind") == "executor" for attempt in attempts),
        "advisor_attempts": sum(attempt.get("kind") == "advisor" for attempt in attempts),
    }


def replay_rows(rows: list[dict], assignment_count: int) -> dict:
    pair_keys = [(row.get("case_key"), row.get("arm")) for row in rows]
    if (len(set(pair_keys)) != len(pair_keys) or
            any(not isinstance(key, str) or arm not in ARMS for key, arm in pair_keys)):
        raise ValueError("Replay input contains a duplicate or malformed case-arm key")
    by_arm = {arm: [row for row in rows if row["arm"] == arm and row["assigned"]] for arm in ARMS}
    if any(len(by_arm[arm]) != assignment_count for arm in ARMS):
        raise ValueError("Replay input does not contain every registered task-arm assignment")
    by_case = {}
    for row in rows:
        by_case.setdefault(row["case_key"], {})[row["arm"]] = row
    complete_cases = []
    jointly_timely_cases = []
    for case_key, arms in by_case.items():
        if set(arms) != set(ARMS):
            continue
        if all(arms[arm].get("timely") is not None and arms[arm].get("priced_usd") is not None
               and not arms[arm].get("rerouted") and not arms[arm].get("unresolved") for arm in ARMS):
            complete_cases.append(case_key)
        if all(arms[arm].get("timely") is True and arms[arm].get("receipt_complete") is True
               for arm in ARMS):
            jointly_timely_cases.append(case_key)
    complete_cases.sort()

    def matched_summary(case_keys: list[str]) -> tuple[dict, dict]:
        result = {}
        for arm in ARMS:
            selected = [by_case[key][arm] for key in case_keys]
            total_cost = sum(row["priced_usd"] for row in selected)
            successes = sum(row["timely"] is True for row in selected)
            result[arm] = {
                "matched_cases": len(selected), "timely_successes": successes,
                "api_equivalent_metered_usd": total_cost if selected else None,
                "api_equivalent_usd_per_timely_success": total_cost / successes if successes else None,
            }
        comparisons = {}
        for treatment in ("spot_advisor", "spot_advisor_22"):
            for control in ("luna_only", "astra_only"):
                a = result[treatment]["api_equivalent_usd_per_timely_success"]
                b = result[control]["api_equivalent_usd_per_timely_success"]
                comparisons[f"{treatment}_vs_{control}"] = {
                    "treatment": treatment, "control": control,
                    "api_equivalent_per_success_savings": 1 - a / b if a is not None and b else None,
                }
        return result, comparisons

    matched, comparisons = matched_summary(complete_cases)
    jointly_matched, jointly_comparisons = matched_summary(jointly_timely_cases)
    all_attempts = [attempt for row in rows if row.get("assigned") for attempt in row.get("attempts", [])]
    executor_rows = [row for row in rows if row.get("assigned") and type(row.get("executor_calls")) is int]
    parent_uncovered = sum(row["executor_calls"] == 0 for row in executor_rows)
    return {
        "assigned_families_per_arm": assignment_count,
        "cost_scope": "Public Standard API-equivalent metered model usage only; excludes subscriptions, gateway markups and non-model costs.",
        "all_assigned": {arm: _arm_report(by_arm[arm], assignment_count) for arm in ARMS},
        "complete_case_exploratory_matched": {
            "intersection_case_count": len(complete_cases),
            "arms": matched,
            "treatment_comparisons": comparisons,
            "scope_note": "Exploratory complete-case subset; no extrapolation to unresolved assignments or population claims.",
        },
        "jointly_timely_and_fully_metered": {
            "intersection_case_count": len(jointly_timely_cases),
            "arms": jointly_matched,
            "treatment_comparisons": jointly_comparisons,
            "scope_note": "Separate same-case subset where all four arms were timely and every metered receipt reconciled.",
        },
        "role_coverage": {
            "attempts_by_recorded_kind": {
                "executor_parent_proxy": sum(a.get("kind") == "executor" for a in all_attempts),
                "advisor": sum(a.get("kind") == "advisor" for a in all_attempts),
            },
            "explicit_role_fields_present": sum(a.get("explicit_role_recorded") is True for a in all_attempts),
            "retry_flags_present": sum(a.get("retry_flag_recorded") is True for a in all_attempts),
            "retry_flags_true": sum(a.get("retry_flag_true") is True for a in all_attempts),
            "parent_executor_coverage_unknown_assignments": parent_uncovered,
            "not_recorded_by_source": ["child", "retry classification", "verification"],
            "note": "Attempt counts include every retained executor/advisor terminal receipt, including retry calls if present; the source contains no retry or child-role flag, so none are inferred.",
        },
        "call_scope": "Historical source receipts only; exporter and replay made zero provider calls.",
    }


def export(source: Path, output: Path) -> dict:
    source = Path(source)
    output = Path(output)
    if not source.is_dir():
        raise ValueError("--source must name a historical run directory")
    if output.exists():
        if not output.is_dir() or any(item.name not in ARTIFACTS or item.is_dir() or item.is_symlink()
                                      for item in output.iterdir()):
            raise ValueError("Output directory contains files not owned by this exporter")
    manifest_path = source / "manifest.json"
    manifest = _read_json(manifest_path)
    tasks = manifest.get("tasks")
    if not isinstance(tasks, list) or len(tasks) != 40:
        raise ValueError("Expected the frozen 40-family historical assignment manifest")
    task_ids = [task.get("id") for task in tasks if isinstance(task, dict)]
    if len(task_ids) != len(tasks) or any(not isinstance(task_id, str) or not task_id for task_id in task_ids):
        raise ValueError("Malformed family identifiers in source manifest")
    if len(set(task_ids)) != len(task_ids) or len({_hash_key(task_id) for task_id in task_ids}) != len(task_ids):
        raise ValueError("Duplicate family identifiers in source manifest")
    pricing, pricing_sha, zip_sha = _registered_pricing(source)
    arm_assignments = []
    for task in tasks:
        arms = task.get("arms")
        if not isinstance(arms, list) or len(set(arms)) != len(arms) or any(arm not in ARMS for arm in arms):
            raise ValueError("Malformed or duplicate task-arm assignment")
        arm_assignments.append(set(arms))
    # Manifest includes run-wide assignments, revision and price provenance but no local source path.
    provenance = {
        "schema": SCHEMA,
        "run_id": source.name,
        "study": manifest.get("study"),
        "stage": manifest.get("stage"),
        "source_revision": manifest.get("git_commit"),
        "source_sha256": manifest.get("source_sha256"),
        "manifest_sha256": _text_sha256(manifest_path.read_bytes()),
        "run_source_zip_sha256": zip_sha,
        "pricing_sha256": pricing_sha,
        "pricing_export_sha256": _sha256(_json_bytes(pricing)),
        "receipt_costs_sha256": _text_sha256(Path(receipt_costs.__file__).read_bytes()),
        "pricing_as_of": pricing.get("as_of"),
        "arms": list(ARMS),
        "assignments": len(tasks),
        "source_path_recorded": False,
        "privacy": "Task IDs, provider IDs, request IDs, prompts, payloads, patches, errors and source contents are omitted.",
    }
    rows = []
    old_billing = receipt_costs.BILLING
    try:
        receipt_costs.BILLING = pricing
        for task, assigned_arms in zip(tasks, arm_assignments):
            for arm in ARMS:
                rows.append(_source_row(source, task["id"], arm, arm in assigned_arms, manifest, pricing))
    finally:
        receipt_costs.BILLING = old_billing
    if len({(row["case_key"], row["arm"]) for row in rows}) != len(rows):
        raise ValueError("Duplicate task-arm source records")
    # Keep the historical price card for standalone replay. The checkout's estimator remains untouched.
    assignment_bytes = _jsonl_bytes(rows)
    provenance["assignments_sha256"] = _sha256(assignment_bytes)
    old_billing = receipt_costs.BILLING
    try:
        receipt_costs.BILLING = pricing
        for row in rows:
            for attempt in row.get("attempts", []):
                if not attempt["unresolved"]:
                    attempt["replayed_usd"] = _receipt_cost(attempt, pricing)
        report = replay_rows(rows, len(tasks))
    finally:
        receipt_costs.BILLING = old_billing
    output.mkdir(parents=True, exist_ok=True)
    (output / "archive-manifest.json").write_bytes(_json_bytes(provenance))
    (output / "pricing.json").write_bytes(_json_bytes(pricing))
    (output / "assignments.jsonl").write_bytes(assignment_bytes)
    (output / "report.json").write_bytes(_json_bytes(report))
    return report


def replay(archive: Path) -> dict:
    archive = Path(archive)
    manifest = _read_json(archive / "archive-manifest.json")
    if manifest.get("schema") != SCHEMA:
        raise ValueError("Unsupported archive schema")
    pricing = _read_json(archive / "pricing.json")
    if _sha256((archive / "pricing.json").read_bytes()) != manifest.get("pricing_export_sha256"):
        raise ValueError("Archive pricing snapshot checksum mismatch")
    if _text_sha256(Path(receipt_costs.__file__).read_bytes()) != manifest.get("receipt_costs_sha256"):
        raise ValueError("eval/receipt_costs.py differs from the archived calculator revision")
    assignment_path = archive / "assignments.jsonl"
    if _sha256(assignment_path.read_bytes()) != manifest.get("assignments_sha256"):
        raise ValueError("Sanitized assignment replay input checksum mismatch")
    rows = [json.loads(line) for line in assignment_path.read_text(encoding="utf-8").splitlines() if line]
    old_billing = receipt_costs.BILLING
    try:
        receipt_costs.BILLING = pricing
        for row in rows:
            for attempt in row.get("attempts", []):
                attempt["replayed_usd"] = None if attempt.get("unresolved") else _receipt_cost(attempt, pricing)
            costable = [attempt.get("replayed_usd") for attempt in row.get("attempts", [])]
            row["priced_usd"] = (sum(costable) if row.get("result_present") is True and costable and
                                  all(value is not None for value in costable) else None)
            row["priced_usd_subtotal"] = sum(value for value in costable if value is not None)
            tokens = [attempt["usage"]["input_tokens"] + attempt["usage"]["output_tokens"]
                      if type(attempt["usage"]["input_tokens"]) is int and
                      type(attempt["usage"]["output_tokens"]) is int else None
                      for attempt in row.get("attempts", [])]
            row["total_tokens"] = (sum(tokens) if row.get("result_present") is True and tokens and
                                   all(value is not None for value in tokens) else None)
            row["total_tokens_subtotal"] = sum(value for value in tokens if value is not None)
            row["receipt_complete"] = row.get("result_present") is True and bool(costable) and all(value is not None for value in costable) \
                and not row.get("rerouted") and not row.get("unresolved")
        return replay_rows(rows, manifest["assignments"])
    finally:
        receipt_costs.BILLING = old_billing


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    export_parser = sub.add_parser("export", help="sanitize and price the supplied historical run")
    export_parser.add_argument("--source", type=Path, required=True)
    export_parser.add_argument("--output", type=Path, required=True)
    replay_parser = sub.add_parser("replay", help="recalculate report from sanitized replay inputs")
    replay_parser.add_argument("--archive", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "export":
        result = export(args.source, args.output)
    else:
        result = replay(args.archive)
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
