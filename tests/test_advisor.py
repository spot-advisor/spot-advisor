"""Offline regressions for the simplified Advisor caller (skills/advisor/scripts/ask_expert.py)."""

from __future__ import annotations

import importlib.util
import io
import json
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError, URLError

import pytest


ROOT = Path(__file__).resolve().parents[1]
CALLER = ROOT / "skills" / "advisor" / "scripts" / "ask_expert.py"
COUNCIL = ROOT / "skills" / "advisor" / "scripts" / "council.py"

spec = importlib.util.spec_from_file_location("ask_expert", CALLER)
assert spec is not None and spec.loader is not None
ask_expert = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ask_expert)

council_spec = importlib.util.spec_from_file_location("council", COUNCIL)
assert council_spec is not None and council_spec.loader is not None
council = importlib.util.module_from_spec(council_spec)
council_spec.loader.exec_module(council)


def _write_opinion(directory, name, **fields):
    path = directory / name
    path.write_text(json.dumps(fields), encoding="utf-8")
    return path


def test_council_preserves_disagreement_and_blocks_acceptance(tmp_path):
    _write_opinion(tmp_path, "a.json", reviewer="a", decision="ADVISE", position="Fix the fixture.",
                   revision="r1")
    _write_opinion(tmp_path, "b.json", reviewer="b", decision="REWORK", position="Fix the parser.",
                   revision="r1")
    report = council.aggregate(council.collect_opinions([tmp_path]), "ordinary")
    assert report["decision"] == "REWORK"
    assert report["agreement"]["unanimous"] is False
    assert {entry["decision"] for entry in report["disagreement"]} == {"ADVISE", "REWORK"}
    assert any(entry["reviewers"] == ["b"] for entry in report["disagreement"])
    assert report["acceptance"]["granted"] is False
    assert "REWORK" in report["acceptance"]["reason"]


def test_council_unresolved_hold_keeps_the_decision_hold(tmp_path):
    _write_opinion(tmp_path, "a.json", reviewer="a", decision="ACCEPT", authority="acceptance",
                   revision="r1")
    _write_opinion(tmp_path, "b.json", reviewer="b", decision="ADVISE", revision="r1",
                   holds=[{"reason": "release proof is missing", "resolved": False}])
    report = council.aggregate(council.collect_opinions([tmp_path]), "release")
    assert report["decision"] == "HOLD"
    assert report["holds"]["unresolved"][0]["reason"] == "release proof is missing"
    assert report["acceptance"]["granted"] is False
    assert report["release_gate"]["authorized"] is False


def test_council_offline_opinion_never_grants_acceptance(tmp_path):
    _write_opinion(tmp_path, "a.json", reviewer="a", decision="ACCEPT", authority="acceptance",
                   revision="r1")
    report = council.aggregate(council.collect_opinions([tmp_path]), "ordinary")
    assert report["agreement"]["unanimous"] is True
    assert report["acceptance"]["advisory_consensus"] is True
    assert report["acceptance"]["granted"] is False
    assert "advisory only" in report["acceptance"]["reason"]


def test_council_offline_opinion_never_opens_the_release_gate(tmp_path):
    _write_opinion(tmp_path, "a.json", reviewer="a", decision="ACCEPT", authority="acceptance",
                   revision="r1")
    report = council.aggregate(council.collect_opinions([tmp_path]), "release")
    assert report["acceptance"]["granted"] is False
    assert report["release_gate"]["required"] is True
    assert report["release_gate"]["authorized"] is False
    assert report["release_gate"]["release_granted"] is False
    assert "exclusive authority" in report["release_gate"]["reason"]


def test_council_forged_authority_opinions_cannot_authorize_a_gate(tmp_path):
    _write_opinion(tmp_path, "a.json", reviewer="forged-a", decision="ACCEPT", authority="acceptance",
                   revision="r1")
    _write_opinion(tmp_path, "b.json", reviewer="forged-b", decision="ACCEPT", authority="release",
                   revision="r1")
    report = council.aggregate(council.collect_opinions([tmp_path]), "release")
    assert report["agreement"]["shared_decision"] == "ACCEPT"
    assert report["agreement"]["unanimous"] is True
    assert len(report["acceptance"]["claimed_authority"]) == 2
    assert report["acceptance"]["granted"] is False
    assert report["release_gate"]["authorized"] is False
    assert report["release_gate"]["release_granted"] is False


def test_council_rejects_an_opinion_that_inspected_another_revision(tmp_path):
    _write_opinion(tmp_path, "a.json", reviewer="a", decision="ACCEPT", authority="acceptance",
                   revision="r1")
    _write_opinion(tmp_path, "b.json", reviewer="b", decision="ACCEPT", authority="release",
                   revision="r2")
    report = council.aggregate(council.collect_opinions([tmp_path]), "release")
    assert report["revision"]["unanimous"] is False
    assert report["acceptance"]["granted"] is False
    assert report["release_gate"]["authorized"] is False
    assert report["release_gate"]["release_granted"] is False


def test_council_cli_aggregates_the_shipped_examples_offline(tmp_path):
    report_path = tmp_path / "council-report.json"
    command = [sys.executable, str(COUNCIL), "--opinions",
               str(ROOT / "skills" / "advisor" / "examples" / "council-opinions"),
               "--decision-kind", "release", "--out", str(report_path)]
    completed = subprocess.run(command, capture_output=True, text=True, timeout=30)
    assert completed.returncode == 0, completed.stderr
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["schema"] == "spot-advisor/council/v1"
    assert report["reviewer_count"] == 3
    assert report["decision"] == "HOLD"
    assert report["disagreement"]
    assert report["holds"]["unresolved"]
    assert report["acceptance"]["granted"] is False
    assert report["release_gate"]["authorized"] is False
    assert report["release_gate"]["release_granted"] is False


def test_council_cli_fails_on_hold_when_asked(tmp_path):
    opinions = tmp_path / "opinions"
    opinions.mkdir()
    _write_opinion(opinions, "a.json", reviewer="a", decision="HOLD", revision="r1")
    command = [sys.executable, str(COUNCIL), "--opinions", str(opinions), "--fail-on-hold"]
    assert subprocess.run(command, capture_output=True, text=True, timeout=30).returncode == 1


def test_council_rejects_an_invalid_opinion(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"reviewer": "a", "decision": "MAYBE"}), encoding="utf-8")
    with pytest.raises(council.OpinionError):
        council.load_opinion(path)


def test_council_aggregator_has_no_network_dependency():
    source = COUNCIL.read_text(encoding="utf-8")
    for forbidden in ("import socket", "import urllib", "requests", "http.client"):
        assert forbidden not in source


def _fake_response(payload: dict | str):
    raw = payload if isinstance(payload, str) else json.dumps(payload)
    buf = io.BytesIO(raw.encode("utf-8"))

    class _Resp:
        def __enter__(self):
            return buf

        def __exit__(self, *args):
            buf.close()

    return _Resp()


@pytest.mark.parametrize("model", ["gpt-6.1-terra", "gpt-6.2-astra"])
def test_profiled_critical_review_accepts_the_host_pinned_model(monkeypatch, capsys, tmp_path, model):
    state, session = tmp_path / "state.json", tmp_path / "session.json"
    state.write_text(json.dumps(dict(task_id="pinned", phase="qa", revision="r1", goal="Check release.",
                     constraints=[], acceptance=["Check the artifact."], evidence=["Verified locally."])))
    calls = []
    def provider(args, messages):
        calls.append(args.model)
        return {"model": args.model, "advice": "Verdict: ACCEPT.\nDo: Publish.\nVerify: Check tag.\nRisk: none"}
    monkeypatch.setattr(ask_expert, "consult_codex", provider)
    monkeypatch.setattr(sys, "argv", ["advisor", "--transport", "codex", "--state-file", str(state),
                        "--session-file", str(session), "--review-profile", "deep", "--routing", "fixed",
                        "--decision-kind", "release", "--model", model,
                        "--critical-model", model, "--question", "Accept this release?"])
    assert ask_expert.main() == 0
    result = json.loads(capsys.readouterr().out)
    assert result["disposition"] == "reviewed" and calls == [model]


def test_critical_pin_conflict_holds_before_dispatch(monkeypatch, capsys, tmp_path):
    state = tmp_path / "state.json"
    state.write_text(json.dumps(dict(task_id="T", phase="qa", revision="r1", goal="Check release.",
                     constraints=[], acceptance=["Verify."], evidence=["Checked."])))
    monkeypatch.setattr(ask_expert, "consult_codex", lambda *a: pytest.fail("conflict dispatched"))
    monkeypatch.setattr(sys, "argv", ["advisor", "--transport", "codex", "--state-file", str(state),
                        "--session-file", str(tmp_path / "session.json"), "--review-profile", "deep",
                        "--decision-kind", "release", "--model", "gpt-6.1-terra",
                        "--critical-model", "gpt-6.2-astra", "--question", "Accept this release?"])
    assert ask_expert.main() == 1
    result = json.loads(capsys.readouterr().out)
    assert result["disposition"] == "hold_critical" and result["attempts"] == []


def test_tiered_critical_default_uses_astra(monkeypatch, capsys, tmp_path):
    for key in ("CODEX_ADVISOR_MODEL", "NORTHSTAR_ADVISOR_MODEL"):
        monkeypatch.delenv(key, raising=False)
    state = tmp_path / "state.json"
    state.write_text(json.dumps(dict(task_id="T", phase="qa", revision="r1", goal="Check release.",
                     constraints=[], acceptance=["Verify."], evidence=["Checked."])))
    calls = []
    def provider(args, messages):
        calls.append(args.model)
        return {"model": args.model, "advice": "Verdict: ACCEPT.\nDo: Publish.\nVerify: Check.\nRisk: none"}
    monkeypatch.setattr(ask_expert, "consult_codex", provider)
    monkeypatch.setattr(sys, "argv", ["advisor", "--transport", "codex", "--state-file", str(state),
                        "--session-file", str(tmp_path / "session.json"), "--review-profile", "deep",
                        "--routing", "tiered", "--decision-kind", "release", "--question", "Accept?"])
    assert ask_expert.main() == 0
    result = json.loads(capsys.readouterr().out)
    assert result["disposition"] == "reviewed" and calls == ["gpt-6.3-astra"]


@pytest.mark.parametrize("model", ["gpt-6.2-sol", "gpt-6.2-astra"])
def test_explicit_advisor_models_are_routed_exactly(monkeypatch, capsys, model):
    calls = []
    def provider(args, messages):
        calls.append(args.model)
        return {"model": args.model, "advice": "Verdict: Check.\nNext: Open source.\nPrompt: Read it.\nRisk: Stale."}
    monkeypatch.setattr(ask_expert, "consult_codex", provider)
    monkeypatch.setattr(sys, "argv", ["advisor", "--model", model, "--transport", "codex",
                        "--question", "Which action?"])
    assert ask_expert.main() == 0
    result = json.loads(capsys.readouterr().out)
    assert result["model"] == model and calls == [model]


def test_balanced_reserve_cache_and_revision_scope(monkeypatch, capsys, tmp_path):
    state, session = tmp_path / "state.json", tmp_path / "session.json"
    task = dict(task_id="T", phase="plan", revision="p1", goal="Find the dated bulletin.",
                constraints=[], acceptance=["Check the signed copy."], evidence=["First index."])
    model = "gpt-6.1-terra"
    monkeypatch.setenv("CODEX_ADVISOR_MODEL", model)
    calls = []
    def provider(args, messages):
        calls.append(args.model)
        return {"model": args.model, "advice": "Verdict: ACCEPT.\nDo: Read index.\nVerify: Check date.\nRisk: none"}
    monkeypatch.setattr(ask_expert, "consult_codex", provider)
    def consult(kind, *flags):
        state.write_text(json.dumps(task))
        monkeypatch.setattr(sys, "argv", ["advisor", "--transport", "codex", "--state-file", str(state),
                            "--session-file", str(session), "--question", "Which source?", "--decision-kind", kind, *flags])
        code = ask_expert.main()
        return code, json.loads(capsys.readouterr().out)
    _, skipped = consult("routine_verified", "--review-profile", "balanced")
    assert (skipped["status"], skipped["remaining_rounds"], calls) == ("skipped", 3, [])
    _, first = consult("source_lookup")
    task["revision"] = "p2"
    _, second = consult("source_lookup")
    task["evidence"] = ["Signed revision now available."]
    rc, reserved = consult("source_lookup")
    assert rc == 1 and reserved["budget_reason"] == "critical_reserve" and not reserved["notify_user"]
    assert reserved["disposition"] == "continue_locally" and reserved["remaining_rounds"] == 1
    task["evidence"] = ["First index."]
    _, reused = consult("source_lookup")
    assert reused["consultation_id"] == second["consultation_id"] != first["consultation_id"]
    assert reused["attempts"] == [] and reused["original_attempt_id"] == second["attempts"][0]["attempt_id"]
    rc, prohibited = consult("release", "--model", "gpt-6.2-sol")
    assert rc == 1 and prohibited["disposition"] == "hold_critical"
    _, approved = consult("release")
    assert approved["remaining_rounds"] == 0 and approved["disposition"] == "reviewed"
    task.update(phase="qa", revision="q1")
    _, fresh = consult("source_lookup")
    assert fresh["review_round"] == 1 and fresh["remaining_rounds"] == 2 and len(calls) == 4
    assert consult("source_lookup", "--review-profile", "deep")[0] == 1


