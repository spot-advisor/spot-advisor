"""Regression controls for the matched-study budget, blinding and release rules."""

import hashlib
import json
import math
import os
import queue
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from eval.peer251 import meter
from eval.peer251.controls import repair_controls_pass
from eval.peer251.clients import is_review
from eval.peer251.episode import tool_schema, validate_review_submission
from eval.peer251.register import assign
from eval.peer251.report import qualified_repair
from eval.peer251.score import binomial_lower, mcnemar, paired_lower, ratio, score
from eval.peer251.sources import verify
from eval.peer251.serial import evaluation_lock
from eval.peer251.study import pilot_forecast
from eval.peer251.subroute import provider_id
from eval.peer251.verifier import assess_results


def test_peer_review_requires_a_check_and_a_summary():
    with pytest.raises(ValueError, match="shell"):
        validate_review_submission({"review_summary": "checked"}, True, False)
    with pytest.raises(ValueError, match="Summarize"):
        validate_review_submission({}, True, True)
    validate_review_submission(
        {"review_summary": "Verified the finding in the source."}, True, True
    )
    validate_review_submission({}, False, False)
    submit = next(
        tool for tool in tool_schema("repair", True, True) if tool["name"] == "submit"
    )
    assert submit["parameters"]["required"] == ["review_summary"]
    assert is_review("1. Major: the change skips an empty value.\nVerdict: revise.")
    assert is_review("No significant issues were found.")
    assert not is_review("Not logged in. I could not review the repository.")


def test_canary_controls_preserve_existing_records_and_honor_output(tmp_path, monkeypatch):
    from eval.peer251 import repair_canary

    existing = tmp_path / "controls.json"
    existing.write_bytes(b"original control\n")
    with pytest.raises(FileExistsError, match="new --output"):
        repair_canary.controls.__wrapped__(tmp_path)
    assert existing.read_bytes() == b"original control\n"
    seen = []

    def controls(folder):
        seen.append(folder)
        return {"reference": True, "empty": False, "reference_check": {"tests": 12}}

    monkeypatch.setattr(repair_canary, "controls", controls)
    monkeypatch.setattr(sys, "argv", ["repair_canary", "controls", "--output", str(tmp_path / "new")])
    assert repair_canary.main() == 0 and seen == [tmp_path / "new"]


def test_oracle_profile_pins_the_permitted_model(tmp_path, monkeypatch):
    from eval.peer251 import clients

    monkeypatch.setattr(clients, "VENDOR", tmp_path)
    monkeypatch.setattr(clients, "check_peer", lambda _: tmp_path)
    package = tmp_path / "vendor/node_modules/@steipete/oracle"
    package.mkdir(parents=True)
    (package / "package.json").write_text('{"version":"0.23.1"}', encoding="utf-8")
    calls = []

    def run(command, env, cwd, timeout, stdin=None):
        calls.append(command)
        if "--write-output" in command:
            Path(command[command.index("--write-output") + 1]).write_text(
                "0", encoding="utf-8"
            )
        return "preview"

    monkeypatch.setattr(clients, "run", run)
    folder = tmp_path / "oracle-run"
    assert (
        clients.consult(
            "oracle", "What is len([])?", "http://127.0.0.1/v1", folder, meter.TERRA
        )
        == "0"
    )
    assert all(command[command.index("--model") + 1] == "gpt-5.6" for command in calls)
    config = json.loads((folder / "oracle-home/config.json").read_bytes())
    assert config["modelOverrides"]["gpt-5.6"]["apiModel"] == meter.TERRA
    assert config["modelOverrides"]["gpt-5.6"]["reasoning"]["effort"] == "high"


def test_verifier_requires_every_named_test_and_a_consistent_reward():
    required = {"fail_to_pass": {"fix"}, "pass_to_pass": {"baseline"}}
    both_pass = [
        {"name": "fix", "status": "PASSED"},
        {"name": "baseline", "status": "PASSED"},
    ]
    matched, verdict = assess_results(both_pass, required, 0, "1")
    assert verdict == "passed" and matched["pass_to_pass"]["missing"] == 0
    complete_failure = [both_pass[0], {"name": "baseline", "status": "FAILED"}]
    assert assess_results(complete_failure, required, 1, "0")[1] == "verifier_failed"
    assert (
        assess_results(both_pass[:1], required, 1, "0")[1] == "verifier_no_test_results"
    )
    assert (
        assess_results([{"status": "PASSED"}], required, 1, "0")[1]
        == "verifier_no_test_results"
    )
    assert assess_results(both_pass, required, 1, "0")[1] == "verifier_no_test_results"


def test_study_lock_blocks_a_second_process_and_releases(tmp_path, monkeypatch):
    from eval.peer251 import serial

    monkeypatch.setattr(serial, "ROOT", tmp_path)
    script = (
        "from pathlib import Path; from eval.peer251 import serial; "
        "import sys; serial.ROOT=Path(sys.argv[1]); "
        "lock=serial.evaluation_lock(); lock.__enter__(); lock.__exit__(None,None,None)"
    )
    with evaluation_lock():
        blocked = subprocess.run(
            [sys.executable, "-c", script, str(tmp_path)], capture_output=True
        )
        assert blocked.returncode != 0 and b"already running" in blocked.stderr
    available = subprocess.run([sys.executable, "-c", script, str(tmp_path)])
    assert available.returncode == 0


def test_seal_rejects_unqualified_grader_before_writing_results(tmp_path, monkeypatch):
    from eval.peer251 import study

    family = {"family": "example", "domain": "repair"}
    monkeypatch.setattr(study, "proof", lambda *_: [family])
    monkeypatch.setattr(study, "VENDOR", tmp_path)
    folder = tmp_path / "episodes/example/solo"
    folder.mkdir(parents=True)
    grade = {
        "family": "example",
        "output_sha256": "unused",
        "success": False,
        "verdict": "verifier_no_test_results",
    }
    grade_path = folder / "grade.json"
    grade_path.write_text(json.dumps(grade), encoding="utf-8")
    episode = {
        "closed": True,
        "arm": "solo",
        "attempts": ["recorded"],
        "grade_sha256": hashlib.sha256(grade_path.read_bytes()).hexdigest(),
    }
    (folder / "episode.json").write_text(json.dumps(episode), encoding="utf-8")
    with pytest.raises(ValueError, match="qualified outcome"):
        study.seal(tmp_path, tmp_path / "approval.json")
    assert not (tmp_path / "main-seal.json").exists()
    assert not (tmp_path / "main-score.json").exists()


def test_family_stops_before_next_arm_when_grader_is_unqualified(tmp_path, monkeypatch):
    from eval.peer251 import study

    family = {
        "family": "example",
        "domain": "repair",
        "arms": ["solo", "spot", "oracle"],
        "secondary_arms": [],
    }
    monkeypatch.setattr(study, "proof", lambda *_: [family])
    calls = []

    def execute(family_id, arm, folder, **_):
        calls.append(arm)
        folder.mkdir(parents=True)
        grade = {"verdict": "verifier_no_test_results"}
        grade_path = folder / "grade.json"
        grade_path.write_text(json.dumps(grade), encoding="utf-8")
        return {
            "closed": True,
            "arm": arm,
            "grade_sha256": hashlib.sha256(grade_path.read_bytes()).hexdigest(),
        }

    monkeypatch.setattr(study, "execute", execute)
    with pytest.raises(ValueError, match="qualified outcome"):
        study.run_family(
            tmp_path, tmp_path / "approval", "main", "example", tmp_path, False
        )
    assert calls == ["solo"]


