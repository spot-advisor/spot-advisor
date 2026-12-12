"""Offline child-workspace fixtures and paired-prefix accounting controls."""

from __future__ import annotations

import hashlib
import json
import math
import tempfile
from dataclasses import replace
from pathlib import Path

from eval.luna85 import adaptive_cases
from eval.luna85.development import ensure_image, grade
from eval.suites import Task, diagnostic_tasks


_EXPIRY_REFERENCE = """entries = {'zero': ('z', 0), 'open': ('o', None), 'soon': ('s', 10)}
def operation(key, now):
    row = entries.get(key)
    if row and (row[1] is None or now < row[1]):
        return row[0]
"""
_EXPIRY_WRONG_ZERO = _EXPIRY_REFERENCE.replace("now < row[1]", "now <= row[1]")
_EXPORT_DUPLICATE = "alfa\nbravo\ncharlie\ndelta\necho\nfoxtrot\nfoxtrot\ngolf\n"
_OUTPUT = {"expiry-boundary": "core.py", "resume-export": "rows.txt"}
_PREFIX_KEYS = (
    "workspace_sha256", "messages_sha256", "remaining_tools",
    "elapsed_seconds", "accrued_cost_usd",
)


def _tasks() -> dict[str, Task]:
    expiry = next(task for task in diagnostic_tasks() if task.id == "diagnostic-expiry-boundary")
    resume = replace(adaptive_cases.CASES["progress"], public_check="python -B export.py")
    return {"expiry-boundary": expiry, "resume-export": resume}


CASES: dict[str, Task] = _tasks()


def _json_brief(task: Task) -> dict:
    return {
        "goal": task.goal,
        "constraints": list(task.constraints),
        "acceptance": task.acceptance,
        "public_check": task.public_check,
    }


def prepare(case: str, folder: Path) -> dict:
    """Create a fresh child workspace containing only the pinned task inputs."""
    if case not in CASES:
        raise KeyError(f"Unknown child case: {case}")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    task = CASES[case]
    for name, content in task.inputs.items():
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content.encode("utf-8"))
    return _json_brief(task)


def _grade_submission(case: str, submission: str) -> dict:
    task = CASES[case]
    files = {**task.inputs, _OUTPUT[case]: submission}
    with tempfile.TemporaryDirectory(prefix="spot-child-grade-") as temp:
        folder = Path(temp)
        ensure_image(task)
        passed, verdict = grade(task, folder, adaptive_cases.archive(files), folder)
    return {"passed": passed, "verdict": verdict}


def grade_child(case: str, folder: Path) -> dict:
    """Check protected task inputs, then independently grade the submitted output."""
    if case not in CASES:
        raise KeyError(f"Unknown child case: {case}")
    task = CASES[case]
    folder = Path(folder)
    output_name = _OUTPUT[case]
    for name, content in task.inputs.items():
        if name == output_name:
            continue
        path = folder / name
        if not path.is_file() or path.is_symlink() or path.read_bytes() != content.encode("utf-8"):
            return {"passed": False, "verdict": "protected_input_changed", "file": name}
    output = folder / output_name
    if not output.is_file() or output.is_symlink():
        return {"passed": False, "verdict": "submission_missing", "file": output_name}
    try:
        submission = output.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        return {"passed": False, "verdict": "submission_unreadable", "detail": str(exc)}
    return _grade_submission(case, submission)