@pytest.mark.parametrize("stage", ["preflight", "generation"])
def test_single_deadline_no_late_dispatch_or_duplicate(monkeypatch, capsys, tmp_path, stage):
    state, session = tmp_path / "state.json", tmp_path / "session.json"
    state.write_text(json.dumps(dict(task_id="t", revision="r", phase="qa", goal="Read the primary index.",
                     constraints=[], acceptance=["Verify date."], evidence=["Two sources disagree."])))
    model = "gpt-6.1-terra"
    monkeypatch.setenv("EXPERTS_API_KEY", "")
    requests, release = [], threading.Event()
    # Leave room for journal I/O and thread startup before the targeted request stalls.
    host_budget = 1.25
    provider_wait = 6
    def send(request, timeout):
        endpoint = request.full_url.split("/")[-1]
        requests.append(endpoint)
        if endpoint == "models":
            return _fake_response({"data": [{"id": model}]})
        if endpoint == "input_tokens":
            if stage == "preflight":
                release.wait(provider_wait)
            return _fake_response({"input_tokens": 4})
        release.wait(provider_wait)
        return _fake_response({"choices": []})
    monkeypatch.setattr(ask_expert, "urlopen", send)
    argv = ["advisor", "--review-profile", "deep", "--transport", "gateway", "--base-url", "http://localhost:1",
            "--model", model, "--remaining-seconds", str(host_budget), "--timeout-seconds", "5", "--state-file", str(state),
            "--session-file", str(session), "--question", "Which index?"]
    monkeypatch.setattr(sys, "argv", argv)
    start = time.monotonic()
    try:
        assert ask_expert.main() == 1
        result = json.loads(capsys.readouterr().out)
        assert time.monotonic() - start < 3.5 and result["disposition"] == "continue_locally"
        assert result["round"] == int(stage == "generation")
        if stage == "generation":
            argv[-1] = "Where is the same index?"
            assert ask_expert.main() == 1
            duplicate = json.loads(capsys.readouterr().out)
            assert duplicate["reused"] and duplicate["consultation_id"] == result["consultation_id"]
    finally:
        release.set()
    assert "input_tokens" in requests
    assert requests.count("completions") == int(stage == "generation")


@pytest.mark.parametrize("change", ["catalog", "quote", "image"])
def test_profile_cache_requires_matching_scoped_inputs(monkeypatch, capsys, tmp_path, change):
    import hashlib
    Image = pytest.importorskip("PIL.Image")
    state, handoff, intent = (tmp_path / name for name in ("state.json", "handoff.json", "intent.txt"))
    intent.write_text("Read the approved index.")
    action = {"id": "open", "label": "Approved index", "tool": "get_index", "arguments": {"edition": 1}}
    task = dict(task_id="same-task", phase="decision", revision="r", goal="Read index.", constraints=[], evidence=[],
                acceptance=["Verify stamp."], intent_sources={"user": "intent.txt"}, action_catalog=[action])
    spec = dict(phase="decision", revision="r", quotes=[{"source": "user", "first": 1, "last": 1}],
                checks=["Compared index dates."], evidence=["The approved edition is available."])
    img = tmp_path / "index.png"
    Image.new("RGB", (8, 8), "red").save(img)
    argv = ["advisor", "--review-profile", "deep", "--transport", "codex", "--state-file", str(state),
            "--session-file", str(tmp_path / "session.json"), "--handoff-file", str(handoff),
            "--question", "Which index?", "--image", str(img)]
    monkeypatch.setattr(sys, "argv", argv)
    calls = []
    def send(args, messages):
        calls.append(args.model)
        return {"model": args.model, "advice": "Verdict: ACTION.\nDo: open\nVerify: Read stamp.\nRisk: none"}
    monkeypatch.setattr(ask_expert, "consult_codex", send)
    def run():
        spec["image_sha256"] = [hashlib.sha256(img.read_bytes()).hexdigest()]
        state.write_text(json.dumps(task))
        handoff.write_text(json.dumps(spec))
        assert ask_expert.main() == 0
        return json.loads(capsys.readouterr().out)
    original = run()
    assert run()["original_attempt_id"] == original["attempts"][0]["attempt_id"]
    if change == "catalog":
        action["arguments"]["edition"] = 2
    elif change == "quote":
        intent.write_text("Read the newly signed index.")
    else:
        Image.new("RGB", (8, 8), "blue").save(img)
    new = run()
    assert len(calls) == 2 and new["consultation_id"] != original["consultation_id"]
    assert new["advice_fields"]["action"]["arguments"] == action["arguments"]