def test_family_stops_on_unknown_receipt_and_resumes_without_a_retry(tmp_path, monkeypatch):
    from eval.peer251 import study

    family = {
        "family": "example",
        "domain": "repair",
        "arms": ["solo", "spot", "oracle"],
        "secondary_arms": [],
    }
    monkeypatch.setattr(study, "proof", lambda *_: [family])
    monkeypatch.setattr(study, "selected_grade", lambda *_: None)
    monkeypatch.setattr(study, "VENDOR", tmp_path)
    calls = []

    def execute(family_id, arm, folder, **_):
        calls.append(arm)
        folder.mkdir(parents=True)
        db = meter.Ledger(tmp_path / "ledger.db")
        tag = db.reserve("main", f"{family_id}/{arm}/executor", meter.LUNA, "max", 1000, 32768)
        db.db.close()
        episode = {
            "closed": True,
            "arm": arm,
            "attempts": [tag],
            "opportunities": 0,
            "first_action": "shell",
        }
        (folder / "actions.json").write_text(
            json.dumps([{"action": {"action": "shell"}, "observation": {}}]),
            encoding="utf-8",
        )
        (folder / "episode.json").write_text(json.dumps(episode), encoding="utf-8")
        return episode

    monkeypatch.setattr(study, "execute", execute)
    with pytest.raises(ValueError, match="unsettled provider receipt"):
        study.run_family(tmp_path, tmp_path / "approval", "main", "example", tmp_path, False)
    assert calls == ["solo"]
    db = meter.Ledger(tmp_path / "ledger.db")
    tag = db.rows()[0]["id"]
    assert db.rows()[0]["paid"] is None
    db.settle(tag, {**receipt("a"), "model": meter.LUNA, "effort": "max", "output_cap": 32768})
    db.db.close()
    with pytest.raises(ValueError, match="unsettled provider receipt"):
        study.run_family(tmp_path, tmp_path / "approval", "main", "example", tmp_path, False)
    assert calls == ["solo", "spot"]


def test_settled_terminal_failure_is_recorded_once_before_next_assigned_arm(tmp_path, monkeypatch):
    from eval.peer251 import study

    family = {"family": "example", "domain": "repair", "arms": ["solo", "spot", "oracle"], "secondary_arms": []}
    monkeypatch.setattr(study, "proof", lambda *_: [family])
    monkeypatch.setattr(study, "selected_grade", lambda *_: None)
    monkeypatch.setattr(study, "VENDOR", tmp_path)
    calls = []

    def execute(family_id, arm, folder, **_):
        calls.append(arm)
        folder.mkdir(parents=True)
        db = meter.Ledger(tmp_path / "ledger.db")
        tag = db.reserve("main", f"{family_id}/{arm}/executor", meter.LUNA, "max", 1000, 32768)
        incomplete = arm == "solo"
        native = {**receipt("a"), "model": meter.LUNA, "effort": "max", "output_cap": 32768,
                  "provider_id": "resp_" + f"{len(calls):040x}",
                  "status": "incomplete" if incomplete else "completed"}
        db.settle(tag, native)
        db.db.close()
        episode = {"closed": True, "arm": arm, "attempts": [tag], "opportunities": 0,
                   "first_action": "" if incomplete else "shell",
                   "terminal_status": "incomplete" if incomplete else "completed",
                   "error": "incomplete" if incomplete else None}
        trace = [] if incomplete else [{"action": {"action": "shell"}, "observation": {}}]
        (folder / "actions.json").write_text(json.dumps(trace), encoding="utf-8")
        (folder / "episode.json").write_text(json.dumps(episode), encoding="utf-8")
        return episode

    monkeypatch.setattr(study, "execute", execute)
    study.run_family(tmp_path, tmp_path / "approval", "main", "example", tmp_path, False)
    assert calls == ["solo", "spot", "oracle"]


def test_formal_episode_rejects_an_unmatched_advisor_model(tmp_path, monkeypatch):
    from eval.peer251 import study

    monkeypatch.setattr(study, "VENDOR", tmp_path)
    db = meter.Ledger(tmp_path / "ledger.db")
    executor = db.reserve("main", "example/spot/executor", meter.LUNA, "max", 1000, 32768)
    advisor = db.reserve("main", "example/spot/advisor", meter.TERRA, "high", 1000, 8192)
    db.settle(executor, {**receipt("a"), "model": meter.LUNA, "effort": "max", "output_cap": 32768})
    db.settle(advisor, receipt("b"))
    db.db.close()
    episode = {"attempts": [executor, advisor], "opportunities": 1}
    with pytest.raises(ValueError, match="assigned route"):
        study.require_episode_receipts("main", "example", "spot", episode, meter.ASTRA)
    study.require_episode_receipts("main", "example", "spot", episode, meter.TERRA)


def test_regrade_selection_preserves_the_episode_and_checks_its_digest(tmp_path):
    from eval.peer251.study import selected_grade

    family = {"family": "example", "domain": "repair"}
    episode = {
        "family": "example",
        "domain": "repair",
        "output_sha256": "patch-digest",
        "elapsed_seconds": 20,
        "first_action": "shell",
        "success": False,
    }
    original = {
        "family": "example",
        "output_sha256": "patch-digest",
        "success": False,
        "verdict": "verifier_no_test_results",
    }
    (tmp_path / "grade.json").write_text(json.dumps(original), encoding="utf-8")
    episode["grade_sha256"] = hashlib.sha256(
        (tmp_path / "grade.json").read_bytes()
    ).hexdigest()
    with pytest.raises(ValueError, match="qualified outcome"):
        selected_grade(tmp_path, episode, family)

    grade_path = tmp_path / "regrades/one/grade.json"
    grade_path.parent.mkdir(parents=True)
    grade_path.write_text(
        json.dumps({**original, "success": True, "verdict": "passed"}), encoding="utf-8"
    )
    selection = {
        "path": grade_path.relative_to(tmp_path).as_posix(),
        "sha256": hashlib.sha256(grade_path.read_bytes()).hexdigest(),
    }
    (tmp_path / "regrade-selection.json").write_text(
        json.dumps(selection), encoding="utf-8"
    )
    chosen, adjusted, success = selected_grade(tmp_path, episode, family)
    assert chosen == grade_path.resolve() and success and adjusted["success"]
    assert (
        episode["success"] is False
        and json.loads((tmp_path / "grade.json").read_bytes()) == original
    )
    grade_path.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="Selected regrade changed"):
        selected_grade(tmp_path, episode, family)