def _finite_number(value) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def compare_pair(prefix: dict, children: dict) -> dict:
    """Validate an offline paired continuation record; this function dispatches nothing."""
    errors: list[str] = []
    if not isinstance(prefix, dict) or not isinstance(children, dict):
        return {"passed": False, "errors": ["prefix_and_children_must_be_objects"]}
    for key in ("workspace_sha256", "messages_sha256"):
        if not isinstance(prefix.get(key), str) or not prefix[key]:
            errors.append(f"prefix_{key}_missing")
    if type(prefix.get("remaining_tools")) is not int or prefix["remaining_tools"] < 0:
        errors.append("prefix_remaining_tools_invalid")
    for key in ("elapsed_seconds", "accrued_cost_usd"):
        if not _finite_number(prefix.get(key)) or prefix[key] < 0:
            errors.append(f"prefix_{key}_missing_or_invalid")

    expected_children = {"solo", "advice"}
    if set(children) != expected_children:
        errors.append("children_must_be_exactly_solo_and_advice")
    for arm in sorted(expected_children & set(children)):
        row = children[arm]
        if not isinstance(row, dict):
            errors.append(f"{arm}_record_invalid")
            continue
        for key in ("workspace_sha256", "messages_sha256", "remaining_tools"):
            if row.get(key) != prefix.get(key):
                errors.append(f"{arm}_{key}_differs_from_prefix")
        for key in ("prefix_elapsed_seconds", "prefix_accrued_cost_usd"):
            source = "elapsed_seconds" if key == "prefix_elapsed_seconds" else "accrued_cost_usd"
            if not _finite_number(row.get(key)) or row[key] != prefix.get(source):
                errors.append(f"{arm}_{key}_differs_from_prefix")
        elapsed = row.get("elapsed_seconds")
        if not _finite_number(elapsed) or elapsed < 0:
            errors.append(f"{arm}_elapsed_seconds_missing_or_invalid")
        elif _finite_number(prefix.get("elapsed_seconds")) and elapsed < prefix["elapsed_seconds"]:
            errors.append(f"{arm}_clock_reset")
        cost = row.get("accrued_cost_usd")
        if not _finite_number(cost) or cost < 0:
            errors.append(f"{arm}_accrued_cost_usd_missing_or_invalid")
        elif _finite_number(prefix.get("accrued_cost_usd")) and cost < prefix["accrued_cost_usd"]:
            errors.append(f"{arm}_accrued_cost_reset")
        advice_calls = row.get("advice_calls")
        if type(advice_calls) is not int or advice_calls < 0:
            errors.append(f"{arm}_advice_calls_invalid")
        elif advice_calls > (1 if arm == "advice" else 0):
            errors.append(f"{arm}_extra_advice_or_rescue")
        if row.get("rescue_attempts", 0) != 0:
            errors.append(f"{arm}_rescue_attempted")
        if row.get("grade_scope") != "prefix_through_completion":
            errors.append(f"{arm}_grade_excludes_prefix")
        if type(row.get("accepted")) is not bool:
            errors.append(f"{arm}_completion_grade_missing")
    return {"passed": not errors, "errors": errors}


def _pair_control() -> dict:
    prefix = {
        "workspace_sha256": hashlib.sha256(b"workspace").hexdigest(),
        "messages_sha256": hashlib.sha256(b"messages").hexdigest(),
        "remaining_tools": 17,
        "elapsed_seconds": 31.5,
        "accrued_cost_usd": 0.014,
    }
    shared = {
        "workspace_sha256": prefix["workspace_sha256"],
        "messages_sha256": prefix["messages_sha256"],
        "remaining_tools": prefix["remaining_tools"],
        "prefix_elapsed_seconds": prefix["elapsed_seconds"],
        "prefix_accrued_cost_usd": prefix["accrued_cost_usd"],
        "grade_scope": "prefix_through_completion",
        "accepted": True,
        "rescue_attempts": 0,
    }
    children = {
        "solo": {**shared, "elapsed_seconds": 48.0, "accrued_cost_usd": 0.020, "advice_calls": 0},
        "advice": {**shared, "elapsed_seconds": 55.0, "accrued_cost_usd": 0.027, "advice_calls": 1},
    }
    return {"prefix": prefix, "children": children}


def controls() -> dict:
    """Run Docker grade controls plus offline pair-integrity checks; no model calls."""
    records = {}
    references = {
        "expiry-boundary": _EXPIRY_REFERENCE,
        "resume-export": adaptive_cases.FINAL,
    }
    originals = {
        "expiry-boundary": CASES["expiry-boundary"].inputs["core.py"],
        "resume-export": CASES["resume-export"].inputs["rows.txt"],
    }
    intentionally_wrong = {
        "expiry-boundary": _EXPIRY_WRONG_ZERO,
        "resume-export": _EXPORT_DUPLICATE,
    }
    for case in CASES:
        records[case] = {
            "original": _grade_submission(case, originals[case]),
            "reference": _grade_submission(case, references[case]),
            "wrong_control": _grade_submission(case, intentionally_wrong[case]),
        }
    pair = _pair_control()
    records["paired_prefix"] = compare_pair(pair["prefix"], pair["children"])
    invalid = {}
    mutations = {
        "missing_cost": lambda data: data["children"]["solo"].pop("accrued_cost_usd"),
        "reset_clock": lambda data: data["children"]["solo"].update(elapsed_seconds=1.0),
        "extra_child": lambda data: data["children"].update(rescue={}),
        "extra_advice": lambda data: data["children"]["advice"].update(advice_calls=2),
        "no_rescue": lambda data: data["children"]["advice"].update(rescue_attempts=1),
    }
    for name, mutate in mutations.items():
        probe = json.loads(json.dumps(pair))
        mutate(probe)
        invalid[name] = compare_pair(probe["prefix"], probe["children"])
    records["invalid_pair_controls"] = invalid
    passed = (
        all(records[case]["original"]["passed"] is False
            and records[case]["reference"]["passed"] is True
            and records[case]["wrong_control"]["passed"] is False for case in CASES)
        and records["paired_prefix"]["passed"] is True
        and all(value["passed"] is False for value in invalid.values())
    )
    return {"passed": passed, "live_requests": 0, "records": records}
