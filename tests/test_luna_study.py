"""Simulated host boundary with production scheduling, metering, reservation and replay."""

import json
from contextlib import nullcontext
from pathlib import Path

import pytest

from eval.luna85 import child_cases, integrity, offline, protocol, study
from eval.luna85.protocol import ASTRA, LUNA, load, save, sha


def synthetic(cell):
    key = cell["id"]
    receipts = []
    for role, model in (("parent", LUNA), ("child", cell["model"])):
        receipts.append({"attempt_id": role + key, "response_id": "r-" + role + key,
                         "role": role, "model": model, "requested_model": model,
                         "usage": {"input_tokens": 100, "output_tokens": 10,
                                   "cached_input_tokens": 0, "cache_write_input_tokens": 0}})
    return {**cell, "attempt_ids": [r["attempt_id"] for r in receipts], "receipts": receipts,
            "events": [], "parent_id": "p-" + key, "child_id": "c-" + key, "verdict": "passed",
            "accepted": True, "rescued": False, "completed": True, "reconciled": True,
            "advice_usable": False, "wall_seconds": 900}


@pytest.fixture
def frozen(monkeypatch, tmp_path):
    run = tmp_path / "eval/runs/fake"
    monkeypatch.setattr(study, "ROOT", tmp_path)
    monkeypatch.setattr(protocol, "ROOT", tmp_path)
    rate = tmp_path / protocol.RATE
    rate.parent.mkdir(parents=True)
    rate.write_bytes(b"synthetic")
    checker = tmp_path / "checker"
    checker.write_bytes(b"synthetic")
    for module in (study, protocol):
        monkeypatch.setattr(module, "revision", lambda: "test")
        monkeypatch.setattr(module, "code_hashes", lambda: {protocol.RATE: sha(rate)})
    monkeypatch.setattr(child_cases, "controls", lambda: {"passed": True})
    monkeypatch.setattr(study, "image_id", lambda _: "pinned")
    monkeypatch.setattr(study, "preview_expiry", lambda: {})
    monkeypatch.setattr(integrity, "build", lambda _: {})
    monkeypatch.setattr(integrity, "verify", lambda *_: {})
    monkeypatch.setattr(study, "require_budget", lambda: None)
    dispatched = []

    def fake(cell, task, folder):
        assert load(folder / "reservation.json") == cell
        dispatched.append(cell["id"])
        return synthetic(cell)

    monkeypatch.setattr(study, "run_cell", fake)
    monkeypatch.setattr(study.runtime, "check", lambda path: {"runtime_pin_sha256": sha(path),
                                                             "eligible": True, "empty_parent_verified": True})
    monkeypatch.setattr(study.runtime, "selected", lambda path: nullcontext())
    digest = study.freeze(run, "pilot", checker, runtime_pin=checker)["freeze_sha256"]
    approval = tmp_path / "approval.json"
    save(approval, {"status": "ok", "request_id": "fixture", "consultation_id": "a" * 32,
                    "routing": {"decision_kind": "study_authorization", "reasoning_effort": "high"},
                    "advice_fields": {"decision": "ACCEPT", "answer": digest}})
    return run, approval, checker, digest, dispatched


def test_complete_simulation_and_resume(frozen):
    run, approval, checker, digest, dispatched = frozen
    empty = study.report(run, digest)
    assert empty["ungraded"] == 6 and empty["usability"]["unobserved"] == 2
    assert all(t["usd_per_timely"] is None for t in empty["totals"].values())
    scored = study.collect(run, approval, checker, runtime_pin=checker)
    assert scored == study.collect(run, approval, checker, runtime_pin=checker) == study.report(run, digest)
    assert len(dispatched) == len(set(dispatched)) == 6
    assert scored["reconciled"] and not scored["savings_established"]
    assert scored["totals"]["astra_only"]["timely"] == 2
    assert scored["totals"]["astra_only"]["usd_per_timely"] == pytest.approx(0.001215)
    assert scored["totals"]["luna_only"]["actual_usd"] is None


def test_reject_planning_and_drift(frozen):
    run, approval, checker, digest, dispatched = frozen
    prior = approval.read_bytes()
    value = load(approval)
    value["routing"]["decision_kind"] = "planning"
    approval.write_text(json.dumps(value))
    with pytest.raises(PermissionError):
        study.collect(run, approval, checker, runtime_pin=checker)
    approval.write_bytes(prior)
    with pytest.raises(ValueError, match="digest"):
        study.report(run, "f" * 64)
    (run / "schedule.json").write_text("[]")
    with pytest.raises(ValueError, match="changed"):
        study.collect(run, approval, checker, runtime_pin=checker)
    assert not dispatched