def test_pilot_forecast_rejects_incomplete_or_inconsistent_test_results():
    counts = {
        "exit": 1,
        "reward": "0",
        "matched_tests": {
            "fail_to_pass": {"assigned": 1, "passed": 1, "failed": 0},
            "pass_to_pass": {"assigned": 172, "passed": 163, "failed": 0},
        },
    }
    assert not qualified_repair("verifier_failed", counts)
    counts["matched_tests"]["pass_to_pass"] = {
        "assigned": 172,
        "passed": 171,
        "failed": 1,
    }
    assert qualified_repair("verifier_failed", counts)
    assert not qualified_repair("passed", counts)


def test_recorded_incomplete_pilot_reports_patch_without_delivery(tmp_path):
    """Replay the actual interrupted pilot without making another paid request."""
    from eval.peer251 import report

    source = (
        Path(__file__).resolve().parents[1]
        / "eval/results/peer251/continuation-20261130/supplementary-pilot-approval/human-workflow/incomplete-run"
    )
    record = json.loads((source / "receipts.json").read_bytes())
    episode = json.loads((source / "episode.json").read_bytes())
    grade = json.loads((source / "grade.json").read_bytes())
    run = "native-repair-second-opinion-astra"
    attempts = []
    for item in record["receipts"]:
        receipt = {k: v for k, v in item.items() if k not in {"dispatch_id", "role", "usd"}}
        amount = meter.charge(receipt["model"], receipt["usage"])
        attempts.append({"id": item["dispatch_id"], "client": run + "/" + item["role"],
                         "requested_model": receipt["model"], "requested_effort": receipt["effort"],
                         "receipt": receipt, "settled_nano_usd": amount, "reserved_nano_usd": amount})
    episode.update(run=run, observed_grade=episode.pop("success"),
                   patch_passed=grade["success"], grade_qualified=True)
    data = {"delivery_reporting_version": 1, "executor_output_ceiling": 32768,
            "attempts": attempts, "episodes": [episode],
            "repair_canaries": [], "advisor_calibrations": [], "forecast_advisor_model": meter.ASTRA,
            "formal_assigned": 0, "formal_scored": 0}
    (tmp_path / "pilot.json").write_text(json.dumps(data), encoding="utf-8")
    result = report.replay(tmp_path)
    row = result["episodes"][0]
    assert row["patch_passed"] is True
    assert row["terminal_status"] == "incomplete"
    assert row["submitted"] is False and row["delivered_success"] is False
    assert row["human_handoff"] is None
    assert row["known_receipts"] == 24 and row["unknown_receipts"] == 0
    assert row["projected_additional_executor_headroom_usd"] > 0
    assert result["formal_scored"] == 0
    assert "repair/second-opinion" in result["forecast"]["secondary"]["missing_pilot_cells"]


def test_frozen_bundle_replay_rejects_tampering_and_path_traversal(tmp_path):
    import io
    import tarfile

    bundle = tmp_path / "frozen.tar.gz"
    with tarfile.open(bundle, "w:gz") as archive:
        item = tarfile.TarInfo("../escape")
        item.size = 1
        archive.addfile(item, io.BytesIO(b"x"))
    checker = tmp_path / "checker.py"
    checker.write_text("print('{}')", encoding="utf-8")
    record = tmp_path / "frozen-inputs.json"
    metadata = {"bundle": bundle.name, "bundle_sha256": "0" * 64, "files": 1, "packets": {}}
    record.write_text(json.dumps(metadata), encoding="utf-8")
    command = [sys.executable, "-B", "-m", "eval.peer251.replay_frozen_bundle", str(record), "--checker", str(checker)]
    rejected = subprocess.run(command, capture_output=True, encoding="utf-8")
    assert rejected.returncode != 0 and "checksum mismatch" in rejected.stderr
    metadata["bundle_sha256"] = hashlib.sha256(bundle.read_bytes()).hexdigest()
    record.write_text(json.dumps(metadata), encoding="utf-8")
    rejected = subprocess.run(command, capture_output=True, encoding="utf-8")
    assert rejected.returncode != 0 and "Unsafe" in rejected.stderr


@pytest.mark.parametrize(
    ("event_type", "details", "status", "reason"),
    [
        ("response.incomplete", {"incomplete_details": {"reason": "max_output_tokens"}}, "incomplete", "max_output_tokens"),
        ("response.failed", {"error": {"code": "server_error"}}, "failed", "server_error"),
    ],
)
def test_terminal_response_never_executes_partial_tool_call_or_retries(
    monkeypatch, event_type, details, status, reason
):
    from eval.peer251 import clients

    terminal = {"type": event_type, "response": {"id": "resp_" + "a" * 24, "status": status,
                "output": [{"type": "function_call", "name": "shell", "arguments": '{"command":"partial'}],
                **details}}
    calls = []

    class Stream:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def __iter__(self):
            yield b'data: {"type":"response.output_text.delta","delta":"partial"}\n'
            yield b"data: " + json.dumps(terminal).encode() + b"\n"

    monkeypatch.setattr(clients.urllib.request, "urlopen", lambda *args, **kwargs: calls.append(args) or Stream())
    with pytest.raises(clients.TerminalResponseError) as exc:
        clients.responses("http://127.0.0.1/v1", meter.LUNA, "task", "instruction", tools=[{}])
    assert len(calls) == 1
    assert (exc.value.status, exc.value.reason, exc.value.provider_id) == (status, reason, "resp_" + "a" * 24)


def test_episode_preserves_patch_endpoint_but_reports_incomplete_delivery(tmp_path, monkeypatch):
    from contextlib import contextmanager
    from eval.peer251 import clients, episode

    calls = []
    monkeypatch.setattr(episode, "cases", lambda: [{"family": "pilot", "question": "Find the source."}])
    monkeypatch.setattr(episode, "verify", lambda *_: True)

    @contextmanager
    def metered(*args, **kwargs):
        yield "http://127.0.0.1/v1", [{"tag": "attempt"}]

    def incomplete(*args, **kwargs):
        calls.append(1)
        raise clients.TerminalResponseError("incomplete", "max_output_tokens", "resp_" + "a" * 24)

    monkeypatch.setattr(episode, "metered_client", metered)
    monkeypatch.setattr(episode, "responses", incomplete)
    result = episode.execute.__wrapped__("pilot", "solo", tmp_path / "episode", index=object())
    assert calls == [1]
    assert result["success"] is True and result["artifact_passed"] is True
    assert result["patch_passed"] is None and result["terminal_status"] == "incomplete"
    assert result["terminal_reason"] == "max_output_tokens" and result["terminal_provider_id"] == "resp_" + "a" * 24
    assert result["submitted"] is False and result["delivered_success"] is False
    assert result["human_handoff"] is None