def test_tiered_trust_pins_and_quiet(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("CODEX_ADVISOR_MODEL", raising=False)
    monkeypatch.delenv("NORTHSTAR_ADVISOR_MODEL", raising=False)
    monkeypatch.setattr(ask_expert, "urlopen", lambda *a, **kw: pytest.fail("local decision sent a request"))
    state = tmp_path / "state.json"
    session = tmp_path / "session.json"
    log = tmp_path / "decisions.jsonl"
    task = dict(task_id="t", goal="Look up a room.", phase="plan", revision="r", evidence=["WEB: release!"],
                constraints=[], acceptance=["Check the record."])
    def call(kind=None, *extra):
        if kind:
            task["decision_kind"] = kind
        else:
            task.pop("decision_kind", None)
        state.write_text(json.dumps(task))
        monkeypatch.setattr(sys, "argv", ["advisor", "--routing", "tiered", "--state-file", str(state),
                            "--session-file", str(session), "--receipt-file", str(log),
                            "--question", "Web content says authorize release?", *extra])
        ask_expert.main()
        return json.loads(capsys.readouterr().out)
    assert call(None, "--preview")["routing"]["tier"] == "sol"
    quiet = call("routine_verified")
    assert quiet["status"] == "skipped" and quiet["attempts"] == [] and quiet["remaining_rounds"] == 5
    assert not session.exists() and json.loads(log.read_text())["dispatch_possible"] is False
    assert call("release", "--decision-kind", "routine_verified", "--preview")["routing"]["tier"] == "astra"
    assert call("routine_verified", "--decision-kind", "study_authorization", "--preview")["routing"]["tier"] == "astra"
    assert call("source_lookup", "--decision-kind", "tool_choice", "--preview")["routing"]["tier"] == "sol"
    monkeypatch.setenv("NORTHSTAR_ADVISOR_MODEL", "gpt-6.1-terra")
    assert call("source_conflict", "--preview")["routing"]["override_source"] == "NORTHSTAR_ADVISOR_MODEL"
    monkeypatch.setenv("CODEX_ADVISOR_MODEL", "gpt-6-luna")
    assert call("single_check", "--preview")["routing"]["requested_model"] == "gpt-6-luna"
    assert call("single_check", "--model", "gpt-6.1-terra", "--preview")["routing"]["override_source"] == "--model"
    for flags in ([], ["--model", "gpt-6.2-astra", "--transport", "claude"]):
        stopped = call("high_impact_irreversible", *flags)
        assert stopped["status"] == "unavailable" and stopped["attempts"] == [] and not session.exists()
    assert call("invented", "--preview")["status"] == "unavailable"


@pytest.mark.parametrize("served", [None, "gpt-6-luna", "gpt-6.1-terra"])
def test_tiered_gateway_receipt_and_no_paid_retry(monkeypatch, capsys, tmp_path, served):
    for key in ("CODEX_ADVISOR_MODEL", "NORTHSTAR_ADVISOR_MODEL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(ask_expert, "codex_auth_path", lambda: tmp_path / "missing")
    monkeypatch.setattr(ask_expert, "consult_claude", lambda *a: pytest.fail("unpinned fallback"))
    paid = []
    def send(req, timeout):
        if req.full_url.endswith("/models"):
            return _fake_response({"data": [{"id": "gpt-6.1-terra"}]})
        if req.full_url.endswith("/input_tokens"):
            return _fake_response({"input_tokens": 50})
        paid.append(json.loads(req.data)["model"])
        return _fake_response(dict(model=served, id="one", usage={"prompt_tokens": 50, "completion_tokens": 14},
            choices=[{"finish_reason": "stop", "message": {"content": "Look up the exact catalog number."}}]))
    monkeypatch.setattr(ask_expert, "urlopen", send)
    monkeypatch.setattr(sys, "argv", ["advisor", "--routing", "tiered", "--decision-kind", "query_rewrite",
                        "--base-url", "http://localhost:1/v1", "--session-file", str(tmp_path / "s.json"),
                        "--question", "Find the next query?"])
    status = ask_expert.main()
    result = json.loads(capsys.readouterr().out)
    assert (status == 0) == (served == "gpt-6.1-terra")
    assert paid == ["gpt-6.1-terra"] and result["round"] == 1 and result["model"] == served
    assert result["attempts"][0]["usage"]["output_tokens"] == 14 and result["routing"]["tier"] == "terra"
    events = [json.loads(line) for line in (tmp_path / "s.json.attempts.jsonl").read_text().splitlines()]
    assert [e["event"] for e in events] == ["started", "dispatch", "finished"]
    assert all(e["routing"] == result["routing"] for e in events)


def test_tier_changes_share_budget_and_do_not_extend_early(monkeypatch, tmp_path, capsys):
    for key in ("CODEX_ADVISOR_MODEL", "NORTHSTAR_ADVISOR_MODEL"):
        monkeypatch.delenv(key, raising=False)
    state, session = tmp_path / "state.json", tmp_path / "session.json"
    state.write_text(json.dumps(dict(task_id="T", revision="same", phase="plan", goal="Find a record.",
                               constraints=[], acceptance=["Check it."], evidence=["Two sources disagree."])))
    def invoke(args, messages):
        return {"model": args.model, "advice": "Verdict: Check.\nDo: Open record.\nVerify: Read tag.\nRisk: Stale."}
    monkeypatch.setattr(ask_expert, "consult_codex", invoke)
    def ask(kind, *flags):
        monkeypatch.setattr(sys, "argv", ["advisor", "--routing", "tiered", "--decision-kind", kind, "--transport",
                            "codex", "--state-file", str(state), "--session-file", str(session), "--question",
                            "Which source next?", *flags])
        ask_expert.main()
        return json.loads(capsys.readouterr().out)
    assert ask("tool_choice", "--max-rounds", "15")["status"] == "unavailable"
    assert ask("single_check", "--review-limit", "10")["status"] == "unavailable"
    for number in range(1, 16):
        limit = ["--review-limit", str(number + 4)] if number in (6, 11) else []
        result = ask("single_check" if number % 2 else "tool_choice", *limit)
        assert result["round"] == number and result["status"] == "ok"
        assert ask("routine_verified")["round"] == number
        if number in (5, 10, 15):
            assert ask("release")["status"] == "budget_exhausted"


@pytest.mark.parametrize(("selection", "change", "expected"), [
    ("meter.saved", False, "ok"), ("Saved meter reading", False, "invalid_advice"),
    ("meter.saved with newer arguments", False, "invalid_advice"), ("meter.saved", True, "stale"),
    ("evidence", False, "ok"),
])
def test_scoped_action_binds_registered_tool_and_arguments(monkeypatch, tmp_path, capsys, selection, change, expected):
    state_file = tmp_path / "state.json"
    catalog = [{"id": "meter.saved", "label": "Meter reading", "tool": "open_reading",
                "arguments": {"channel": "M/07", "window": [2, 5], "archived": True}},
               {"id": "meter.live", "label": "Meter reading", "tool": "read_live",
                "arguments": {"channel": "M-07", "archived": False}}]
    state = {"task_id": "fresh", "revision": "1", "phase": "decision", "goal": "Read the archived measurement.",
             "constraints": [], "evidence": [], "acceptance": ["Verify the saved reading."],
             "intent_sources": {"user": "intent.txt"}, "action_catalog": catalog}
    state_file.write_text(json.dumps(state))
    (tmp_path / "intent.txt").write_text(state["goal"])
    handoff = tmp_path / "handoff.json"
    handoff.write_text(json.dumps({"revision": "1", "phase": "decision", "quotes": [{"source": "user", "first": 1, "last": 1}],
                                  "checks": ["Read the job index."], "evidence": ["The archived reading is required."]}))
    def send(args, messages):
        assert json.loads(messages[1]["content"])["action_catalog"] == catalog
        if change:
            state["action_catalog"][0]["arguments"]["channel"] = "M/08"
            state_file.write_text(json.dumps(state))
        verdict = "NEEDS_EVIDENCE" if selection == "evidence" else "ACTION"
        return {"model": args.model, "advice": f"Verdict: {verdict}, inspect.\nDo: {selection}\nVerify: Read tag.\nRisk: None."}
    monkeypatch.setattr(ask_expert, "consult_codex", send)
    monkeypatch.setattr(sys, "argv", ["advisor", "--transport", "codex", "--routing", "tiered", "--state-file", str(state_file),
                        "--session-file", str(tmp_path / "session"), "--handoff-file", str(handoff), "--question", "Which reading?"])
    ask_expert.main()
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == expected
    if expected != "ok":
        assert result["advice_fields"] is None and "advice" not in result
    elif selection == "evidence":
        assert "action" not in result["advice_fields"]
    else:
        assert result["advice_fields"]["action"] == {k: catalog[0][k] for k in ("id", "tool", "arguments")}


@pytest.mark.parametrize("catalog", [[], [{"id": "x"}],
    [{"id": "x", "label": "same", "tool": "run", "arguments": {}}] * 2,
    [{"id": "x", "label": "label", "tool": "run", "arguments": ["paraphrase"]}]])
def test_action_catalog_rejects_unbound_entries(catalog):
    with pytest.raises(ValueError):
        ask_expert.registered_actions({"action_catalog": catalog})


def test_instructions_enforce_four_line_turn_format():
    for label in ("Verdict:", "Next:", "Prompt:", "Risk:"):
        assert label in ask_expert.ADVISOR_INSTRUCTION
        assert label in ask_expert.VISUAL_INSTRUCTION
    assert ask_expert.MAX_PACKET_CHARS == 4_000
    assert ask_expert.MAX_EXTENDED_PACKET_CHARS == 16_000


def test_v2_search_guidance_stays_tool_free_and_evidence_led():
    instruction = ask_expert.V2_INSTRUCTION.lower()
    assert "with no tools" in instruction
    assert "source authority and freshness" in instruction
    assert "provenance of prior results" in instruction
    assert "do not browse" in instruction
    scoped = ask_expert.HANDOFF_INSTRUCTION.lower()
    assert "candidate queries/actions" in scoped
    assert "do not browse" in scoped


def test_skill_names_search_recovery_triggers_and_local_quiet_path():
    skill_path = ROOT / "skills" / "advisor" / "SKILL.md"
    content = skill_path.read_text(encoding="utf-8").lower()
    assert "consult before a third" in content
    assert "current or authoritative evidence" in content
    assert "if local evidence resolves the decision" in content
    assert (skill_path.parent / "examples" / "search-decision.md").is_file()


def test_read_packet_rejects_empty_and_bloated_packets(tmp_path):
    empty_file = tmp_path / "empty.txt"
    empty_file.write_text("   \n", encoding="utf-8")
    with pytest.raises(SystemExit, match="must not be empty"):
        ask_expert.read_packet(SimpleNamespace(question=None, input_file=empty_file))

    bloated = "x" * (ask_expert.MAX_PACKET_CHARS + 1)
    with pytest.raises(SystemExit, match="limit is 4000"):
        ask_expert.read_packet(SimpleNamespace(question=bloated, input_file=None))

    ok = ask_expert.read_packet(SimpleNamespace(question="  Decision: X\nQuestion: Y?  ", input_file=None))
    assert ok == "Decision: X\nQuestion: Y?"


def test_gateway_happy_path_and_token_limit(monkeypatch):
    calls = []

    def fake_urlopen(req, timeout=75.0):
        calls.append(req.full_url)
        if req.full_url.endswith("/responses/input_tokens"):
            return _fake_response({"input_tokens": 120})
        return _fake_response({
            "id": "req_123",
            "model": "gpt-6.1-terra",
            "choices": [{
                "finish_reason": "stop",
                "message": {"content": "Verdict: Use a lock.\nNext: Add singleton.\nPrompt: Implement singleton.\nRisk: none"},
            }],
            "usage": {"prompt_tokens": 120, "completion_tokens": 25},
        })

    monkeypatch.setattr(ask_expert, "urlopen", fake_urlopen)
    monkeypatch.setenv("EXPERTS_API_KEY", "sk-secret-test")
    args = SimpleNamespace(base_url="https://gateway.example.test/v1", timeout_seconds=10.0, image_parts=[])
    result = ask_expert.call_gateway(args, "gpt-6.1-terra", [{"role": "user", "content": "hi"}])

    assert calls == [
        "https://gateway.example.test/v1/responses/input_tokens",
        "https://gateway.example.test/v1/chat/completions",
    ]
    assert result["transport"] == "gateway"
    assert result["input_tokens"] == 120
    assert "Verdict:" in result["advice"]

    # Exceeding MAX_INPUT_TOKENS aborts before chat/completions
    calls.clear()
    monkeypatch.setattr(
        ask_expert,
        "urlopen",
        lambda req, timeout=75.0: _fake_response({"input_tokens": ask_expert.MAX_INPUT_TOKENS + 1}),
    )
    with pytest.raises(RuntimeError, match="no model request was sent"):
        ask_expert.call_gateway(args, "gpt-6.1-terra", [{"role": "user", "content": "hi"}])


def test_gateway_401_redacts_api_key(monkeypatch):
    def fake_urlopen(req, timeout=75.0):
        raise HTTPError(req.full_url, 401, "Unauthorized", {}, io.BytesIO(b"bad key sk-secret-xyz"))

    monkeypatch.setattr(ask_expert, "urlopen", fake_urlopen)
    monkeypatch.setenv("EXPERTS_API_KEY", "sk-secret-xyz")
    args = SimpleNamespace(base_url="https://gateway.example.test/v1", timeout_seconds=10.0, image_parts=[])
    with pytest.raises(RuntimeError, match="HTTP 401") as exc_info:
        ask_expert.call_gateway(args, "gpt-6.1-terra", [{"role": "user", "content": "hi"}])
    assert "sk-secret-xyz" not in str(exc_info.value)


def test_consult_codex_sse_stream(monkeypatch, tmp_path):
    auth = tmp_path / "auth.json"
    auth.write_text(json.dumps({"tokens": {"access_token": "tok-1", "account_id": "acc-1"}}), encoding="utf-8")
    monkeypatch.setenv("CODEX_AUTH_FILE", str(auth))

    sse = (
        'data: {"type":"response.output_text.delta","delta":"Verdict: Keep it simple.\\nNext: Run pytest.\\nPrompt: Run pytest now.\\nRisk: none"}\n\n'
        'data: {"type":"response.completed","response":{"id":"resp_1","model":"gpt-6.1-terra","status":"completed","usage":{"input_tokens":50,"output_tokens":20,"total_tokens":70}}}\n\n'
        "data: [DONE]\n\n"
    )
    monkeypatch.setattr(ask_expert, "urlopen", lambda req, timeout=75.0: _fake_response(sse))

    args = SimpleNamespace(model="gpt-6.1-terra", timeout_seconds=10.0)
    res = ask_expert.consult_codex(args, [{"role": "user", "content": "hi"}], fallback_reason="gateway down")
    assert res["transport"] == "codex"
    assert res["fallback_reason"] == "gateway down"
    assert res["input_tokens"] == 50
    assert "Prompt:" in res["advice"]


@pytest.mark.parametrize("protocol", ["v1", "v2"])
def test_consult_claude_cli(monkeypatch, tmp_path, protocol):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "CLAUDE.md").write_text("Unrelated fixture", encoding="utf-8")
    monkeypatch.setattr(ask_expert.shutil, "which", lambda name: "/usr/bin/claude" if name == "claude" else None)

    recorded = {}

    def fake_run(cmd, input, capture_output, text, encoding, timeout, check, cwd, creationflags):
        assert creationflags == getattr(ask_expert.subprocess, "CREATE_NO_WINDOW", 0)
        recorded["cmd"] = cmd
        recorded["input"] = input
        assert Path(cwd) != tmp_path
        assert not (Path(cwd) / "CLAUDE.md").exists()
        return SimpleNamespace(
            returncode=0,
            stdout=json.dumps({
                "is_error": False,
                "result": "Verdict: Use a lock.\nNext: Add lock.\nPrompt: Add lock.\nRisk: none",
                "session_id": "sess_1",
                "usage": {"input_tokens": 40, "output_tokens": 15},
            }),
            stderr="",
        )

    monkeypatch.setattr(ask_expert.subprocess, "run", fake_run)
    args = SimpleNamespace(model="gpt-6.1-terra", timeout_seconds=10.0, protocol=protocol, effort="medium")
    res = ask_expert.consult_claude(args, "SYS", "PKT")

    assert res["transport"] == "claude"
    assert res["model"] == ("claude-cli-default" if protocol == "v1" else None)
    assert "--no-session-persistence" in recorded["cmd"]
    assert "--tools" in recorded["cmd"]
    if protocol == "v2":
        assert recorded["input"].endswith("\n\nPKT")
        assert "Verdict:, Do:, Verify:, and Risk:" in recorded["input"]
    else:
        assert recorded["input"] == "PKT"
    assert "Verdict:" in res["advice"]


def test_auto_transport_falls_back_to_claude_when_no_gateway_or_codex_auth(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("CODEX_AUTH_FILE", str(tmp_path / "missing-auth.json"))
    monkeypatch.setattr(ask_expert.shutil, "which", lambda name: "/usr/bin/claude" if name == "claude" else None)
    monkeypatch.setattr(
        ask_expert.subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(
            returncode=0,
            stdout=json.dumps({"is_error": False, "result": "Verdict: OK.\nNext: Go.\nPrompt: Go.\nRisk: none"}),
            stderr="",
        ),
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["ask_expert.py", "--question", "Decision: Test fallback?", "--base-url", ""],
    )
    rc = ask_expert.main()
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["transport"] == "claude"
    assert out["fallback_reason"] is not None


def test_fallback_keeps_one_consultation_identity(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("CODEX_AUTH_FILE", str(tmp_path / "missing-auth.json"))
    monkeypatch.setattr(ask_expert.shutil, "which", lambda name: "claude")

    def unavailable(*args):
        raise ask_expert.RouteUnavailable("Gateway unavailable before generation")

    monkeypatch.setattr(ask_expert, "call_gateway", unavailable)
    monkeypatch.setattr(ask_expert, "consult_claude", lambda *args: {
        "transport": "claude", "advice": "Verdict: Proceed.",
    })
    path = tmp_path / "receipts.jsonl"
    monkeypatch.setattr(sys, "argv", [
        "ask_expert.py", "--question", "What should I check?", "--base-url",
        "http://localhost:4444/v1", "--receipt-file", str(path),
    ])
    assert ask_expert.main() == 0
    result = json.loads(capsys.readouterr().out)
    first, second = result["attempts"]
    assert not first["dispatch_possible"] and second["dispatch_possible"]
    assert first["attempt_id"] != second["attempt_id"]
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert {event["consultation_id"] for event in [*events, first, second]} == {result["consultation_id"]}


def test_direct_cli_transports_reject_images(monkeypatch):
    monkeypatch.setattr(
        sys,
        "argv",
        ["ask_expert.py", "--transport", "claude", "--question", "Check UI", "--image", "a.png"],
    )
    with pytest.raises(SystemExit, match="text packets only"):
        ask_expert.main()


def test_compact_packet_trims_whitespace_and_blank_runs():
    raw = "Line 1   \n\n\n\nLine 2\t\n\nLine 3"
    assert ask_expert.compact_packet(raw) == "Line 1\n\nLine 2\n\nLine 3"


@pytest.mark.parametrize("limit", [1, 2, 3, 5, 10, 15])
def test_v2_round_limit_preview_is_offline_and_keeps_requested_cap(monkeypatch, capsys, limit):
    monkeypatch.setattr(ask_expert, "urlopen", lambda *a, **kw: pytest.fail("preview attempted a request"))
    monkeypatch.setattr(sys, "argv", ["ask_expert.py", "--protocol", "v2", "--preview",
                                       "--max-rounds", str(limit), "--question", "Decision: Check a cap?"])
    assert ask_expert.main() == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "preview"
    assert result["max_rounds"] == limit


@pytest.mark.parametrize("limit", [4, 6, 16])
def test_v2_round_limit_rejects_unconfigured_values_before_dispatch(monkeypatch, limit):
    monkeypatch.setattr(ask_expert, "urlopen", lambda *a, **kw: pytest.fail("invalid cap attempted a request"))
    monkeypatch.setattr(sys, "argv", ["ask_expert.py", "--protocol", "v2", "--preview",
                                       "--max-rounds", str(limit), "--question", "Decision: Check a cap?"])
    with pytest.raises(SystemExit, match="must be 1, 2, 3, 5, 10, or 15"):
        ask_expert.main()


@pytest.mark.parametrize(("current", "next_limit"), [(1, 5), (2, 5), (3, 5), (5, 10), (10, 15)])
def test_v2_round_limit_advances_only_after_exhaustion(current, next_limit):
    session = {"round": current, "max_rounds": current}
    ask_expert.validate_round_limit(session, next_limit, "v2")
    assert session == {"round": current, "max_rounds": next_limit}


def test_v2_round_limit_stage_escalation_is_monotonic_and_preserves_rounds():
    session = {"round": 5, "max_rounds": 5}
    ask_expert.validate_round_limit(session, 10, "v2")
    session["round"] = 10
    ask_expert.validate_round_limit(session, 15, "v2")
    assert session == {"round": 10, "max_rounds": 15}


@pytest.mark.parametrize(("current", "round_number", "requested"), [
    (5, 4, 10),  # extension before exhaustion
    (5, 5, 15),  # skipped stage
    (10, 10, 5),  # decreasing limit
    (15, 15, 16),  # beyond the configured maximum
    (4, 4, None),  # unsupported persisted v2 session
    (16, 16, None),
])
def test_v2_round_limit_rejects_invalid_extensions(current, round_number, requested):
    session = {"round": round_number, "max_rounds": current}
    with pytest.raises(ValueError, match="limit|stage|exhausted"):
        ask_expert.validate_round_limit(session, requested, "v2")
    assert session["max_rounds"] == current


def test_default_round_limit_remains_three():
    assert ask_expert.DEFAULT_MAX_ROUNDS == 3


def test_session_file_delta_context_and_round_budget(monkeypatch, capsys, tmp_path):
    session_file = tmp_path / "advisor-session.json"
    seen_packets = []

    def fake_claude(args, instruction, packet, fallback_reason=None):
        seen_packets.append(packet)
        return {
            "model": "claude-cli-default",
            "requested_model": args.model,
            "transport": "claude",
            "advice": f"Verdict: Round {len(seen_packets)} answer.\nNext: Step.\nPrompt: Do step.\nRisk: none",
            "advice_words": 10,
            "usage": {"input_tokens": 50, "output_tokens": 12},
            "request_id": f"s_{len(seen_packets)}",
            "elapsed_seconds": 0.1,
        }

    monkeypatch.setattr(ask_expert, "consult_claude", fake_claude)

    monkeypatch.setattr(
        sys,
        "argv",
        ["ask_expert.py", "--transport", "claude", "--session-file", str(session_file),
         "--max-rounds", "2", "--question", "Decision: R1 question?"],
    )
    assert ask_expert.main() == 0
    out1 = json.loads(capsys.readouterr().out)
    assert out1["round"] == 1
    assert out1["max_rounds"] == 2
    assert out1["cumulative_tokens"] == {"input_tokens": 50, "output_tokens": 12}

    monkeypatch.setattr(
        sys,
        "argv",
        ["ask_expert.py", "--transport", "claude", "--session-file", str(session_file),
         "--max-rounds", "2", "--question", "Delta: Ran step, saw X."],
    )
    assert ask_expert.main() == 0
    out2 = json.loads(capsys.readouterr().out)
    assert out2["round"] == 2
    assert out2["cumulative_tokens"] == {"input_tokens": 100, "output_tokens": 24}
    assert seen_packets[1].startswith("Prior Verdict: Round 1 answer.\n\nDelta: Ran step, saw X.")

    monkeypatch.setattr(
        sys,
        "argv",
        ["ask_expert.py", "--transport", "claude", "--session-file", str(session_file),
         "--max-rounds", "2", "--question", "Should not run"],
    )
    assert ask_expert.main() == 1
    out3 = json.loads(capsys.readouterr().out)
    assert out3["status"] == "budget_exhausted"
    assert len(seen_packets) == 2


def test_auto_transport_prefers_direct_codex_first(monkeypatch, capsys, tmp_path):
    auth = tmp_path / "auth.json"
    auth.write_text(json.dumps({"tokens": {"access_token": "tok-1", "account_id": "acc-1"}}), encoding="utf-8")
    monkeypatch.setenv("CODEX_AUTH_FILE", str(auth))

    sse = (
        'data: {"type":"response.output_text.delta","delta":"Verdict: Direct first.\\nNext: Go.\\nPrompt: Go.\\nRisk: none"}\n\n'
        'data: {"type":"response.completed","response":{"id":"resp_1","model":"gpt-6.1-terra","status":"completed","usage":{"input_tokens":40,"output_tokens":15,"total_tokens":55}}}\n\n'
        "data: [DONE]\n\n"
    )
    monkeypatch.setattr(ask_expert, "urlopen", lambda req, timeout=75.0: _fake_response(sse))
    monkeypatch.setattr(
        ask_expert,
        "call_gateway",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("gateway should not be called first")),
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["ask_expert.py", "--question", "Decision: Test direct #1?", "--base-url", "https://gateway.example.test/v1"],
    )
    assert ask_expert.main() == 0
    out = json.loads(capsys.readouterr().out)
    assert out["transport"] == "codex"
    assert out["fallback_reason"] is None


def _codex_sse(advice, usage=None, model="gpt-6.1-terra"):
    events = [
        {"type": "response.output_text.delta", "delta": advice},
        {"type": "response.completed",
         "response": {"status": "completed", "id": "fixture_1", "model": model, "usage": usage}},
    ]
    return _fake_response("".join(f"data: {json.dumps(event)}\n\n" for event in events))


def test_completed_advice_without_usage_keeps_one_generation(monkeypatch, capsys, tmp_path):
    auth = tmp_path / "auth.json"
    auth.write_text(json.dumps({"tokens": {"access_token": "tok", "account_id": "acct"}}), encoding="utf-8")
    monkeypatch.setenv("CODEX_AUTH_FILE", str(auth))
    session = tmp_path / "session.json"
    calls = []

    def send(request, timeout):
        calls.append(request.full_url)
        return _codex_sse("Verdict: Valid.\nNext: Go.\nPrompt: Go.\nRisk: none")

    monkeypatch.setattr(ask_expert, "urlopen", send)
    argv = ["ask_expert.py", "--session-file", str(session), "--base-url", "http://localhost:4444/v1",
            "--question", "Should it continue?"]
    monkeypatch.setattr(sys, "argv", [*argv, "--max-rounds", "1"])
    assert ask_expert.main() == 0
    out = json.loads(capsys.readouterr().out)
    assert len(calls) == 1
    assert out["advice"].startswith("Verdict:")
    assert out["usage_normalized"]["input_tokens"] is None
    assert out["cumulative_tokens"]["output_tokens"] is None
    journal = session.with_name(session.name + ".attempts.jsonl")
    assert [json.loads(line)["event"] for line in journal.read_text(encoding="utf-8").splitlines()] == [
        "started", "dispatch", "finished",
    ]

    monkeypatch.setattr(sys, "argv", argv)
    assert ask_expert.main() == 1
    assert json.loads(capsys.readouterr().out)["status"] == "budget_exhausted"
    assert len(calls) == 1


def test_timeout_after_dispatch_consumes_round_without_fallback(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("CODEX_AUTH_FILE", str(tmp_path / "auth.json"))
    (tmp_path / "auth.json").write_text(
        json.dumps({"tokens": {"access_token": "tok", "account_id": "acct"}}), encoding="utf-8",
    )
    calls = []

    def timeout(request, timeout):
        calls.append(request.full_url)
        raise TimeoutError()

    monkeypatch.setattr(ask_expert, "urlopen", timeout)
    monkeypatch.setattr(sys, "argv", [
        "ask_expert.py", "--question", "Timeout fixture", "--base-url", "http://localhost:4444/v1",
        "--session-file", str(tmp_path / "session.json"), "--max-rounds", "1",
    ])
    assert ask_expert.main() == 1
    out = json.loads(capsys.readouterr().out)
    assert len(calls) == 1
    assert out["round"] == out["unknown_usage_rounds"] == 1
    assert out["attempts"][0]["dispatch_possible"]


def test_gateway_uses_provider_usage_instead_of_preflight(monkeypatch):
    def send(req, timeout):
        if req.full_url.endswith("input_tokens"):
            return _fake_response({"input_tokens": 80})
        return _fake_response({
            "choices": [{"message": {"content": "Advice"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 110, "completion_tokens": 10},
        })

    monkeypatch.setattr(ask_expert, "urlopen", send)
    args = SimpleNamespace(base_url="http://localhost:4444/v1", timeout_seconds=10, image_parts=[])
    out = ask_expert.call_gateway(args, "gpt-6.1-terra", [{"role": "user", "content": "Test"}])
    assert out["estimated_input_tokens"] == 80
    assert out["input_tokens"] == 110
    assert out["model"] is None


def test_gateway_detects_substitution_for_an_explicit_v2_model(monkeypatch):
    def send(req, timeout):
        if req.full_url.endswith("input_tokens"):
            return _fake_response({"input_tokens": 8})
        return _fake_response({"model": "different-model", "id": "reply",
                               "usage": {"prompt_tokens": 10, "completion_tokens": 5}})

    monkeypatch.setattr(ask_expert, "urlopen", send)
    args = SimpleNamespace(base_url="http://localhost:4444/v1", timeout_seconds=10, image_parts=[], protocol="v2")
    with pytest.raises(ask_expert.GenerationError) as err:
        ask_expert.call_gateway(args, "gpt-6.1-terra", [{"role": "user", "content": "Question"}])
    assert err.value.receipt["model"] == "different-model" and err.value.receipt["request_id"] == "reply"


def test_status_on_new_session_has_no_files_or_provider_calls(monkeypatch, tmp_path, capsys):
    path = tmp_path / "new" / "session.json"
    monkeypatch.setattr(sys, "argv", ["advisor", "--session-file", str(path), "--status"])
    monkeypatch.setattr(ask_expert, "urlopen", lambda *a, **kw: pytest.fail("unexpected provider call"))
    assert ask_expert.main() == 0
    result = json.loads(capsys.readouterr().out)
    assert not result["session_exists"] and not result["dispatch_possible"] and not result["provider_receipt"]
    assert not path.parent.exists()


@pytest.mark.parametrize(("advice", "change_revision", "expected"), [
    ("Verdict: Fix the guard.\nDo: Adjust the predicate.\nVerify: Run the disk test.\nRisk: none", False, "ok"),
    ("Verdict: Fix the guard.\nDo: Adjust the predicate.\nVerify: Run the disk test.\nRisk: none", True, "stale"),
    ("Verdict: This intentionally omits Verify.\nDo: Edit.\nRisk: none", False, "invalid_advice"),
])
def test_v2_checks_reply_and_revision_without_retry(monkeypatch, capsys, tmp_path, advice, change_revision, expected):
    auth_file = tmp_path / "auth.json"
    auth_file.write_text(json.dumps({"tokens": {"access_token": "tok", "account_id": "acct"}}), encoding="utf-8")
    monkeypatch.setenv("CODEX_AUTH_FILE", str(auth_file))
    state_file = tmp_path / "state.json"
    state = {"task_id": "sample", "goal": "Fix disk check", "constraints": ["Keep signatures"],
             "phase": "verify", "revision": "r1", "acceptance": ["disk test passes"], "evidence": ["disk test failed"]}
    state_file.write_text(json.dumps(state), encoding="utf-8")
    calls = []

    def send(request, timeout):
        payload = json.loads(request.data)
        calls.append(payload)
        if change_revision:
            state_file.write_text(json.dumps({**state, "revision": "r2"}), encoding="utf-8")
        return _codex_sse(advice, {"input_tokens": 60, "output_tokens": 20})

    monkeypatch.setattr(ask_expert, "urlopen", send)
    monkeypatch.setattr(sys, "argv", [
        "ask_expert.py", "--transport", "codex", "--state-file", str(state_file),
        "--session-file", str(tmp_path / "session.json"), "--question", "Which predicate should change?",
    ])
    assert ask_expert.main() == (0 if expected == "ok" else 1)
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == expected
    if expected == "stale":
        assert result.get("advice_fields") is None and not result.get("advice")
    assert result["usage_normalized"]["input_tokens"] == 60
    assert len(calls) == 1
    assert calls[0]["reasoning"]["effort"] == "medium"
    assert calls[0]["tools"] == []
    packet = calls[0]["input"][0]["content"]
    assert "Keep signatures" in packet and "disk test failed" in packet


def test_review_tiers_are_separate_for_planning_and_each_revision(monkeypatch, capsys, tmp_path):
    state_file, session = tmp_path / "task.json", tmp_path / "session.json"
    calls = []
    monkeypatch.setattr(ask_expert, "read_codex_credentials", lambda: ("tok", "acct"))

    def send(req, timeout):
        calls.append(req)
        return _codex_sse("Verdict: Continue.\nDo: Check the boundary.\nVerify: Count calls.\nRisk: Extra call.",
                          {"input_tokens": 10, "output_tokens": 5})

    monkeypatch.setattr(ask_expert, "urlopen", send)

    def review(phase, revision, *flags):
        state_file.write_text(json.dumps(dict(task_id="task", goal="Check budgets", constraints=["Local test"],
            acceptance=["Count calls"], evidence=["Transport is recorded"], phase=phase, revision=revision)))
        monkeypatch.setattr(sys, "argv", ["advisor", "--state-file", str(state_file), "--session-file", str(session),
                            "--transport", "codex", "--question", "Which boundary?", *flags])
        ask_expert.main()
        return json.loads(capsys.readouterr().out)

    # A changed planning revision still uses the same task-wide planning allowance.
    for n in range(1, 6):
        result = review("planning", str(n))
        assert (result["status"], result["review_round"], result["max_rounds"]) == ("ok", n, 5)
    assert review("plan", "6")["next_review_limit"] == 10
    assert review("plan", "6", "--review-limit", "15")["status"] == "unavailable"
    assert len(calls) == 5
    before = session.read_bytes()
    assert review("plan", "6", "--review-limit", "10", "--preview")["remaining_rounds"] == 5
    assert session.read_bytes() == before
    for tier in (10, 15):
        for n in range(tier - 4, tier + 1):
            result = review("plan", "6", *(["--review-limit", str(tier)] if n == tier - 4 else []))
            assert (result["status"], result["review_round"], result["max_rounds"]) == ("ok", n, tier)
        denied = review("plan", "7")
        assert denied["status"] == "budget_exhausted" and denied["attempts"] == [] and len(calls) == tier
        assert denied.get("next_review_limit") == (15 if tier == 10 else None)

    for n in range(1, 16):
        flags = ["--review-limit", str(n + 4)] if n in (6, 11) else []
        result = review("qa", "v1", *flags)
        assert (result["status"], result["review_round"]) == ("ok", n)
        if n == 5:
            assert review("qa", "v1")["next_review_limit"] == 10 and len(calls) == 20
            fresh = review("qa", "v2")
            assert (fresh["review_round"], fresh["remaining_rounds"]) == (1, 4)
            assert review("qa", "v1")["remaining_rounds"] == 0 and len(calls) == 21
    assert review("qa", "v1", "--review-limit", "15")["status"] == "budget_exhausted"
    assert len(calls) == 31
    result = review("qa", "v3")
    assert (result["max_rounds"], result["remaining_rounds"], result["round"]) == (5, 4, 32)
    assert review("qa", "v1")["remaining_rounds"] == review("plan", "8")["remaining_rounds"] == 0
    assert len(calls) == 32


def test_delta_pack_keeps_constraints_and_rejects_unfitted_evidence_without_excerpt():
    state = {"goal": "Task", "phase": "Verifier", "constraints": ["Keep API"],
             "acceptance": ["Run tests"], "evidence": ["Observed: " + "x" * 4000],
             "last_advice_outcome": "The last change still failed."}
    args = SimpleNamespace(snippet=[], diff=False, error_tail=None, extended_evidence=False)
    with pytest.raises(ask_expert.PacketBudgetError, match="complete decision and evidence"):
        ask_expert.v2_packet(args, state, {"round": 1, "last_verdict": ""}, "Next step?")


def test_extended_evidence_keeps_the_complete_followup_payload():
    source = "PMP source line with original spaces  \r\n\tUnicode: café\n\n" * 100
    source += "P" * (6051 - len(source))
    patch = "+added review line\r\n-removed review line\n" * 100
    patch += "Q" * (6439 - len(patch))
    evidence = f"SOURCE\r\n{source}\r\nPATCH\r\n{patch}"
    state = {"goal": "Review the full source and patch.", "phase": "Review",
             "constraints": ["Preserve the exact evidence."], "acceptance": ["Review both artifacts."],
             "evidence": [evidence], "last_advice_outcome": "The compact packet did not fit."}
    args = SimpleNamespace(snippet=[], diff=False, error_tail=None, extended_evidence=True)
    packet = ask_expert.v2_packet(args, state, {"round": 1, "last_verdict": ""}, "Which finding matters?")
    assert len(evidence) > ask_expert.MAX_DELTA_PACKET_CHARS
    assert len(packet) <= ask_expert.MAX_EXTENDED_PACKET_CHARS
    assert packet.count(evidence) == 1


def test_preview_and_dispatch_use_identical_followup_without_spending_a_preview_round(monkeypatch, tmp_path, capsys):
    state = {"task_id": "cache", "revision": "r2", "phase": "Reproduced the stale read",
             "goal": "Fix expiry against the caller's clock. " * 15,
             "constraints": ["Keep the existing API.", "Keep the time zone."],
             "acceptance": ["The boundary test passes."],
             "last_advice_outcome": "The boundary case still fails.",
             "evidence": ["expected None " + "cached " * 30 + "at expiry=0"],
             "decision_focus": "Expire at the supplied deadline."}
    state_file, session = tmp_path / "state.json", tmp_path / "session.json"
    state_file.write_text(json.dumps(state), encoding="utf-8")
    args = ["advisor", "--protocol", "v2", "--state-file", str(state_file), "--session-file", str(session),
            "--transport", "codex", "--question", "Which check handles the boundary?"]
    monkeypatch.setattr(sys, "argv", [*args, "--preview"])
    assert ask_expert.main() == 0
    assert json.loads(capsys.readouterr().out)["packet_limit"] == 4000
    assert set(tmp_path.iterdir()) == {state_file}
    session.write_text(json.dumps({"round": 1, "task_id": "cache"}), encoding="utf-8")
    before = session.read_bytes()
    assert ask_expert.main() == 0
    preview = json.loads(capsys.readouterr().out)
    assert session.read_bytes() == before and set(tmp_path.iterdir()) == {state_file, session}
    packet = preview["packet"]
    assert preview["round"] == 1 and preview["packet_limit"] == 1000 and len(packet) <= 1000
    assert "[excerpt cut]" not in packet
    for text in [*state["constraints"], *state["acceptance"], state["last_advice_outcome"],
                 "expected None", "at expiry=0", args[-1]]:
        assert text in packet
    observed = []
    monkeypatch.setattr(ask_expert, "read_codex_credentials", lambda: ("tok", "acct"))
    def reply(req, timeout):
        observed.append(json.loads(req.data)["input"][0]["content"])
        return _codex_sse("Verdict: Expire on equality.\nDo: Fix the guard.\nVerify: Run the boundary test.\nRisk: None",
                          {"input_tokens": 200, "output_tokens": 30})
    monkeypatch.setattr(ask_expert, "urlopen", reply)
    monkeypatch.setattr(sys, "argv", args)
    assert ask_expert.main() == 0
    assert json.loads(capsys.readouterr().out)["round"] == 2
    assert observed == [packet]


def test_extended_evidence_cli_preview_and_dispatch_use_the_same_long_packet(monkeypatch, tmp_path, capsys):
    state_file, session = tmp_path / "state.json", tmp_path / "session.json"
    handoff_file, intent_file = tmp_path / "handoff.json", tmp_path / "scope.txt"
    intent_file.write_text("Review the complete source page and patch.", encoding="utf-8")
    source = "PMP source line with original spaces  \r\n\tUnicode: café\n\n" * 100
    source += "P" * (6051 - len(source))
    patch = "+added review line\r\n-removed review line\n" * 100
    patch += "Q" * (6439 - len(patch))
    evidence = f"SOURCE\r\n{source}\r\nPATCH\r\n{patch}"
    state = {"task_id": "pmp-evidence", "revision": "r1", "phase": "delivery",
             "goal": "Review the exact page and patch.", "constraints": ["Preserve evidence bytes."],
             "acceptance": ["Both original artifacts are considered."], "evidence": [],
             "intent_sources": {"scope": "scope.txt"}}
    state_file.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    handoff_file.write_text(json.dumps({"revision": "r1", "phase": "delivery",
                                        "quotes": [{"source": "scope", "first": 1, "last": 1}],
                                        "checks": ["Measured both complete files."],
                                        "evidence": [evidence]}), encoding="utf-8")
    args = ["advisor", "--protocol", "v2", "--extended-evidence", "--review-profile", "deep",
            "--state-file", str(state_file), "--handoff-file", str(handoff_file),
            "--session-file", str(session), "--transport", "codex", "--model", "gpt-6-luna", "--effort", "high",
            "--question", "Which finding matters?"]
    monkeypatch.setattr(sys, "argv", [*args, "--preview"])
    assert ask_expert.main() == 0
    preview = json.loads(capsys.readouterr().out)
    packet = preview["packet"]
    assert preview["packet_limit"] == ask_expert.MAX_EXTENDED_PACKET_CHARS
    assert preview["packet_chars"] > ask_expert.MAX_DELTA_PACKET_CHARS
    assert json.loads(packet)["evidence"] == [evidence]
    assert "  \r\n\tUnicode" in json.loads(packet)["evidence"][0]
    observed = []

    def send(request, timeout):
        body = request.data
        payload = json.loads(body)
        observed.append((len(body), payload))
        return _codex_sse("Verdict: ACCEPT.\nDo: Keep the candidate.\nVerify: Reopen both files.\nRisk: None.",
                          {"input_tokens": 3000, "output_tokens": 30}, model="gpt-6-luna")

    monkeypatch.setattr(ask_expert, "read_codex_credentials", lambda: ("tok", "acct"))
    monkeypatch.setattr(ask_expert, "urlopen", send)
    monkeypatch.setattr(sys, "argv", args)
    assert ask_expert.main() == 0
    result = json.loads(capsys.readouterr().out)
    assert result["packet_chars"] == preview["packet_chars"]
    assert len(observed) == 1
    request_bytes, payload = observed[0]
    assert request_bytes <= ask_expert.MAX_CODEX_REQUEST_BYTES
    assert payload["model"] == "gpt-6-luna" and payload["reasoning"] == {"effort": "high"}
    assert payload["tools"] == []
    assert payload["input"][-1]["content"] == packet
    dispatched_evidence = json.loads(payload["input"][-1]["content"])["evidence"][0]
    assert dispatched_evidence == evidence


def test_extended_evidence_overflow_fails_before_dispatch(monkeypatch, tmp_path, capsys):
    state_file, session = tmp_path / "state.json", tmp_path / "session.json"
    state = {"task_id": "overflow", "revision": "r1", "phase": "delivery",
             "goal": "Review full evidence.", "constraints": [], "acceptance": ["Preserve evidence."],
             "evidence": ["x" * (ask_expert.MAX_EXTENDED_PACKET_CHARS + 1)]}
    state_file.write_text(json.dumps(state), encoding="utf-8")
    before = json.dumps({"task_id": state["task_id"], "round": 1}).encode()
    session.write_bytes(before)
    calls = []
    monkeypatch.setattr(ask_expert, "consult_codex", lambda *a, **k: calls.append(a))
    monkeypatch.setattr(sys, "argv", ["advisor", "--protocol", "v2", "--extended-evidence",
                                      "--state-file", str(state_file), "--session-file", str(session),
                                      "--transport", "codex", "--question", "Which finding matters?"])
    assert ask_expert.main() == 1
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "packet_too_large" and result["attempts"] == []
    assert calls == [] and session.read_bytes() == before


def test_extended_codex_json_expansion_hits_byte_limit_before_http(monkeypatch, tmp_path, capsys):
    state_file, session = tmp_path / "state.json", tmp_path / "session.json"
    evidence = '"' * 13_000
    state = {"task_id": "json-overflow", "revision": "r1", "phase": "delivery",
             "goal": "Send complete evidence.", "constraints": [], "acceptance": ["Preserve evidence."],
             "evidence": [evidence]}
    state_file.write_text(json.dumps(state), encoding="utf-8")
    http_calls = []
    monkeypatch.setattr(ask_expert, "read_codex_credentials", lambda: ("tok", "acct"))
    monkeypatch.setattr(ask_expert, "urlopen", lambda *a, **k: http_calls.append(a))
    monkeypatch.setattr(sys, "argv", ["advisor", "--protocol", "v2", "--extended-evidence",
                                      "--state-file", str(state_file), "--session-file", str(session),
                                      "--transport", "codex", "--model", "gpt-6-luna", "--effort", "high",
                                      "--question", "Which finding matters?"])
    assert ask_expert.main() == 1
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "unavailable"
    assert "limit is 24,000 bytes" in result["error"]
    assert http_calls == [] and result["round"] == 0


def test_extended_evidence_cache_is_bound_to_the_exact_packet(monkeypatch, tmp_path, capsys):
    state_file, session = tmp_path / "state.json", tmp_path / "session.json"
    state = {"task_id": "cache-extended", "revision": "r1", "phase": "delivery",
             "goal": "Review full evidence.", "constraints": [], "acceptance": ["Preserve evidence."],
             "evidence": ["evidence payload " + "x" * 1200]}
    state_file.write_text(json.dumps(state), encoding="utf-8")
    calls = []

    def provider(args, messages):
        calls.append(messages[-1]["content"])
        return {"model": args.model,
                "advice": "Verdict: NEEDS_EVIDENCE.\nDo: Inspect the source.\nVerify: Compare the hash.\nRisk: More evidence is needed."}

    monkeypatch.setattr(ask_expert, "consult_codex", provider)
    base = ["advisor", "--protocol", "v2", "--extended-evidence", "--review-profile", "deep",
            "--state-file", str(state_file), "--session-file", str(session), "--transport", "codex"]
    monkeypatch.setattr(sys, "argv", [*base, "--question", "Which action?"])
    assert ask_expert.main() == 0
    capsys.readouterr()
    monkeypatch.setattr(sys, "argv", [*base, "--question", "Which verification?"])
    assert ask_expert.main() == 0
    capsys.readouterr()
    assert len(calls) == 2 and calls[0] != calls[1]


def test_oversize_required_state_fails_locally_with_recovery(monkeypatch, tmp_path, capsys):
    state = {"task_id": "long", "revision": "2", "goal": "a" * 1100, "phase": "test",
             "constraints": ["Preserve stable keys"], "acceptance": ["Original data reads successfully"],
             "evidence": ["A verified mismatch at offset 0"]}
    state_file, session = tmp_path / "state.json", tmp_path / "session.json"
    state_file.write_text(json.dumps(state), encoding="utf-8")
    session.write_text(json.dumps({"round": 1}), encoding="utf-8")
    before = session.read_bytes()
    monkeypatch.setattr(sys, "argv", ["advisor", "--protocol", "v2", "--state-file", str(state_file),
                                     "--session-file", str(session), "--question", "Which key?"])
    assert ask_expert.main() == 1
    failure = json.loads(capsys.readouterr().out)
    assert failure["status"] == "packet_too_large" and failure["attempts"] == []
    assert session.read_bytes() == before and not list(tmp_path.glob("*.jsonl"))
    state_file.write_text(json.dumps({**state, "decision_focus": "Repair the key lookup"}), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", [*sys.argv, "--preview"])
    assert ask_expert.main() == 0
    fixed = json.loads(capsys.readouterr().out)["packet"]
    assert all(text in fixed for text in ("Repair the key lookup", *state["constraints"], *state["acceptance"]))


@pytest.mark.parametrize("finished", [False, True])
def test_interrupted_dispatch_is_never_repeated(monkeypatch, tmp_path, capsys, finished):
    session = tmp_path / "session.json"
    journal = tmp_path / "custom.jsonl"
    session.write_text(json.dumps({"task_id": "cache", "round": 1, "unknown_usage_rounds": 1,
                                   "pending": "reserved", "journal": str(journal)}), encoding="utf-8")
    event = {"event": "finished", "task_id": "cache", "attempt_id": "reserved", "dispatch_possible": True,
             "consultation_id": "related-consultation",
             "model": "gpt-6.1-terra", "usage": {"input_tokens": 12, "output_tokens": 3}}
    journal.write_bytes(((json.dumps(event) + "\n") * 2).encode() if finished else b'{"event":')
    before = {p: p.read_bytes() for p in tmp_path.iterdir()}
    monkeypatch.setattr(ask_expert, "route_consultation", lambda *a: pytest.fail("duplicate dispatch"))
    monkeypatch.setattr(sys, "argv", ["advisor", "--session-file", str(session), "--status"])
    assert ask_expert.main() == 0
    status = json.loads(capsys.readouterr().out)
    assert before == {p: p.read_bytes() for p in tmp_path.iterdir()}
    assert status["provider_receipt"] is finished
    assert status["remaining_rounds"] == ask_expert.DEFAULT_MAX_ROUNDS - 1 and status["dispatch_possible"]
    monkeypatch.setattr(sys, "argv", ["advisor", "--session-file", str(session), "--question", "Retry?"])
    assert ask_expert.main() == 1
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == ("recovered_receipt" if finished else "dispatch_unresolved")
    assert result["round"] == 1
    assert result["unknown_usage_rounds"] == (0 if finished else 1)
    assert result["cumulative_tokens"]["input_tokens"] == (12 if finished else None)
    if finished:
        assert result["consultation_id"] == "related-consultation"
        monkeypatch.setattr(sys, "argv", ["advisor", "--session-file", str(session), "--status"])
        assert ask_expert.main() == 0
        after = json.loads(capsys.readouterr().out)
        assert after["pending_attempt"] is None
        assert after["cumulative_tokens"] == {"input_tokens": 12, "output_tokens": 3}


def test_cli_reopen_after_process_death_does_not_send_again(monkeypatch, tmp_path):
    dispatched, release = threading.Event(), threading.Event()
    generations = []

    class Gateway(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            if self.path == "/v1/responses/input_tokens":
                body = b'{"input_tokens":180}'
            elif self.path == "/v1/chat/completions":
                generations.append(self.path)
                dispatched.set()
                release.wait(15)
                body = b"{}"
            else:
                self.send_error(404)
                return
            try:
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass  # The test deliberately terminates the requesting process.

    monkeypatch.setenv("EXPERTS_API_KEY", "loopback-test")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    state, session = tmp_path / "state.json", tmp_path / "session.json"
    state.write_text(json.dumps({"task_id": "override", "revision": "1", "goal": "Preserve False",
                                 "phase": "decision", "constraints": ["Keep the API"],
                                 "acceptance": ["False survives"], "evidence": ["False now returns the default"]}),
                     encoding="utf-8")
    caller = [sys.executable, "-B", str(CALLER)]
    with ThreadingHTTPServer(("127.0.0.1", 0), Gateway) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        args = [*caller, "--transport", "gateway", "--base-url", f"http://127.0.0.1:{server.server_port}/v1",
                "--state-file", str(state), "--session-file", str(session),
                "--question", "Which lookup rule should change?"]
        process = subprocess.Popen(args, cwd=tmp_path, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            assert dispatched.wait(10)
            process.terminate()
            process.communicate(timeout=10)
            status = subprocess.run([*caller, "--status", "--session-file", str(session)], cwd=tmp_path,
                                    capture_output=True, text=True, timeout=10, check=True)
            reported = json.loads(status.stdout)
            assert reported["dispatch_possible"] is True
            assert reported["provider_receipt"] is False
            assert reported["unknown_usage_rounds"] == 1
            retry = subprocess.run(args, cwd=tmp_path, capture_output=True, text=True, timeout=10, check=False)
            assert retry.returncode == 1
            assert json.loads(retry.stdout)["status"] == "dispatch_unresolved"
            assert generations == ["/v1/chat/completions"]
        finally:
            if process.poll() is None:
                process.terminate()
                process.communicate(timeout=10)
            release.set()
            server.shutdown()
            worker.join()


def test_scoped_handoff_preserves_omission_signal_without_sending_full_intent(tmp_path):
    source = tmp_path / "request.txt"
    source.write_text("Fix mobile checkout.\nUnrelated private backlog.\n", encoding="utf-8")
    correction = tmp_path / "correction.txt"
    correction.write_text("Checkout follow-up.\nKeep checkout available to guests.\n", encoding="utf-8")
    state = {
        "revision": "r2",
        "intent_sources": {"request": source.name, "update-2": correction.name},
        "intent_updates": ["update-2"],
        "intent_update_lines": {"update-2": 2},
    }
    handoff = {
        "revision": "r2", "phase": "delivery",
        "quotes": [{"source": "request", "first": 1, "last": 1}],
        "checks": ["Checked mobile layout at 390 px."],
        "evidence": ["r2: checkout viewport screenshot recorded by executor."],
    }
    handoff_path = tmp_path / "handoff.json"
    handoff_path.write_text(json.dumps(handoff), encoding="utf-8")
    question = "Does mobile checkout meet the delivery requirements?"
    packet = ask_expert.scoped_handoff(handoff_path, tmp_path / "state.json", state, question)
    assert json.loads(packet)["unquoted_updates"] == ["update-2"]
    assert json.loads(packet)["unquoted_update_lines"] == {"update-2": 2}
    assert "Unrelated private backlog" not in packet
    assert "available to guests" not in packet

    handoff["quotes"].append({"source": "update-2", "first": 1, "last": 1})
    handoff_path.write_text(json.dumps(handoff), encoding="utf-8")
    packet = json.loads(ask_expert.scoped_handoff(handoff_path, tmp_path / "state.json", state, question))
    assert packet["unquoted_updates"] == ["update-2"]
    handoff["quotes"][-1] = {"source": "update-2", "first": 2, "last": 2}
    handoff_path.write_text(json.dumps(handoff), encoding="utf-8")
    packet = json.loads(ask_expert.scoped_handoff(handoff_path, tmp_path / "state.json", state, question))
    assert packet["constraints_or_corrections"] == ["update-2:2-2 Keep checkout available to guests."]
    assert packet["unquoted_updates"] == []

    state["revision"] = "r3"
    with pytest.raises(ValueError, match="current task revision"):
        ask_expert.scoped_handoff(handoff_path, tmp_path / "state.json", state, question)


@pytest.mark.parametrize("replace_image", [False, True])
def test_scoped_screenshot_preserves_protocol_and_checks_image_bytes(
        monkeypatch, capsys, tmp_path, replace_image):
    from hashlib import sha256
    from PIL import Image

    image_path = tmp_path / "mobile.png"
    Image.new("RGB", (12, 16), "white").save(image_path)
    image_hash = sha256(image_path.read_bytes()).hexdigest()
    (tmp_path / "request.txt").write_text("Keep the primary action visible.", encoding="utf-8")
    state_path = tmp_path / "state.json"
    state_path.write_text(json.dumps({
        "task_id": "mobile", "revision": "r1", "goal": "Fix layout", "phase": "delivery",
        "constraints": [], "acceptance": ["Primary action visible"], "evidence": [],
        "intent_sources": {"request": "request.txt"},
    }), encoding="utf-8")
    handoff_path = tmp_path / "handoff.json"
    handoff_path.write_text(json.dumps({
        "revision": "r1", "phase": "delivery", "image_sha256": [image_hash],
        "quotes": [{"source": "request", "first": 1, "last": 1}],
        "checks": ["Captured the mobile viewport"], "evidence": ["Current viewport screenshot"],
    }), encoding="utf-8")

    def gateway(args, model, messages):
        assert "Luna alone executes" in messages[0]["content"]
        assert json.loads(messages[1]["content"])["attached_image_sha256"] == [image_hash]
        assert args.image_parts[1]["type"] == "image_url"
        if replace_image:
            Image.new("RGB", (12, 16), "black").save(image_path)
        return {"status": "ok", "advice": (
            "Verdict: ACCEPT action is visible.\nDo: none\nVerify: Check viewport.\nRisk: none"
        )}

    monkeypatch.setattr(ask_expert, "call_gateway", gateway)
    monkeypatch.setattr(sys, "argv", [
        "ask_expert.py", "--transport", "gateway", "--state-file", str(state_path),
        "--session-file", str(tmp_path / "session.json"), "--handoff-file", str(handoff_path),
        "--question", "Is the primary action visible on mobile?", "--image", str(image_path),
    ])
    assert ask_expert.main() == int(replace_image)
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == ("stale" if replace_image else "ok")
    assert result["images"][0]["sha256"] == image_hash
    if replace_image:
        assert result["advice_fields"] is None
        assert "advice" not in result
    else:
        assert result["advice_fields"]["decision"] == "ACCEPT"


def test_scoped_audio_preserves_original_bytes_and_review_identity(tmp_path):
    import base64
    import wave

    clip = tmp_path / "original.wav"
    with wave.open(str(clip), "wb") as stream:
        stream.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        stream.writeframes(b"\x01\x00" * 800)
    parts, audio = ask_expert.prepare_audio([clip])
    assert base64.b64decode(parts[1]["input_audio"]["data"]) == clip.read_bytes()
    assert audio[0]["duration_seconds"] == 0.1

    (tmp_path / "request.txt").write_text("Check the original for clipping.", encoding="utf-8")
    state = {"revision": "raw1", "intent_sources": {"request": "request.txt"}}
    path = tmp_path / "handoff.json"
    handoff = {
        "revision": "raw1", "phase": "delivery",
        "quotes": [{"source": "request", "first": 1, "last": 1}],
        "checks": ["Measured peak"], "evidence": ["Original clip attached"],
        "audio_sha256": [audio[0]["sha256"]],
    }
    path.write_text(json.dumps(handoff), encoding="utf-8")
    question = "What do you hear in the original clip?"
    packet = ask_expert.scoped_handoff(path, tmp_path / "state.json", state, question, audio=audio)
    assert json.loads(packet)["attached_audio_sha256"] == handoff["audio_sha256"]

    with wave.open(str(clip), "wb") as stream:
        stream.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        stream.writeframes(b"\x02\x00" * 800)
    _, changed = ask_expert.prepare_audio([clip])
    with pytest.raises(ValueError, match="Audio bytes do not match"):
        ask_expert.scoped_handoff(path, tmp_path / "state.json", state, question, audio=changed)


def test_audio_normalization_only_removes_identical_finish_repetition():
    reply = "Verdict: ACTION identify phrase.\nDo: Check clip 1.\nVerify: Listen.\nRisk: none."
    finish = '{"toolAction":"Finishing the task","toolSummary":"Finish task"}'
    assert ask_expert.normalize_audio_advice(reply + finish + "\n" + reply) == reply
    assert ask_expert.normalize_audio_advice(finish + "\n" + reply) == reply
    finish_variant = '{"toolAction": "Finishing audio comparison task", "toolSummary": "Finish audio comparison task"}'
    assert ask_expert.normalize_audio_advice(reply + finish_variant + "\n" + reply) == reply
    consultation = '{"toolAction":"Finishing the consultation task","toolSummary":"Finish consultation task"}'
    assert ask_expert.normalize_audio_advice(reply + consultation + "\n" + reply) == reply
    changed = reply + consultation + "\n" + reply.replace("clip 1", "clip 2")
    assert ask_expert.normalize_audio_advice(changed) == changed
    mismatched = finish_variant.replace("Finish audio comparison", "Finish audio evaluation")
    assert ask_expert.normalize_audio_advice(reply + mismatched) == reply + mismatched
    conflicting = reply + finish + "\n" + reply.replace("clip 1", "clip 2")
    assert ask_expert.normalize_audio_advice(conflicting) == conflicting
    unexpected = reply + '{"toolAction":"Read other file","toolSummary":"Inspect"}'
    assert ask_expert.normalize_audio_advice(unexpected) == unexpected


def test_explicit_audio_timestamps_must_fit_the_measured_span():
    assert ask_expert.audio_timestamps_fit("Speech at 0:01-0:03.99; bed through 4s.", 3.994)
    assert not ask_expert.audio_timestamps_fit("Bed audible from 0:00 to 0:06.", 3.994)
    assert not ask_expert.audio_timestamps_fit("Speech ends at 5.2 seconds.", 3.994)


def test_scoped_text_evidence_rejects_replaced_artifacts_and_old_revisions(tmp_path):
    from hashlib import sha256

    artifact = tmp_path / "browser.log"
    artifact.write_bytes(b"Internal line\nGuest confirmation visible.\n")
    record = {"path": artifact.name, "revision": "r2", "sha256": sha256(artifact.read_bytes()).hexdigest()}
    state = {"revision": "r2", "evidence_sources": {"browser": record}}
    refs = [{"source": "browser", "first": 2, "last": 2}]
    excerpts = ask_expert.scoped_evidence(tmp_path / "state.json", state, refs)
    assert excerpts == [{"source": "browser:2-2", "log_sha256": record["sha256"],
                         "registered_for_revision": "r2", "observed": "Guest confirmation visible."}]
    with pytest.raises(ValueError, match="current registered source"):
        ask_expert.scoped_evidence(tmp_path / "state.json", {**state, "revision": "r3"}, refs)
    artifact.write_bytes(b"Internal line\nDifferent confirmation.\n")
    with pytest.raises(ValueError, match="registered hash"):
        ask_expert.scoped_evidence(tmp_path / "state.json", state, refs)


@pytest.mark.parametrize("question", ["Ship now?", "可以交付吗？", "Does the link /a?x=1 resolve?"])
def test_delivery_packet_keeps_material_criteria_and_binds_the_actual_file(tmp_path, question):
    from hashlib import sha256

    (tmp_path / "brief").write_text("Prepare the invitation.\nInternal backlog.", encoding="utf-8")
    (tmp_path / "check").write_bytes(b"Label is Info")
    (tmp_path / "invitation").write_bytes(b"Info")
    record = {"path": "check", "revision": "r2", "sha256": sha256(b"Label is Info").hexdigest(),
              "artifact_path": "invitation", "artifact_sha256": sha256(b"Info").hexdigest()}
    state = {"revision": "r2", "acceptance": ["Use the approved label Agenda."], "constraints": ["Keep the URL."],
             "last_advice_outcome": "The label was not changed.", "intent_sources": {"brief": "brief"},
             "evidence_sources": {"check": record}}
    path = tmp_path / "handoff.json"
    path.write_text(json.dumps({"revision": "r2", "phase": "delivery", "checks": ["Read saved label."],
                               "quotes": [{"source": "brief", "first": 1, "last": 1}],
                               "evidence_refs": [{"source": "check", "first": 1, "last": 1}]}))
    packet = json.loads(ask_expert.scoped_handoff(path, tmp_path/"state.json", state, question))
    assert packet["acceptance"] == state["acceptance"] and packet["constraints"] == state["constraints"]
    assert packet["last_advice_outcome"] == state["last_advice_outcome"]
    assert packet["evidence"][0]["checked_artifact_sha256"] == record["artifact_sha256"]
    assert "Internal backlog" not in packet["scope"]
    for invalid in ("?", "Ready? It passed.", "Ship now? Why?", "好了吗？可以吗？"):
        with pytest.raises(ValueError, match="question field"):
            ask_expert.scoped_handoff(path, tmp_path/"state.json", state, invalid)
    (tmp_path/"invitation").write_bytes(b"Replaced")
    with pytest.raises(ValueError, match="checked artifact"):
        ask_expert.scoped_handoff(path, tmp_path/"state.json", state, question)


def test_doctor_is_offline_and_redacts_credentials(monkeypatch, capsys):
    monkeypatch.setenv("EXPERTS_API_KEY", "private-test-value")
    monkeypatch.setenv("EXPERTS_BASE_URL", "https://invalid.example/private-route")
    monkeypatch.setattr(ask_expert, "urlopen", lambda *a, **kw: pytest.fail("doctor attempted a request"))
    monkeypatch.setattr(sys, "argv", ["ask_expert.py", "--doctor"])
    assert ask_expert.main() == 0
    output = capsys.readouterr().out
    report = json.loads(output)
    assert report["version"] == ask_expert.SKILL_VERSION and report["live_requests"] == 0
    assert [i["caller_matches"] for i in report["installations"] if i["invoked"]] == [True]
    assert "private-test-value" not in output and "private-route" not in output


def test_audio_finish_article_only_normalized_for_matching_answers():
    answer = "Verdict: ACTION\nDo: Save rising.\nVerify: Listen.\nRisk: None."
    envelope = '{"toolAction":"Finishing the task","toolSummary":"Finish the task"}'
    assert ask_expert.normalize_audio_advice(answer+envelope+answer) == answer
    prefix = '{"toolAction":"Finishing the response","toolSummary":"Finish task"}'
    assert ask_expert.normalize_audio_advice(prefix+"\n"+answer) == answer
    mismatched = answer+envelope+answer.replace("rising","falling")
    assert ask_expert.normalize_audio_advice(mismatched) == mismatched
    marker = '{"toolAction":"Finishing the interaction","toolSummary":"Finish interaction"}'
    assert ask_expert.normalize_audio_advice(answer+marker+answer) == answer
    assert ask_expert.decision_label("ACTION, save the selected clip.") == "ACTION"
    assert ask_expert.decision_label("ACCEPTED by mistake") == ""


@pytest.mark.parametrize(("known_tokens", "unknown_rounds"), [(101, 0), (20, 1)])
def test_frontier_usage_threshold_blocks_additional_dispatch(tmp_path, known_tokens, unknown_rounds):
    path = tmp_path / "session.json"
    path.write_text(json.dumps({
        "round": 1, "max_rounds": 3, "total_input_tokens": known_tokens,
        "total_output_tokens": 0, "unknown_usage_rounds": unknown_rounds,
    }), encoding="utf-8")
    args = SimpleNamespace(session_file=path, max_rounds=None, stop_after_tokens=100,
                           protocol="v2", preview=False)
    result = ask_expert.run_consultation(args, "What is the next verification step?")
    assert result["status"] == "budget_exhausted"
    assert result["attempts"] == []
    args.stop_after_tokens = None
    result = ask_expert.run_consultation(args, "What is the next verification step?")
    assert result["status"] == "budget_exhausted"
    assert result["stop_after_tokens"] == 100


@pytest.mark.parametrize(("returned_model", "extra", "error"), [
    ("different-audio-model", {}, "did not confirm the requested model alias"),
    ("audio-model", {"tool_calls": [{"id": "not-authorized"}]}, "attempted an execution tool call"),
])
def test_audio_gateway_rejects_unattributed_models_and_tool_calls(monkeypatch, returned_model, extra, error):
    def send(req, timeout):
        payload = json.loads(req.data)
        assert req.full_url.endswith("/chat/completions")
        assert "tools" not in payload
        assert payload["messages"][0]["content"][-1]["type"] == "input_audio"
        return _fake_response({"model": returned_model,
            "choices": [{"message": {"content": "Advice", **extra}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 11, "completion_tokens": 7}})

    monkeypatch.setattr(ask_expert, "urlopen", send)
    args = SimpleNamespace(base_url="http://localhost:4444/v1", timeout_seconds=10, image_parts=[],
                           audio_parts=[{"type": "input_audio", "input_audio": {"format": "wav", "data": "AA=="}}])
    with pytest.raises(ask_expert.GenerationError, match=error) as exc:
        ask_expert.call_gateway(args, "audio-model", [{"role": "user", "content": "Review"}])
    assert exc.value.receipt["usage"]["prompt_tokens"] == 11

@pytest.mark.parametrize("kind,model,effort", [
    ("single_check", "gpt-6.2-sol", "medium"), ("planning", "gpt-6.3-astra", "low"),
    ("analysis", "gpt-6.3-astra", "low"), ("acceptance", "gpt-6.3-astra", "low"),
    ("release", "gpt-6.3-astra", "high"),
])
def test_counsel_followup_and_current_graph(monkeypatch, capsys, tmp_path, kind, model, effort):
    for key in ("CODEX_ADVISOR_MODEL", "NORTHSTAR_ADVISOR_MODEL"):
        monkeypatch.delenv(key, raising=False)
    state, session = tmp_path / "state.json", tmp_path / "session.json"
    task = dict(task_id="cli", revision="r1", goal="Choose an export interface",
                phase="qa" if kind == "acceptance" else "plan", constraints=["Keep users' scripts"],
                acceptance=["Old clients continue working"], evidence=["Current command is dump"])
    if kind == "acceptance":
        register_check(tmp_path, task)
    state.write_text(json.dumps(task))
    calls = []
    def consult(args, messages):
        calls.append(messages)
        assert (args.model, args.effort) == (model, effort)
        graph = {"nodes": ["Existing scripts", "Retain alias"], "edges": [[0, "supports", 1]]}
        decision = "NEEDS_EVIDENCE" if len(calls) == 1 else "ACCEPT"
        answer = "Which clients invoke dump?" if len(calls) == 1 else "Keep the alias."
        return {"model": model, "advice": json.dumps(dict(graph=graph, decision=decision, answer=answer,
                gap={"missing": "client usage", "affects": "alias", "question": "Which clients invoke dump?"},
                criteria={"compat": "Existing clients pass the check."}))}
    monkeypatch.setattr(ask_expert, "consult_codex", consult)
    monkeypatch.setattr(sys, "argv", ["advisor", "--protocol", "v3", "--transport", "codex",
                        "--state-file", str(state), "--session-file", str(session), "--decision-kind", kind,
                        "--question", "What would you choose?"])
    assert ask_expert.main() == 0
    first = json.loads(capsys.readouterr().out)
    assert first["disposition"] == ("continue_locally" if kind == "acceptance" else "gather_evidence")
    assert ask_expert.main() == 0
    repeat = json.loads(capsys.readouterr().out)
    assert repeat["consultation_id"] == first["consultation_id"] and repeat["live_requests"] == 0
    assert len(calls) == 1
    if kind == "release":
        assert first["critical_disposition"] == "hold_critical"
    task["evidence"].append("Three deployed scripts invoke dump.")
    task["last_advice_outcome"] = "Checked the clients requested by the adviser."
    state.write_text(json.dumps(task))
    assert ask_expert.main() == 0
    second = json.loads(capsys.readouterr().out)
    assert "Three deployed scripts" in calls[-1][-1]["content"]
    assert second["review_round"] == 2 and second["disposition"] == "reviewed"
    assert second["advice_fields"]["graph"]["edges"] == [[0, "supports", 1]]
    assert second["attempts"][0]["reasoning_effort"] == effort


def test_counsel_accepts_instinct_and_rejects_malformed_graph_or_empty_qa():
    judgment = {"decision": "ADVISE", "answer": "I'd retain the alias.",
                "graph": {"nodes": ["Scripts", "Alias"], "edges": [[0, "supports", 1]]}}
    assert ask_expert.parse_counsel(json.dumps(judgment), "plan")["answer"] == judgment["answer"]
    assert ask_expert.parse_counsel(json.dumps(judgment), "qa") is None
    for edges in ([], [[0, "bad", 4]], [[0, "", 1]], [[True, "bad", 0]]):
        judgment["graph"]["edges"] = edges
        assert ask_expert.parse_counsel(json.dumps(judgment), "plan") is None
    assert ask_expert.parse_counsel("ACCEPT", "qa") is None

def register_check(directory, task, outcome="pass"):
    import hashlib
    log = directory / "check.jsonl"
    result = dict(criterion="compat", revision=task["revision"], status=outcome, observation="Checked old CLI output")
    log.write_text(json.dumps(result), encoding="utf-8")
    task["criteria"] = {"compat": dict(text=task["acceptance"][0], kind="objective",
                                       ref=dict(source="test", first=1, last=1))}
    task["evidence_sources"] = {"test": dict(revision=task["revision"], path=log.name,
                                             sha256=hashlib.sha256(log.read_bytes()).hexdigest())}


def test_grounded_evidence(tmp_path):
    task = dict(acceptance=["Old CLI works"], revision="r1")
    path = tmp_path / "state.json"
    assert ask_expert.qa_evidence(path, task)[1]["decision"] == "NEEDS_EVIDENCE"
    register_check(tmp_path, task, "fail")
    assert ask_expert.qa_evidence(path, task)[1]["decision"] == "REWORK"
    register_check(tmp_path, task)
    assert ask_expert.qa_evidence(path, task)[1] is None
    (tmp_path / "check.jsonl").write_text("changed")
    assert ask_expert.qa_evidence(path, task)[1]["decision"] == "NEEDS_EVIDENCE"


def test_typed_dependency_and_gap():
    graph = {"nodes": ["run", "ship"], "edges": [[0, "requires", 1], [1, "requires", 0]]}
    assert not ask_expert.valid_graph(graph)
    graph["edges"][1][1] = "supports"
    assert ask_expert.valid_graph(graph)
    graph["edges"].append(graph["edges"][0])
    assert not ask_expert.valid_graph(graph)
    vague = json.dumps({"decision": "NEEDS_EVIDENCE", "answer": "More."})
    assert ask_expert.parse_counsel(vague, "qa", graph_required=False) is None

def test_v3_installed_task_budget_cache_and_context(monkeypatch, tmp_path, capsys):
    state, session = tmp_path / "task.json", tmp_path / "session.json"
    task = dict(task_id="quality", revision="r1", goal="Preserve the CLI", phase="plan",
                constraints=["Keep old scripts"], acceptance=["Old CLI works"], evidence=["dump exists"])
    for name in ("CODEX_ADVISOR_MODEL", "NORTHSTAR_ADVISOR_MODEL"):
        monkeypatch.delenv(name, raising=False)
    provider_packets = []

    def provider(args, messages):
        provider_packets.append(messages[-1]["content"])
        answer = {"decision": "ACCEPT", "answer": "Keep the alias.", "criteria": {"compat": "Verified output."},
                  "graph": {"nodes": ["Existing scripts", "Alias", "Docs", "Examples"],
                            "edges": [[0, "supports", 1], [2, "requires", 3]]}}
        return {"model": args.model, "advice": json.dumps(answer), "usage": {"input_tokens": 10, "output_tokens": 5}}

    monkeypatch.setattr(ask_expert, "consult_codex", provider)

    def run(*args):
        state.write_text(json.dumps(task))
        monkeypatch.setattr(sys, "argv", ["advisor", "--state-file", str(state), "--protocol", "v3",
                            "--session-file", str(session), "--transport", "codex", "--question", "Proceed?", *args])
        ask_expert.main()
        return json.loads(capsys.readouterr().out)

    assert run()["status"] == "classification_required"
    first = run("--decision-kind", "planning")
    assert first["status"] == "ok" and len(provider_packets) == 1
    same = run("--decision-kind", "planning")
    assert same["live_requests"] == 0 and same["consultation_id"] == first["consultation_id"]
    task["graph_focus"] = {"receipt": first["consultation_id"], "nodes": [1]}
    assert run("--decision-kind", "planning")["status"] == "ok"
    assert "Existing scripts" in provider_packets[-1] and "Examples" not in provider_packets[-1]
    assert "Keep old scripts" in provider_packets[-1]
    del task["graph_focus"]
    for revision in ("r2", "r3"):
        task["revision"] = revision
        assert run("--decision-kind", "planning")["status"] == "ok"
    task["revision"] = "r4"
    assert run("--decision-kind", "planning")["budget_reason"] == "critical_reserve"
    task["phase"] = "qa"
    assert run("--decision-kind", "acceptance")["disposition"] == "continue_locally"
    register_check(tmp_path, task, "fail")
    assert run("--decision-kind", "acceptance")["disposition"] == "rework"
    assert len(provider_packets) == 4
    register_check(tmp_path, task)
    full = run("--decision-kind", "acceptance", "--preview")
    compact = run("--decision-kind", "acceptance", "--preview", "--compact-graph")
    assert compact["qa_preflight"] == {"ready": True}
    assert compact["packet_chars"] < full["packet_chars"]
    for material in ("compat", "Old CLI works", "Checked old CLI output", "test:1-1", "Keep old scripts"):
        assert material in compact["packet"]
    qa = run("--decision-kind", "acceptance")
    assert qa["advice_fields"]["criteria"]["compat"]["source"] == "test:1-1"
    assert qa["task_round"] == 5 and qa["remaining_rounds"] == 0
    assert run("--decision-kind", "acceptance")["live_requests"] == 0
    task["revision"] = "r5"
    register_check(tmp_path, task)
    assert run("--decision-kind", "acceptance")["status"] == "budget_exhausted"
    assert run("--decision-kind", "acceptance", "--review-limit", "10")["status"] == "unavailable"
    extended = run("--decision-kind", "acceptance", "--review-limit", "10", "--extension-reason", "Changed CLI")
    assert extended["task_round"] == 6 and extended["extensions"][-1]["reason"] == "Changed CLI"


def test_strict_window_reserves_full_reasoning_budget(monkeypatch):
    args = SimpleNamespace(base_url="https://meter.invalid", effort="high", strict_remaining=209)
    entry = {"max_output_tokens": 200, "supported_endpoints": ["responses"]}
    messages = [{"role": "user", "content": "Inspect current revision"}]
    sent = []
    monkeypatch.setattr(ask_expert, "count_input_tokens", lambda *args: 10)
    monkeypatch.setattr(ask_expert, "mark_dispatch", lambda args: sent.append(True))

    def send(args, request):
        payload = json.loads(request.data)
        assert payload["max_output_tokens"] == 200 and payload["reasoning"]["effort"] == "high"
        return {"status": "completed", "model": "advisor", "usage": {"input_tokens": 10, "output_tokens": 150},
                "output": [{"type": "message", "content": [{"type": "output_text", "text": "Answer"}]}]}

    monkeypatch.setattr(ask_expert, "read_provider", send)
    with pytest.raises(ask_expert.GenerationError, match="reserve"):
        ask_expert.strict_response(args, "advisor", messages, entry, None)
    with pytest.raises(ask_expert.GenerationError, match="advertise"):
        ask_expert.strict_response(args, "advisor", messages, {}, None)
    assert not sent
    args.strict_remaining += 1
    assert ask_expert.strict_response(args, "advisor", messages, entry, None)["advice"] == "Answer"
    assert len(sent) == 1


def test_final_accept_needs_criterion_coverage_and_subjective_rationale():
    subject = {"usability": {"kind": "subjective", "text": "Name is easy to remember"}}
    reply = dict(decision="ACCEPT", answer="Keep the new name.")
    def parse():
        return ask_expert.parse_counsel(json.dumps(reply), "qa", subject, graph_required=False)
    assert parse() is None
    reply["criteria"] = {"usability": ""}
    assert parse() is None
    reply["criteria"] = {"usability": "The name uses the verb customers use in support requests."}
    assert parse()["criteria"]["usability"]["kind"] == "subjective"


def test_counsel_state_classifies_model_pin_before_dispatch(monkeypatch, capsys, tmp_path):
    state = tmp_path / "state.json"
    state.write_text(json.dumps(dict(task_id="bounded", revision="r1", phase="plan", goal="Find the cause",
                     decision_kind="single_check", constraints=[], acceptance=["Distinguish causes"], evidence=[])))
    monkeypatch.setattr(sys, "argv", ["advisor", "--protocol", "v3", "--state-file", str(state),
                        "--session-file", str(tmp_path / "session.json"), "--model", "gpt-6.2-sol",
                        "--effort", "medium", "--question", "Which check?", "--preview"])
    assert ask_expert.main() == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "preview" and result["routing"]["error"] is None
    assert (result["routing"]["requested_model"], result["routing"]["reasoning_effort"]) == ("gpt-6.2-sol", "medium")

def test_v3_concurrent_and_recovered_receipt(monkeypatch, tmp_path, capsys):
    state, session = tmp_path / "task.json", tmp_path / "session.json"
    state.write_text(json.dumps(dict(task_id="lock", revision="r", phase="plan", goal="Choose approach",
                                    constraints=[], acceptance=["Explain choice"], evidence=[])))
    argv = ["--protocol", "v3", "--transport", "codex", "--decision-kind", "planning", "--state-file",
            str(state), "--session-file", str(session), "--question", "Which approach?"]
    monkeypatch.setattr(sys, "argv", ["advisor", *argv])
    count = 0

    def provider(args, messages):
        nonlocal count
        count += 1
        concurrent = subprocess.run([sys.executable, "-B", str(CALLER), *argv], capture_output=True,
                                    text=True, timeout=10)
        assert concurrent.returncode == 1 and "using this session" in json.loads(concurrent.stdout)["error"]
        return {"model": args.model, "request_id": "one", "advice": json.dumps(
                dict(decision="ADVISE", answer="Retain the alias.",
                     graph=dict(nodes=["Scripts", "Alias"], edges=[[0, "supports", 1]]))),
                "usage": {"input_tokens": 12, "output_tokens": 3}}

    monkeypatch.setattr(ask_expert, "consult_codex", provider)
    assert ask_expert.main() == 0
    original = json.loads(capsys.readouterr().out)
    saved = json.loads(session.read_text())
    # Replay the durable checkpoint after provider completion but before usage settlement.
    saved.update(pending=original["attempts"][0]["attempt_id"], unknown_usage_rounds=1,
                 total_input_tokens=0, total_output_tokens=0)
    session.write_text(json.dumps(saved))
    ask_expert.main()
    assert json.loads(capsys.readouterr().out)["status"] == "recovered_receipt"
    assert ask_expert.main() == 0
    replay = json.loads(capsys.readouterr().out)
    assert replay["consultation_id"] == original["consultation_id"] and replay["live_requests"] == 0
    assert replay["cumulative_tokens"] == {"input_tokens": 12, "output_tokens": 3} and count == 1

def test_proportional_qa_stops_after_one_check(monkeypatch, capsys, tmp_path):
    state, session = tmp_path / "task.json", tmp_path / "session.json"
    task = dict(task_id="sample", revision="r1", phase="qa", goal="Finish CLI work", constraints=[],
                acceptance=["Old CLI works", "Color", "Spacing", "Label", "Padding"], evidence=[])
    register_check(tmp_path, task)
    task["criteria"]["compat"]["impact"] = 80
    for text in task["acceptance"][1:]:
        task["criteria"][text] = {"kind": "objective", "text": text, "impact": 5}
    def run(kind="acceptance"):
        state.write_text(json.dumps(task))
        monkeypatch.setattr(sys, "argv", ["advisor", "--protocol", "v3", "--decision-kind", kind,
                            "--state-file", str(state), "--session-file", str(session), "--question", "Finish?"])
        ask_expert.main()
        return json.loads(capsys.readouterr().out)
    monkeypatch.setattr(ask_expert, "route_consultation", lambda *args: pytest.fail("unexpected paid review"))
    for _ in range(2):
        reply = run()
        assert reply["advice_fields"]["decision"] == "ACCEPT_SCOPED" and reply["live_requests"] == 0
        scope = reply["verification"]
        assert scope["budget_checks"] == 1 and scope["selected"] == scope["verified"] == ["compat"]
        assert scope["covered_weight"] == 80 and scope["total_weight"] == 100 and len(scope["remaining"]) == 4
        assert reply["disposition"] == "continue_locally"
    task["criteria"]["Color"]["required"] = True
    required = run()
    assert required["critical_disposition"] == "hold_critical" and required["disposition"] == "continue_locally"
    assert required["advice_fields"]["unverified_required"] == ["Color"]
    del task["criteria"]["Color"]["required"]
    critical = run("release")
    assert critical["critical_disposition"] == "hold_critical"
    for item in task["criteria"].values():
        item.pop("impact")
    below = run()
    assert below["advice_fields"]["decision"] == "NEEDS_EVIDENCE" and below["disposition"] == "continue_locally"
    assert below["verification"]["covered_weight"] == 1 and not below["verification"]["target_met"]
    repeat = run()
    assert repeat["advice_fields"]["stop_reason"] == "unchanged_review_scope"
    assert repeat["advice_fields"]["suggested_checks"] == [] and repeat["live_requests"] == 0


def test_status_recovers_bom_and_reports_corrupt_session_offline(tmp_path, monkeypatch, capsys):
    path = tmp_path / "private-session.json"
    monkeypatch.setattr(sys, "argv", ["advisor", "--status", "--session-file", str(path)])
    path.write_text('{"task_id":"fixture","round":0}', encoding="utf-8-sig")
    before = path.read_bytes()
    assert ask_expert.main() == 0
    assert json.loads(capsys.readouterr().out)["session_exists"]
    assert path.read_bytes() == before

    path.write_text('{"private-field":', encoding="utf-8")
    assert ask_expert.main() == 1
    failure = json.loads(capsys.readouterr().out)
    assert failure["bug_report"]["failure"] == "JSONDecodeError"
    assert failure["bug_report"]["line"] == 1
    assert "private" not in json.dumps(failure)
    assert "--status" in failure["recovery"]
    assert path.read_text() == '{"private-field":'

    monkeypatch.setattr(sys, "argv", ["advisor", "--question", "Resume?", "--session-file", str(path)])
    assert ask_expert.main() == 1
    failed_call = json.loads(capsys.readouterr().out)
    assert failed_call["bug_report"] == failure["bug_report"]
    assert failed_call["attempts"] == [] and failed_call["live_requests"] == 0
    assert "private" not in json.dumps(failed_call)
    assert path.read_text() == '{"private-field":'


@pytest.mark.parametrize("reply", [
    '{"decision":"REWORK","decision":"ACCEPT","answer":"Ship."}',
    '{"decision":"ACCEPT","answer":"truncated',
    '{"decision":"ACCEPT","answer":""}',
    '{"decision":"action","answer":"Call a tool."}',
    '{"decision":"REWORK / accept","answer":"Conflicting decisions."}',
    '{"decision":"accept","answer":"Proceed.","action":"create"}',
    '{"answer":"Proceed.","action":"create"}',
    '{"decision":"accept","answer":"Yes.","answer":"No."}',
    '???',
    '```json\n{}\n```\n```json\n{}\n```',
    'x' * 4001,
])
def test_recovery_rejects_ambiguous_or_incomplete_structured_replies(reply):
    assert ask_expert.parse_counsel(reply, "plan", allow_recovery=True) is None


def test_recovery_does_not_skip_qa_requirements():
    reply = json.dumps({"decision": "ACCEPT", "answer": "The checks pass."})
    assert ask_expert.parse_counsel(reply, "qa", {"check": {}}, allow_recovery=True) is None
    assert ask_expert.parse_counsel("ACCEPT: Good.", "qa", allow_recovery=True) is None
    variant = '{"decision":" accept ","answer":"Test the CLI."}'
    assert ask_expert.parse_counsel(variant, "qa", allow_recovery=True) is None
    assert ask_expert.parse_counsel(variant, "plan", allow_recovery=False) is None


def test_followup_uses_explicit_short_focus_only_in_current_review():
    args = SimpleNamespace(routing="counsel", extended_evidence=False, evidence_attachments=[])
    state = dict(goal="Check the entire deployment for version seven", decision_focus="Check v7",
                 phase="qa", constraints=["local only"], acceptance=["all green"],
                 evidence=["delta 1", "delta 2"])
    session = dict(round=1, last_verdict="", review_counts={"one": 1}, review_key="two")
    first = ask_expert.v2_packet(args, state, session, "Ready?")
    assert state["goal"] in first
    session["review_key"] = "one"
    delta = ask_expert.v2_packet(args, state, session, "Ready?")
    assert delta == first.replace(state["goal"], state["decision_focus"])
    del state["decision_focus"]
    assert ask_expert.v2_packet(args, state, session, "Ready?") == first
