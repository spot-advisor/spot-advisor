import json
import zipfile
from pathlib import Path

import pytest

from eval import receipt_costs
from eval.luna85.archive22 import ARMS, _text_sha256, export, replay, replay_rows


def _json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def _source(tmp_path: Path, *, missing=(), interrupted_log=False):
    root = tmp_path / "private-source"
    revision = "revision-hash"
    manifest = {
        "study": "spot-advisor-2.2", "stage": "coding", "git_commit": "commit-hash",
        "source_sha256": revision,
        "models": {arm: ["gpt-6.2-astra" if arm == "astra_only" else "gpt-6-luna", "medium"]
                   for arm in ARMS},
        "tasks": [{"id": f"private-task-name-{i}", "arms": list(ARMS)} for i in range(40)],
    }
    _json(root / "manifest.json", manifest)
    with zipfile.ZipFile(root / "run-source.zip", "w") as archive:
        archive.writestr("eval/pricing.json", json.dumps(receipt_costs.BILLING))
    for index, task in enumerate(manifest["tasks"]):
        for arm in ARMS:
            folder = root / task["id"] / arm
            if (index, arm) in missing:
                if interrupted_log:
                    folder.mkdir(parents=True)
                    lines = [
                        {"event": "dispatch", "attempt_id": f"secret-attempt-{index}"},
                        {"event": "finished", "attempt_id": f"secret-attempt-{index}", "dispatch_possible": True},
                        {"event": "dispatch", "attempt_id": f"other-secret-attempt-{index}"},
                    ]
                    (folder / "executor-attempts.jsonl").write_text(
                        "\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
                continue
            model = manifest["models"][arm][0]
            row = {
                "task_id": task["id"], "arm": arm, "source_sha256": revision,
                "git_commit": "commit-hash", "accepted": index % 2 == 0,
                "wall_seconds": 500, "agent_seconds": 400, "verdict": "passed",
                "reroutes": [], "executor_model": model,
                "advisor_model": "gpt-6.2-astra" if arm == "spot_advisor" else None,
                "executor_attempts": [{
                    "attempt_id": f"secret-attempt-{index}-{arm}",
                    "request_id": f"secret-provider-id-{index}-{arm}",
                    "status": "completed", "model": model, "requested_model": model,
                    "usage": {"input_tokens": 100, "output_tokens": 20, "cached_input_tokens": 10,
                              "cache_write_input_tokens": 5, "reasoning_output_tokens": 2},
                    "prompt": "secret prompt text must never be exported",
                }],
                "consultations": [],
                "error": "private error details must never be exported",
            }
            if arm == "spot_advisor":
                row["consultations"] = [{"attempts": [{
                    "attempt_id": f"secret-advisor-{index}", "request_id": f"secret-advisor-id-{index}",
                    "dispatch_possible": True, "status": "ok", "model": "gpt-6.2-astra",
                    "requested_model": "gpt-6.2-astra",
                    "usage": {"input_tokens": 200, "output_tokens": 30, "cached_input_tokens": 10,
                              "cache_write_input_tokens": 0},
                    "payload": "private advice prompt",
                }]}]
            event_rows = []
            for attempt in row["executor_attempts"]:
                event_rows.extend((
                    {"event": "dispatched", "attempt_id": attempt["attempt_id"]},
                    {"event": "finished", "attempt_id": attempt["attempt_id"], "dispatch_possible": True,
                     "model": attempt["model"], "requested_model": attempt["requested_model"],
                     "status": attempt["status"], "usage": attempt["usage"]},
                ))
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "executor-attempts.jsonl").write_text(
                "\n".join(json.dumps(line) for line in event_rows) + "\n", encoding="utf-8")
            _json(folder / "result.json", row)
    return root