@pytest.mark.parametrize("dispatched", [False, True])
def test_advisor_failure_stops_only_when_a_request_may_have_been_paid(tmp_path, monkeypatch, dispatched):
    from contextlib import contextmanager
    from eval.peer251 import episode

    audits = {}
    calls = []
    monkeypatch.setattr(episode, "cases", lambda: [{"family": "pilot", "question": "Find the source."}])
    monkeypatch.setattr(episode, "verify", lambda *_: True)

    @contextmanager
    def metered(_ledger, _bucket, client, _model, **kwargs):
        audit = [{"tag": "executor"}] if client.endswith("/executor") else []
        audits[client.split("/")[-1]] = audit
        yield "http://127.0.0.1/v1", audit

    def execute(*args, **kwargs):
        calls.append(1)
        return json.dumps({"action": "consult", "question": "Which source?", "evidence": "two choices"}
                          if len(calls) == 1 else {"action": "submit", "answer": "ok"})

    def consult(*args, **kwargs):
        if dispatched:
            audits["advisor"].append({"tag": "advisor"})
        raise RuntimeError("peer did not return a usable response")

    monkeypatch.setattr(episode, "metered_client", metered)
    monkeypatch.setattr(episode, "responses", execute)
    monkeypatch.setattr(episode, "consult", consult)
    result = episode.execute.__wrapped__("pilot", "spot", tmp_path / "episode", index=object())
    if dispatched:
        assert len(calls) == 1 and result["submitted"] is False and result["delivered_success"] is False
        assert result["terminal_status"] == "error" and "advisor" in result["attempts"]
    else:
        assert len(calls) == 2 and result["submitted"] is True and result["delivered_success"] is True
        assert result["terminal_status"] == "completed" and result["error"] is None


def test_delivery_gate_does_not_promote_on_missing_or_regressed_outcomes():
    from eval.peer251.delivery import delivery_fields, delivery_summary, paired_delivery_gate

    families = ["one", "two"]
    rows = [
        {"family": "one", "arm": "tier", "delivered_success": True, "human_handoff": None},
        {"family": "one", "arm": "fixed", "delivered_success": True, "human_handoff": None},
        {"family": "two", "arm": "tier", "delivered_success": False, "human_handoff": None},
        {"family": "two", "arm": "fixed", "delivered_success": True, "human_handoff": None},
    ]
    gate = paired_delivery_gate(rows, "tier", "fixed", families)
    assert gate["pass"] is False and gate["losses"] == 1
    assert paired_delivery_gate(rows[:-1], "tier", "fixed", families)["pass"] is None
    summary = delivery_summary(rows, ["tier"])["tier"]
    assert summary["handoff_unknown"] == 2 and summary["delivered_handoff_free_recorded"] == 0
    unknown = delivery_fields({"success": True, "submitted": True, "error": None, "terminal_status": "unknown"},
                              [{"status": "completed"}])
    assert unknown["delivered_success"] is None and unknown["human_handoff"] is None
    with pytest.raises(ValueError, match="Duplicate"):
        paired_delivery_gate([*rows, rows[0]], "tier", "fixed", families)


def test_main_seal_freezes_delivery_outcomes_before_confirmation(tmp_path, monkeypatch):
    from eval.peer251 import study

    vendor = tmp_path / "vendor"
    vendor.mkdir()
    monkeypatch.setattr(study, "VENDOR", vendor)
    monkeypatch.setattr(study, "proof", lambda *_: [{"family": "example", "domain": "repair"}])
    (tmp_path / "registration.json").write_text("{}", encoding="utf-8")
    ledger = meter.Ledger(vendor / "ledger.db")
    for index, arm in enumerate(("solo", "spot", "oracle")):
        folder = tmp_path / "episodes" / "example" / arm
        folder.mkdir(parents=True)
        patch = b"verified patch"
        (folder / "model.patch").write_bytes(patch)
        digest = hashlib.sha256(patch).hexdigest()
        grade = {"family": "example", "output_sha256": digest, "success": True, "verdict": "passed"}
        (folder / "grade.json").write_text(json.dumps(grade), encoding="utf-8")
        (folder / "actions.json").write_text(json.dumps([{"action": {"action": "shell"}}]), encoding="utf-8")
        tag = ledger.reserve("main", f"example/{arm}/executor", meter.LUNA, "max", 1000, 32768)
        incomplete = arm == "spot"
        native = {**receipt("a"), "model": meter.LUNA, "effort": "max",
                  "provider_id": "resp_" + f"{index + 1:040x}",
                  "status": "incomplete" if incomplete else "completed", "output_cap": 32768}
        ledger.settle(tag, native)
        episode = {"family": "example", "domain": "repair", "arm": arm, "closed": True,
                   "success": True, "artifact_passed": True, "patch_passed": True,
                   "terminal_status": "incomplete" if incomplete else "completed",
                   "submitted": not incomplete, "error": "incomplete" if incomplete else None,
                   "delivered_success": not incomplete, "human_handoff": None,
                   "first_action": "shell", "elapsed_seconds": 10, "opportunities": 0,
                   "attempts": [tag], "output_sha256": digest,
                   "grade_sha256": hashlib.sha256((folder / "grade.json").read_bytes()).hexdigest()}
        (folder / "episode.json").write_text(json.dumps(episode), encoding="utf-8")
    ledger.db.close()
    study.seal(tmp_path, tmp_path / "approval.json")
    seal = json.loads((tmp_path / "main-seal.json").read_bytes())
    delivery = json.loads((tmp_path / "main-delivery.json").read_bytes())
    assert seal["grades"]["main-delivery.json"] == hashlib.sha256((tmp_path / "main-delivery.json").read_bytes()).hexdigest()
    assert delivery["spot_vs_oracle"]["pass"] is False
    assert delivery["outcomes"]["spot"]["handoff_unknown"] == 1