def test_interrupted_cell_cannot_be_redispatched(frozen, monkeypatch):
    run, approval, checker, digest, dispatched = frozen
    calls = []

    def interrupt(*args):
        calls.append(1)
        raise TimeoutError()

    monkeypatch.setattr(study, "run_cell", interrupt)
    with pytest.raises(TimeoutError):
        study.collect(run, approval, checker, runtime_pin=checker)
    with pytest.raises(RuntimeError, match="Interrupted"):
        study.collect(run, approval, checker, runtime_pin=checker)
    assert calls == [1] and study.report(run, digest)["ungraded"] == 6


def test_missing_receipt_stops_new_work(frozen, monkeypatch):
    run, approval, checker, digest, dispatched = frozen
    monkeypatch.setattr(study, "run_cell", lambda cell, *_: {**synthetic(cell), "receipts": []})
    with pytest.raises(RuntimeError, match="Incomplete"):
        study.collect(run, approval, checker, runtime_pin=checker)
    assert len(list((run / "cells").iterdir())) == 1
    report = study.report(run, digest)
    assert not report["reconciled"] and report["totals"]["luna_only"]["usd_per_timely"] is None


def test_budget_has_no_paid_or_unknown_fallback():
    window = {"primary": {"usedPercent": 5, "resetsAt": 100},
              "credits": {"hasCredits": False, "unlimited": False}, "spendControlReached": False}

    def status(**changes):
        return protocol.account_status({"rateLimits": {**window, **changes}}, [LUNA, ASTRA], 1)

    assert status()["eligible"]
    for block in ({"primary": {}}, {"credits": {}}, {"credits": {"hasCredits": True}},
                  {"primary": {"usedPercent": 100, "resetsAt": 100}}, {"spendControlReached": None}):
        assert not status(**block)["eligible"]
    assert not protocol.account_status({"rateLimits": window}, [LUNA], 1)["eligible"]


@pytest.mark.parametrize("elapsed,rescue,grade,timely,final", [
    (900, False, True, 1, 1), (901, False, True, 0, 1), (1800, False, True, 0, 1),
    (1801, False, True, 0, 0), (500, True, True, 0, 0), (500, False, None, 0, 0),
])
def test_timing_and_independence(elapsed, rescue, grade, timely, final):
    cell = protocol.schedule("pilot")[0]
    raw = dict(synthetic(cell), wall_seconds=elapsed, rescued=rescue, accepted=grade)
    result = protocol.summarize([study.reconcile(cell, raw, set())])[cell["arm"]]
    assert result["timely"] == timely and result["final"] == final
    assert bool(result["usd_per_timely"]) == bool(timely)


def test_duplicate_receipt_and_thread_rejected():
    first, second = protocol.schedule("pilot")[:2]
    seen = set()
    prior, new = synthetic(first), synthetic(second)
    study.reconcile(first, prior, seen)
    with pytest.raises(ValueError, match="thread"):
        study.reconcile(second, dict(new, child_id=prior["parent_id"]), seen.copy())
    new["receipts"][0]["response_id"] = prior["receipts"][0]["response_id"]
    with pytest.raises(ValueError, match="identity"):
        study.reconcile(second, new, seen.copy())


def test_archived_denominators_and_distinct_arm_names():
    data = offline.replay()
    h = data["historical"]
    assert h["both_timely"] == 30 and h["astra_only_timely"] == 9
    assert h["coverage"] == pytest.approx(30 / 39)
    assert h["complete_pairs"] == 40
    assert sum(a["unpriced_requests"] for a in h["arms"].values()) == 12
    assert h["unassisted_luna"] is h["savings"] is None
    assert len({r["id"] for r in data["planned"]}) == 18
    assert all(r["arm"] != "spot_advisor" and r["accepted"] is None for r in data["planned"])
    assert all(r["arm"] != "spot_advisor_22" for r in protocol.schedule("pilot"))
    with pytest.raises(ValueError, match="preceding"):
        study.qualify_next("final", Path("unreviewed"), None)


def test_collection_requires_exact_runtime_pin(frozen):
    run, approval, checker, digest, dispatched = frozen
    with pytest.raises(PermissionError, match="pin"):
        study.collect(run, approval, checker)
    with pytest.raises(PermissionError, match="pin"):
        study.collect(run, approval, checker, runtime_pin=approval)
    assert not dispatched


def test_unfunded_freeze_stays_ineligible_even_with_approval(frozen, monkeypatch):
    run, approval, checker, digest, dispatched = frozen
    controls = load(run / "controls.json")
    controls["runtime"]["eligible"] = False
    (run / "controls.json").write_text(json.dumps(controls))
    lock = load(run / "freeze.json")
    lock["inputs"]["controls.json"] = sha(run / "controls.json")
    (run / "freeze.json").write_text(json.dumps(lock))
    approved = load(approval)
    approved["advice_fields"]["answer"] = sha(run / "freeze.json")
    approval.write_text(json.dumps(approved))
    with pytest.raises(PermissionError, match="ineligible"):
        study.collect(run, approval, checker, runtime_pin=checker)
    assert not dispatched