def test_export_and_standalone_replay_preserve_40x4_assignment_grid(tmp_path):
    source = _source(tmp_path)
    output = tmp_path / "archive"
    report = export(source, output)
    replayed = replay(output)
    assert replayed == report
    assert report["assigned_families_per_arm"] == 40
    assert all(report["all_assigned"][arm]["assigned"] == 40 for arm in ARMS)
    assert report["complete_case_exploratory_matched"]["intersection_case_count"] == 40
    assert report["all_assigned"]["spot_advisor"]["advisor_calls_dispatched"] == 40
    assert report["all_assigned"]["spot_advisor_22"]["advisor_calls_dispatched"] == 0
    assert report["role_coverage"]["attempts_by_recorded_kind"] == {
        "executor_parent_proxy": 160, "advisor": 40,
    }
    assert report["role_coverage"]["retry_flags_present"] == 0
    assert "retry classification" in report["role_coverage"]["not_recorded_by_source"]
    rows = [json.loads(line) for line in (output / "assignments.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 160
    assert len({(row["case_key"], row["arm"]) for row in rows}) == 160
    assert all(row["attempt_log"]["result_receipts_match_log_finishes"] is True for row in rows)


def test_export_redacts_identifiers_prompts_and_error_text(tmp_path):
    source = _source(tmp_path)
    output = tmp_path / "archive"
    export(source, output)
    text = "".join(path.read_text(encoding="utf-8") for path in output.iterdir() if path.is_file())
    for secret in ("private-task-name", "secret-attempt", "secret-provider-id", "private advice prompt",
                   "secret prompt text", "private error details"):
        assert secret not in text
    rows = [json.loads(line) for line in (output / "assignments.jsonl").read_text(encoding="utf-8").splitlines()]
    assert all(not {"attempt_id", "request_id", "prompt", "payload"} & set(attempt)
               for row in rows for attempt in row.get("attempts", []))
    metadata = json.loads((output / "archive-manifest.json").read_text(encoding="utf-8"))
    assert metadata["source_path_recorded"] is False
    assert metadata["source_sha256"] == "revision-hash"


def test_missing_result_and_unmatched_attempt_log_stay_unresolved(tmp_path):
    source = _source(tmp_path, missing={(3, "spot_advisor_22")}, interrupted_log=True)
    output = tmp_path / "archive"
    report = export(source, output)
    arm = report["all_assigned"]["spot_advisor_22"]
    assert arm["assigned"] == 40 and arm["missing_results"] == 1
    assert arm["api_equivalent_metered_usd_complete"] is None
    rows = [json.loads(line) for line in (output / "assignments.jsonl").read_text(encoding="utf-8").splitlines()]
    unresolved = [row for row in rows if row["arm"] == "spot_advisor_22" and row["disposition"] == "missing_result"]
    assert len(unresolved) == 1
    assert unresolved[0]["attempt_log"]["unresolved_dispatches"] == 1
    assert unresolved[0]["priced_usd"] is None and unresolved[0]["total_tokens"] is None
    assert "unmatched_dispatch_event" in unresolved[0]["unresolved"]
    assert unresolved[0]["attempt_log"]["finished_events"] == 1
    assert report["complete_case_exploratory_matched"]["intersection_case_count"] == 39
    assert report["jointly_timely_and_fully_metered"]["intersection_case_count"] == 20


def test_revision_or_duplicate_task_arm_conflict_fails_closed(tmp_path):
    source = _source(tmp_path)
    result = next(source.glob("*/luna_only/result.json"))
    row = json.loads(result.read_text(encoding="utf-8"))
    row["source_sha256"] = "wrong-revision"
    result.write_text(json.dumps(row), encoding="utf-8")
    with pytest.raises(ValueError, match="revision"):
        export(source, tmp_path / "bad-revision")


def test_replay_checks_sanitized_inputs_hash(tmp_path):
    output = tmp_path / "archive"
    export(_source(tmp_path), output)
    with (output / "assignments.jsonl").open("a", encoding="utf-8") as f:
        f.write("{}\n")
    with pytest.raises(ValueError, match="checksum"):
        replay(output)


def test_replay_rejects_duplicate_case_arm_key():
    row = {"case_key": "same", "arm": "luna_only", "assigned": True}
    with pytest.raises(ValueError, match="duplicate or malformed case-arm"):
        replay_rows([row, dict(row)], 1)


def test_text_hash_normalizes_crlf_for_cross_platform_replay():
    assert _text_sha256(b"a\r\nb\r\n") == _text_sha256(b"a\nb\n")