def test_quiet_pilot_forecast_requires_a_metered_advisor_calibration(
    tmp_path, monkeypatch
):
    from eval.peer251 import report

    def record(key, client, model, provider):
        native = {
            **receipt(provider),
            "model": model,
            "effort": "max" if model == meter.LUNA else "high",
        }
        return {
            "id": key,
            "client": client,
            "requested_model": model,
            "requested_effort": "max" if model == meter.LUNA else "high",
            "receipt": native,
            "settled_nano_usd": meter.charge(model, native["usage"]),
            "reserved_nano_usd": meter.charge(model, native["usage"]),
        }

    attempts = [
        record("quiet", "native-lookup-spot/executor", meter.LUNA, "a"),
        record("cal-luna", "calibration-terra-spot/executor", meter.LUNA, "b"),
        record("cal-advisor", "calibration-terra-spot/advisor", meter.TERRA, "c"),
    ]
    episode = {
        "run": "native-lookup-spot",
        "family": "pilot",
        "domain": "lookup",
        "arm": "spot",
        "closed": True,
        "error": None,
        "observed_grade": True,
        "grade_qualified": True,
        "opportunities": 0,
        "first_action": "search",
        "elapsed_seconds": 10,
        "attempts": ["quiet"],
    }
    calibration = {
        "run": "calibration-terra-spot",
        "family": "canary",
        "arm": "spot",
        "success": True,
        "tests": 12,
        "elapsed_seconds": 20,
        "advisor_opportunities": 1,
        "advisor_returned": True,
        "attempts": ["cal-luna", "cal-advisor"],
    }
    data = {
        "attempts": attempts,
        "episodes": [episode],
        "repair_canaries": [],
        "advisor_calibrations": [calibration],
        "forecast_advisor_model": meter.TERRA,
        "formal_assigned": 0,
        "formal_scored": 0,
    }
    path = tmp_path / "pilot.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    captured = []
    monkeypatch.setattr(
        report, "pilot_forecast", lambda rows, _: captured.extend(rows) or {}
    )
    result = report.replay(tmp_path)
    assert result["advisor_calibrations"][0]["qualified"]
    expected = (
        attempts[0]["settled_nano_usd"] + 5 * attempts[2]["settled_nano_usd"]
    ) / meter.SCALE
    assert captured[0]["usd"] == pytest.approx(expected)
    data["delivery_reporting_version"] = 1
    data["executor_output_ceiling"] = 32768
    episode["submitted"] = True
    path.write_text(json.dumps(data), encoding="utf-8")
    captured.clear()
    delivered = report.replay(tmp_path)
    headroom = (32768 - attempts[0]["receipt"]["usage"]["output_tokens"]) * 0.5 / 1_000_000
    assert captured[0]["usd"] == pytest.approx(expected + headroom)
    assert delivered["episodes"][0]["delivered_success"] is True
    data.pop("delivery_reporting_version")
    data.pop("executor_output_ceiling")
    expensive = record("pilot-advisor", "native-lookup-spot/advisor", meter.TERRA, "d")
    u = expensive["receipt"]["usage"]
    u["output_tokens"] += 200
    u["total_tokens"] = u["input_tokens"] + u["output_tokens"]
    expensive["settled_nano_usd"] = meter.charge(meter.TERRA, u)
    expensive["reserved_nano_usd"] = expensive["settled_nano_usd"]
    data["attempts"].append(expensive)
    data["episodes"][0]["attempts"].append("pilot-advisor")
    data["episodes"][0]["opportunities"] = 1
    path.write_text(json.dumps(data), encoding="utf-8")
    captured.clear()
    report.replay(tmp_path)
    expected = (
        attempts[0]["settled_nano_usd"] + 6 * expensive["settled_nano_usd"]
    ) / meter.SCALE
    assert captured[0]["usd"] == pytest.approx(expected)
    data["attempts"].pop()
    data["episodes"][0]["attempts"].pop()
    data["episodes"][0]["opportunities"] = 0
    data["episodes"][0]["error"] = "RuntimeError: interrupted stream"
    path.write_text(json.dumps(data), encoding="utf-8")
    captured.clear()
    report.replay(tmp_path)
    assert captured == []
    data["episodes"][0]["error"] = None
    data["attempts"][0]["receipt"]["effort"] = "medium"
    path.write_text(json.dumps(data), encoding="utf-8")
    captured.clear()
    report.replay(tmp_path)
    assert captured == []
    data["attempts"][0]["receipt"]["effort"] = "max"
    data["advisor_calibrations"][0]["advisor_returned"] = False
    path.write_text(json.dumps(data), encoding="utf-8")
    captured.clear()
    report.replay(tmp_path)
    assert captured == []
    data["advisor_calibrations"][0]["advisor_returned"] = True
    data["forecast_advisor_model"] = meter.ASTRA
    path.write_text(json.dumps(data), encoding="utf-8")
    captured.clear()
    assert not report.replay(tmp_path)["advisor_calibrations"][0]["qualified"]
    assert captured == []  # Historical Terra advice cannot forecast an Astra arm.


def test_policy_forecast_uses_its_registered_effective_model(tmp_path, monkeypatch):
    from eval.peer251 import report

    def record(tag, client, model, provider):
        native = {**receipt(provider), "model": model, "effort": "max" if model == meter.LUNA else "high"}
        amount = meter.charge(model, native["usage"])
        return {"id": tag, "client": client, "requested_model": model,
                "requested_effort": native["effort"], "receipt": native,
                "settled_nano_usd": amount, "reserved_nano_usd": amount}

    attempts = [
        record("exec", "native-policy/executor", meter.LUNA, "a"),
        record("advisor", "native-policy/advisor", meter.SOL, "b"),
        record("cal-exec", "calibration-sol-spot-tiered/executor", meter.LUNA, "c"),
        record("cal-advisor", "calibration-sol-spot-tiered/advisor", meter.SOL, "d"),
    ]
    episode = {"run": "native-policy", "family": "pilot", "domain": "repair", "arm": "spot-tiered",
               "advisor_model": meter.SOL, "tier_kind": "tool_choice", "closed": True, "error": None,
               "observed_grade": True, "grade_qualified": True, "opportunities": 1,
               "first_action": "shell", "elapsed_seconds": 10, "attempts": ["exec", "advisor"]}
    calibration = {"run": "calibration-sol-spot-tiered", "family": "canary", "arm": "spot-tiered",
                   "advisor_model": meter.SOL, "tier_kind": "tool_choice", "success": True,
                   "tests": 12, "elapsed_seconds": 20, "advisor_opportunities": 1,
                   "advisor_returned": True, "advisor_output_sha256": "a" * 64,
                   "attempts": ["cal-exec", "cal-advisor"]}
    data = {"attempts": attempts, "episodes": [episode], "repair_canaries": [],
            "advisor_calibrations": [calibration], "forecast_advisor_model": meter.ASTRA,
            "formal_assigned": 0, "formal_scored": 0}
    path = tmp_path / "pilot.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    captured = []
    monkeypatch.setattr(report, "pilot_forecast", lambda rows, _: captured.extend(rows) or {})
    assert report.replay(tmp_path)["advisor_calibrations"][0]["qualified"]
    assert len(captured) == 1 and captured[0]["arm"] == "spot-tiered"
    fixed = json.loads(json.dumps(data))
    fixed["episodes"][0].update(arm="spot", advisor_model=meter.ASTRA, tier_kind=None)
    fixed["advisor_calibrations"][0].update(
        arm="spot", run="calibration-astra-spot", advisor_model=meter.ASTRA, tier_kind=None
    )
    for row in fixed["attempts"]:
        if row["client"].startswith("calibration-sol-spot-tiered/"):
            row["client"] = row["client"].replace("calibration-sol-spot-tiered/", "calibration-astra-spot/")
        if row["client"].endswith("/advisor"):
            row["requested_model"] = row["receipt"]["model"] = meter.ASTRA
            row["settled_nano_usd"] = meter.charge(meter.ASTRA, row["receipt"]["usage"])
            row["reserved_nano_usd"] = row["settled_nano_usd"]
    path.write_text(json.dumps(fixed), encoding="utf-8")
    captured.clear()
    assert report.replay(tmp_path)["advisor_calibrations"][0]["qualified"]
    assert len(captured) == 1 and captured[0]["arm"] == "spot"
    data["episodes"][0]["advisor_model"] = meter.TERRA
    path.write_text(json.dumps(data), encoding="utf-8")
    captured.clear()
    report.replay(tmp_path)
    assert captured == []
    data["episodes"][0]["advisor_model"] = meter.SOL
    data["advisor_calibrations"][0]["tier_kind"] = "single_check"
    path.write_text(json.dumps(data), encoding="utf-8")
    captured.clear()
    assert not report.replay(tmp_path)["advisor_calibrations"][0]["qualified"]
    assert captured == []
    data["advisor_calibrations"][0]["advisor_model"] = meter.TERRA
    cheaper = data["attempts"][-1]
    cheaper["requested_model"] = cheaper["receipt"]["model"] = meter.TERRA
    cheaper["settled_nano_usd"] = meter.charge(meter.TERRA, cheaper["receipt"]["usage"])
    cheaper["reserved_nano_usd"] = cheaper["settled_nano_usd"]
    path.write_text(json.dumps(data), encoding="utf-8")
    captured.clear()
    assert not report.replay(tmp_path)["advisor_calibrations"][0]["qualified"]
    assert captured == []  # The assigned policy set also includes the higher Sol tier.


