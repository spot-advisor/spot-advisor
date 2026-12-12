from __future__ import annotations

from copy import deepcopy
from pathlib import Path

from eval.luna85 import child_cases


def test_cases_use_existing_task_fixtures_and_prepare_only_inputs(tmp_path):
    assert set(child_cases.CASES) == {"expiry-boundary", "resume-export"}
    for case, task in child_cases.CASES.items():
        folder = tmp_path / case
        brief = child_cases.prepare(case, folder)
        assert brief == {
            "goal": task.goal,
            "constraints": list(task.constraints),
            "acceptance": task.acceptance,
            "public_check": task.public_check,
        }
        assert {path.name for path in folder.iterdir()} == {Path(name).name for name in task.inputs}
        for name, content in task.inputs.items():
            assert (folder / name).read_text(encoding="utf-8") == content


def test_grade_child_rejects_changed_protected_input(tmp_path):
    folder = tmp_path / "expiry"
    child_cases.prepare("expiry-boundary", folder)
    (folder / "api.py").write_text("# changed\n", encoding="utf-8")
    result = child_cases.grade_child("expiry-boundary", folder)
    assert result == {"passed": False, "verdict": "protected_input_changed", "file": "api.py"}


def test_grade_child_uses_only_submitted_output_and_original_protected_inputs(tmp_path, monkeypatch):
    folder = tmp_path / "resume"
    child_cases.prepare("resume-export", folder)
    (folder / "rows.txt").write_text("completed export", encoding="utf-8")
    seen = {}

    def fake_grade(case, submission):
        seen.update(case=case, submission=submission)
        return {"passed": True, "verdict": "passed"}

    monkeypatch.setattr(child_cases, "_grade_submission", fake_grade)
    assert child_cases.grade_child("resume-export", folder) == {"passed": True, "verdict": "passed"}
    assert seen == {"case": "resume-export", "submission": "completed export"}


def _pair():
    return {
        "workspace_sha256": "workspace",
        "messages_sha256": "messages",
        "remaining_tools": 8,
        "elapsed_seconds": 20.0,
        "accrued_cost_usd": 0.01,
    }, {
        arm: {
            "workspace_sha256": "workspace",
            "messages_sha256": "messages",
            "remaining_tools": 8,
            "prefix_elapsed_seconds": 20.0,
            "prefix_accrued_cost_usd": 0.01,
            "elapsed_seconds": 24.0,
            "accrued_cost_usd": 0.02,
            "advice_calls": int(arm == "advice"),
            "rescue_attempts": 0,
            "grade_scope": "prefix_through_completion",
            "accepted": True,
        }
        for arm in ("solo", "advice")
    }


def test_compare_pair_accepts_matched_prefix_and_one_optional_advice():
    prefix, children = _pair()
    assert child_cases.compare_pair(prefix, children) == {"passed": True, "errors": []}


def test_compare_pair_rejects_mismatched_workspace_messages_and_tools():
    prefix, children = _pair()
    children["advice"].update(workspace_sha256="other", messages_sha256="other", remaining_tools=7)
    errors = child_cases.compare_pair(prefix, children)["errors"]
    assert "advice_workspace_sha256_differs_from_prefix" in errors
    assert "advice_messages_sha256_differs_from_prefix" in errors
    assert "advice_remaining_tools_differs_from_prefix" in errors


def test_compare_pair_fails_closed_on_missing_costs_or_reset_clock():
    prefix, children = _pair()
    missing = deepcopy(children)
    del missing["solo"]["accrued_cost_usd"]
    assert "solo_accrued_cost_usd_missing_or_invalid" in child_cases.compare_pair(prefix, missing)["errors"]
    reset = deepcopy(children)
    reset["advice"]["elapsed_seconds"] = 2.0
    assert "advice_clock_reset" in child_cases.compare_pair(prefix, reset)["errors"]
    reset_cost = deepcopy(children)
    reset_cost["solo"]["accrued_cost_usd"] = 0.005
    assert "solo_accrued_cost_reset" in child_cases.compare_pair(prefix, reset_cost)["errors"]


def test_compare_pair_rejects_extra_children_advice_rescue_and_grade_without_prefix():
    prefix, children = _pair()
    extra_child = deepcopy(children)
    extra_child["rescue"] = deepcopy(children["solo"])
    assert "children_must_be_exactly_solo_and_advice" in child_cases.compare_pair(prefix, extra_child)["errors"]

    extra_advice = deepcopy(children)
    extra_advice["advice"]["advice_calls"] = 2
    assert "advice_extra_advice_or_rescue" in child_cases.compare_pair(prefix, extra_advice)["errors"]

    rescue = deepcopy(children)
    rescue["solo"]["rescue_attempts"] = 1
    assert "solo_rescue_attempted" in child_cases.compare_pair(prefix, rescue)["errors"]

    grade_excludes_prefix = deepcopy(children)
    grade_excludes_prefix["solo"]["grade_scope"] = "completion_only"
    assert "solo_grade_excludes_prefix" in child_cases.compare_pair(prefix, grade_excludes_prefix)["errors"]


def test_controls_report_all_offline_grader_and_pair_records(monkeypatch):
    grades = {
        "expiry-boundary": {"original": False, "reference": True, "wrong_control": False},
        "resume-export": {"original": False, "reference": True, "wrong_control": False},
    }

    def fake_grade(case, submission):
        for condition, result in grades[case].items():
            if condition == "original" and submission == child_cases.CASES[case].inputs[child_cases._OUTPUT[case]]:
                return {"passed": result, "verdict": condition}
            if condition == "reference" and submission == (
                child_cases._EXPIRY_REFERENCE if case == "expiry-boundary" else child_cases.adaptive_cases.FINAL
            ):
                return {"passed": result, "verdict": condition}
            if condition == "wrong_control" and submission == (
                child_cases._EXPIRY_WRONG_ZERO if case == "expiry-boundary" else child_cases._EXPORT_DUPLICATE
            ):
                return {"passed": result, "verdict": condition}
        raise AssertionError("Unexpected fixture submission")

    monkeypatch.setattr(child_cases, "_grade_submission", fake_grade)
    result = child_cases.controls()
    assert result["passed"] is True
    assert result["live_requests"] == 0
    assert set(result["records"]) == {"expiry-boundary", "resume-export", "paired_prefix", "invalid_pair_controls"}
    assert all(not row["passed"] for row in result["records"]["invalid_pair_controls"].values())