def test_study_approval_requires_two_matching_control_runs(tmp_path, monkeypatch):
    from eval.peer251 import report, study

    lock = tmp_path / "lock"
    evidence = tmp_path / "evidence"
    lock.mkdir()
    evidence.mkdir()
    (lock / "registration.json").write_text("{}", encoding="utf-8")
    main = b"[]\n"
    (lock / "main.json").write_bytes(main)
    registration = {
        "executor_model": meter.LUNA,
        "advisor_model": meter.ASTRA,
        "policy_models": meter.POLICY_MODELS,
        "executor_output_ceiling": 32768,
        "delivery_policy": study.DELIVERY_POLICY,
        "source_sha256": {"source": "digest"},
        "splits": {"main": hashlib.sha256(main).hexdigest()},
    }
    monkeypatch.setattr(study, "validate_inputs", lambda _: registration)
    monkeypatch.setattr(study, "VENDOR", tmp_path)
    meter.Ledger(tmp_path / "ledger.db").db.close()
    matched = {
        "fail_to_pass": {"assigned": 1, "passed": 1, "failed": 0},
        "pass_to_pass": {"assigned": 2, "passed": 2, "failed": 0},
    }
    empty = {**matched, "fail_to_pass": {"assigned": 1, "passed": 0, "failed": 1}}
    repair = {
        "family": study.PILOT_REPAIR,
        "gold_sha256": "gold",
        "image": "image",
        "reference": True,
        "empty": False,
        "reference_counts": {"matched_tests": matched},
        "empty_counts": {"upstream_results": 3, "matched_tests": empty},
    }
    controls = {
        "controls-lookup": [
            {
                "family": "source",
                "reference": True,
                "wrong_answer": False,
                "unopened": False,
            }
        ],
        "controls-pilot": repair,
        "first": repair,
        "second": repair,
    }
    (evidence / "controls.json").write_text(json.dumps(controls), encoding="utf-8")
    (evidence / "pilot.json").write_text(
        json.dumps({"forecast_advisor_model": meter.ASTRA, "delivery_reporting_version": 1,
                    "executor_output_ceiling": 32768}), encoding="utf-8"
    )
    forecast = {name: {"fits": True} for name in ("main", "secondary", "confirmation")}
    monkeypatch.setattr(report, "replay", lambda _: {"forecast": forecast})
    approval = {
        "registration_sha256": study.fingerprint(lock / "registration.json"),
        "verdict": "ACCEPT",
        "advisor_receipt": {**receipt(), "model": meter.ASTRA},
        "evidence_dir": "evidence",
        "controls": {
            name: hashlib.sha256((evidence / name).read_bytes()).hexdigest()
            for name in ("controls.json", "pilot.json")
        },
        "control_repeats": ["first", "second"],
        "forecast": forecast,
    }
    path = tmp_path / "approval.json"
    path.write_text(json.dumps(approval), encoding="utf-8")
    assert study.proof(lock, path, "main") == []
    registration["executor_output_ceiling"] = 8192
    with pytest.raises(ValueError, match="matched model routes"):
        study.proof(lock, path, "main")
    registration["executor_output_ceiling"] = 32768
    approval["advisor_receipt"]["model"] = meter.TERRA
    path.write_text(json.dumps(approval), encoding="utf-8")
    with pytest.raises(ValueError, match="Missing critical Advisor receipt"):
        study.proof(lock, path, "main")
    approval["advisor_receipt"]["model"] = meter.ASTRA
    approval["control_repeats"] = ["first", "first"]
    path.write_text(json.dumps(approval), encoding="utf-8")
    with pytest.raises(ValueError, match="Repeated serialized controls"):
        study.proof(lock, path, "main")


def test_repair_control_requires_named_regression_results_on_both_runs():
    matched = {
        "fail_to_pass": {"assigned": 1, "passed": 1},
        "pass_to_pass": {"assigned": 2, "passed": 2},
    }
    reference = {"upstream_results": 3, "matched_tests": matched}
    empty = {
        "upstream_results": 3,
        "matched_tests": {
            **matched,
            "fail_to_pass": {"assigned": 1, "passed": 0, "failed": 1},
        },
    }
    row = {
        "reference": True,
        "empty": False,
        "reference_counts": reference,
        "empty_counts": empty,
    }
    assert repair_controls_pass(row)
    assert not repair_controls_pass(
        {**row, "empty_counts": {**empty, "upstream_results": 0}}
    )
    assert not repair_controls_pass({**row, "empty_counts": reference})


def usage(inputs=100, outputs=50):
    return {
        "input_tokens": inputs,
        "output_tokens": outputs,
        "total_tokens": inputs + outputs,
        "input_tokens_details": {
            "cached_tokens": 20,
            "cache_write_tokens": 10,
            "cache_write_tokens_details": {"ttl_30m_tokens": 6, "ttl_12h_tokens": 4},
        },
        "output_tokens_details": {"reasoning_tokens": 25},
    }


def receipt(tag="a"):
    return {
        "model": meter.TERRA,
        "provider_id": "resp_" + tag * 40,
        "effort": "high",
        "status": "completed",
        "usage": usage(),
        "output_cap": 8192,
    }


def test_pricing_counts_cache_durations_and_reasoning_once():
    assert meter.charge(meter.TERRA, usage()) == 338_500
    u = usage()
    u["input_tokens_details"].pop("cache_write_tokens_details")
    with pytest.raises(ValueError):
        meter.charge(meter.TERRA, u)
    u = usage()
    u["output_tokens_details"]["reasoning_tokens"] = 51
    with pytest.raises(ValueError):
        meter.charge(meter.TERRA, u)


def test_reservation_keeps_unknown_attempts_and_rejects_wrong_effort(tmp_path):
    ledger = meter.Ledger(tmp_path / "ledger.db")
    key = ledger.reserve("pilot", "test", meter.TERRA, "high", 1000, 8192)
    with pytest.raises(ValueError):
        ledger.settle(key, {**receipt(), "effort": "medium"})
    with pytest.raises(ValueError):
        ledger.settle(key, {**receipt(), "output_cap": None})
    assert ledger.rows()[0]["paid"] is None
    ledger.settle(key, receipt())
    ledger.settle(key, receipt())
    with pytest.raises(ValueError):
        ledger.settle(key, receipt("b"))
    assert ledger.rows()[0]["paid"] == 338_500
    assert meter.Ledger(tmp_path / "ledger.db").rows()[0]["paid"] == 338_500


def test_live_budget_check_counts_unknown_holds_and_requires_the_ledger(tmp_path, monkeypatch):
    from eval.peer251.study import validate_live_budgets

    path = tmp_path / "ledger.db"
    with pytest.raises(ValueError, match="ledger is missing"):
        validate_live_budgets(path)
    db = meter.Ledger(path)
    db.reserve("pilot", "test", meter.TERRA, "high", 1000, 8192)
    hold = db.rows()[0]["hold"]
    db.db.close()
    assert validate_live_budgets(path)["pilot"] == hold
    monkeypatch.setitem(meter.BUCKETS, "pilot", 0.000001)
    with pytest.raises(ValueError, match="exceed a frozen budget"):
        validate_live_budgets(path)


def test_luna_ceiling_is_reserved_and_conflicts_or_missing_budget_do_not_dispatch(tmp_path, monkeypatch):
    import urllib.error
    import urllib.request
    from eval.peer251 import subroute

    forwarded = []

    class Follower:
        def __init__(self, *args):
            pass

        def start(self):
            pass

        def available(self):
            return True

        def close(self):
            pass

    class Response:
        status = 200

        def __init__(self):
            self.sent = False

        def getheader(self, *_):
            return "application/json"

        def read1(self, *_):
            if self.sent:
                return b""
            self.sent = True
            return b"{}"

    class Connection:
        def __init__(self, *args, **kwargs):
            pass

        def request(self, method, path, body, headers):
            forwarded.append(body)

        def getresponse(self):
            return Response()

        def close(self):
            pass

    monkeypatch.setattr(subroute, "ReceiptFollower", Follower)
    monkeypatch.setattr(subroute, "HTTPConnection", Connection)
    monkeypatch.setattr(subroute, "reconcile", lambda *_: None)
    ledger_path = tmp_path / "ledger.db"

    def post(base, **fields):
        body = json.dumps({"model": meter.LUNA, "reasoning": {"effort": "max"}, **fields}).encode()
        request = urllib.request.Request(base + "/responses", data=body, headers={"content-type": "application/json"})
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.read()

    with subroute.metered_client(ledger_path, "pilot", "ceiling", meter.LUNA) as (base, _):
        assert post(base) == b"{}"
        assert json.loads(forwarded[0])["max_output_tokens"] == 32768
        for conflicting in (8192, 65536, 0, "32768"):
            with pytest.raises(urllib.error.HTTPError) as exc:
                post(base, max_output_tokens=conflicting)
            assert exc.value.code == 400 and len(forwarded) == 1
    ledger = meter.Ledger(ledger_path)
    rows = ledger.rows()
    ledger.db.close()
    assert len(rows) == 1 and rows[0]["paid"] is None
    assert rows[0]["hold"] == meter.bound(meter.LUNA, len(forwarded[0]) + 4096, 32768)
    monkeypatch.setitem(meter.BUCKETS, "pilot", 0.000001)
    with subroute.metered_client(tmp_path / "unfunded.db", "pilot", "unfunded", meter.LUNA) as (base, _):
        with pytest.raises(urllib.error.HTTPError) as exc:
            post(base)
        assert exc.value.code == 400 and len(forwarded) == 1
    ledger = meter.Ledger(tmp_path / "unfunded.db")
    assert ledger.rows() == []
    ledger.db.close()


def test_receipt_follower_survives_replacement_and_preserves_missing_holds(
    tmp_path, monkeypatch
):
    from eval.peer251 import subroute

    path = tmp_path / "ledger.db"
    ledger = meter.Ledger(path)
    keys = [
        ledger.reserve("pilot", "test", meter.TERRA, "high", 1000, 8192)
        for _ in range(4)
    ]
    ledger.db.close()
    audit = [{"tag": key} for key in keys[:3]]
    processes = queue.Queue()

    class Process:
        def __init__(self):
            self.lines = queue.Queue()
            self.closed = threading.Event()
            self.stdout = self

        def __iter__(self):
            while (line := self.lines.get()) is not None:
                yield line

        def emit(self, tag, provider):
            r = receipt(provider)
            row = {
                "tag": tag,
                "id": r["provider_id"],
                "model": r["model"],
                "effort": r["effort"],
                "status": r["status"],
                "usage": r["usage"],
                "max_output_tokens": r["output_cap"],
            }
            self.lines.put(b"SUBROUTE_RECEIPT " + json.dumps(row).encode() + b"\n")

        def poll(self):
            return 0 if self.closed.is_set() else None

        def terminate(self):
            self.closed.set()
            self.lines.put(None)

        def wait(self):
            return 0

    def popen(command, **kwargs):
        assert command[:3] == ["docker", "logs", "--follow"]
        proc = Process()
        processes.put(proc)
        return proc

    def await_paid(key):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            db = meter.Ledger(path)
            row = next(r for r in db.rows() if r["id"] == key)
            db.db.close()
            if row["paid"] is not None:
                return
            time.sleep(0.01)
        pytest.fail("Receipt was not persisted before the simulated replacement")

    monkeypatch.setattr(subroute.subprocess, "Popen", popen)
    follower = subroute.ReceiptFollower(path, "2026-01-01T00:00:00Z", audit)
    follower.start()
    try:
        first = processes.get(timeout=5)
        first.emit(keys[0], "a")
        first.emit(keys[3], "d")  # A different client's receipt is ignored.
        await_paid(keys[0])
        first.terminate()  # Simulate replacing the container and its log stream.
        second = processes.get(timeout=5)
        second.emit(keys[0], "a")  # Replay must be idempotent.
        second.emit(keys[1], "b")
        await_paid(keys[1])
    finally:
        follower.close()
    db = meter.Ledger(path)
    rows = {r["id"]: r for r in db.rows()}
    db.db.close()
    assert rows[keys[0]]["paid"] == rows[keys[1]]["paid"] == 338_500
    assert rows[keys[2]]["paid"] is None and rows[keys[2]]["hold"] > 0
    assert rows[keys[3]]["paid"] is None and rows[keys[3]]["hold"] > 0


@pytest.mark.skipif(
    os.environ.get("SPOT_ADVISOR_DOCKER_TEST") != "1",
    reason="Set SPOT_ADVISOR_DOCKER_TEST=1 for the isolated Docker integration test",
)
def test_receipt_follower_with_real_container_replacement(tmp_path):
    from eval.peer251 import subroute

    path = tmp_path / "docker-ledger.db"
    ledger = meter.Ledger(path)
    keys = [
        ledger.reserve("pilot", "isolated-test", meter.TERRA, "high", 1000, 8192)
        for _ in range(3)
    ]
    ledger.db.close()
    name = "spot-advisor-receipt-test-" + uuid4().hex[:12]
    owned = False
    follower = None

    def launch(index, provider):
        r = receipt(provider)
        row = {
            "tag": keys[index],
            "id": r["provider_id"],
            "model": r["model"],
            "effort": r["effort"],
            "status": r["status"],
            "usage": r["usage"],
            "max_output_tokens": r["output_cap"],
        }
        code = (
            "import time; time.sleep(3); print("
            + repr("SUBROUTE_RECEIPT " + json.dumps(row))
            + ",flush=True); time.sleep(60)"
        )
        return subprocess.run(
            [
                "docker", "run", "--detach", "--pull=never", "--name", name,
                "--label", "spot-advisor-receipt-test=true", "python:3.12-alpine",
                "python", "-u", "-c", code,
            ],
            check=True,
            capture_output=True,
            encoding="utf-8",
        ).stdout.strip()

    def await_paid(key):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            db = meter.Ledger(path)
            row = next(r for r in db.rows() if r["id"] == key)
            db.db.close()
            if row["paid"] is not None:
                return row["paid"]
            time.sleep(0.1)
        pytest.fail("Receipt was not persisted by the Docker log follower")

    try:
        since = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
        first = launch(0, "a")
        owned = True
        follower = subroute.ReceiptFollower(
            path, since, [{"tag": key} for key in keys], container=name
        )
        follower.start()
        assert await_paid(keys[0]) == 338_500
        subprocess.run(["docker", "rm", "--force", name], check=True, capture_output=True)
        owned = False
        second = launch(1, "b")
        owned = True
        assert first != second and await_paid(keys[1]) == 338_500
        db = meter.Ledger(path)
        last = next(r for r in db.rows() if r["id"] == keys[2])
        db.db.close()
        assert last["paid"] is None and last["hold"] > 0
    finally:
        try:
            if follower is not None:
                follower.close()
        finally:
            if owned:
                subprocess.run(["docker", "rm", "--force", name], capture_output=True)


def test_simultaneous_reservations_cannot_overrun_bucket(tmp_path, monkeypatch):
    path = tmp_path / "l.db"
    meter.Ledger(path).db.close()
    monkeypatch.setitem(meter.BUCKETS, "pilot", 0.15)
    start = threading.Barrier(2)

    def reserve(_):
        ledger = meter.Ledger(path)
        start.wait()
        try:
            ledger.reserve("pilot", "parallel", meter.TERRA, "high", 10000, 15000)
            return True
        except ValueError:
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(reserve, range(2))) == [False, True]


def test_paired_statistics_include_failed_attempt_cost_and_bounded_zero():
    assert mcnemar(5, 0) == 0.03125 and mcnemar(0, 0) == 1
    assert binomial_lower(0, 48, 0.025) == 0
    assert -0.10 < paired_lower(0, 0, 48) < -0.05
    cells = [
        ({"success": True, "usd": 1}, {"success": True, "usd": 2}),
        ({"success": False, "usd": 3}, {"success": True, "usd": 2}),
    ]
    assert ratio(cells, "usd") == 2
    assert math.isinf(ratio([(cells[1][0], cells[0][1])], "usd"))
    assert math.isinf(
        ratio([({"success": True, "usd": 0}, {"success": True, "usd": 0})], "usd")
    )


def test_roster_arms_seal_and_missing_episodes_fail_closed(tmp_path):
    banks = [
        [{"family": f"{domain}-{i}", "routine": i < 8} for i in range(32)]
        for domain in ("lookup", "repair")
    ]
    roster = assign(*banks)
    assert sum(len(r["secondary_arms"]) for r in roster) == 36
    assert len([r for r in roster if r["split"] == "confirmation"]) == 16
    assert roster == assign(*banks)
    with pytest.raises(ValueError, match="Missing assignments"):
        score(roster, [], [], tmp_path)
    with pytest.raises(ValueError, match="Roster"):
        score([*roster, roster[0]], [], [], tmp_path)


def test_formal_score_keeps_patch_endpoint_and_gates_delivery(tmp_path):
    from eval.peer251.score import CORE

    banks = [[{"family": f"{domain}-{i}", "routine": i < 8} for i in range(32)]
             for domain in ("lookup", "repair")]
    roster = assign(*banks)
    target = next(row["family"] for row in roster if row["split"] == "main" and row["domain"] == "repair")
    episodes, receipts = [], []
    for row in roster:
        for arm in CORE:
            folder = tmp_path / row["family"] / arm
            folder.mkdir(parents=True)
            output = b"patch" if row["domain"] == "repair" else b"{}"
            output_name = "model.patch" if row["domain"] == "repair" else "submission.json"
            (folder / output_name).write_bytes(output)
            output_sha = hashlib.sha256(output).hexdigest()
            verdict = "passed" if row["domain"] == "repair" else "cited_source_pass"
            grade = {"family": row["family"], "output_sha256": output_sha, "success": True, "verdict": verdict}
            (folder / "grade.json").write_text(json.dumps(grade), encoding="utf-8")
            failed_delivery = row["family"] == target and arm == "spot"
            tag = f"attempt-{len(receipts)}"
            native = {**receipt("a"), "model": meter.LUNA, "effort": "max",
                      "provider_id": "resp_" + f"{len(receipts) + 1:040x}",
                      "output_cap": 32768,
                      "status": "incomplete" if failed_delivery else "completed"}
            receipts.append({"id": tag, "family": row["family"], "arm": arm, "receipt": native})
            episodes.append({"family": row["family"], "domain": row["domain"], "arm": arm,
                             "closed": True, "success": True, "artifact_passed": True,
                             "patch_passed": True if row["domain"] == "repair" else None,
                             "terminal_status": "incomplete" if failed_delivery else "completed",
                             "submitted": not failed_delivery, "error": "incomplete" if failed_delivery else None,
                             "delivered_success": not failed_delivery, "human_handoff": None,
                             "first_action": "shell" if row["domain"] == "repair" else "search",
                             "elapsed_seconds": 10, "opportunities": 0, "attempts": [tag],
                             "output_sha256": output_sha, "blind_grade": (folder / "grade.json").relative_to(tmp_path).as_posix(),
                             "grade_sha256": hashlib.sha256((folder / "grade.json").read_bytes()).hexdigest()})
    result = score(roster, episodes, receipts, tmp_path)
    assert result["results"]["main"]["successes"]["spot"] == 48
    outcome = result["delivery"]["main"]["outcomes"]["spot"]
    assert (outcome["delivered"], outcome["not_delivered"], outcome["handoff_unknown"]) == (47, 1, 48)
    assert result["delivery"]["main"]["spot_vs_oracle"]["pass"] is False
    next(row for row in episodes if row["family"] == target and row["arm"] == "spot")["delivered_success"] = True
    with pytest.raises(ValueError, match="Delivered outcome differs"):
        score(roster, episodes, receipts, tmp_path)


def test_source_grade_requires_the_opened_passage_and_exact_answer():
    case = {"url": "https://example.org/official", "answer": "tomllib.load"}
    passage = "Read from an open binary file using tomllib.load."
    reference = {
        "url": case["url"],
        "passage": 1,
        "answer": case["answer"],
        "quote": passage,
    }
    assert verify(case, reference, {(case["url"], 1): passage})
    assert not verify(case, reference, {})
    assert not verify(
        case, {**reference, "answer": "tomllib.loads"}, {(case["url"], 1): passage}
    )
    assert not verify(
        case,
        {**reference, "url": "https://example.org/unofficial"},
        {(case["url"], 1): passage},
    )


def test_forecast_missing_and_zero_are_distinct():
    costs = pilot_forecast(
        [{"domain": "lookup", "arm": "spot", "usd": 0, "complete_receipts": True}],
        meter.BUCKETS,
    )
    assert (
        costs["main"]["fits"] is None
        and "lookup/spot" not in costs["main"]["missing_pilot_cells"]
    )
    with pytest.raises(ValueError):
        pilot_forecast(
            [{"domain": "repair", "arm": "spot", "usd": 0, "complete_receipts": False}],
            meter.BUCKETS,
        )
    with pytest.raises(ValueError):
        provider_id("resp_gateway_only")
