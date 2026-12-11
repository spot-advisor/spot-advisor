"""Wire-level regressions for recovery, accounting and review identity."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zipfile import ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[1]
CALLER = ROOT / "skills/advisor/scripts/ask_expert.py"


@pytest.fixture
def gateway(tmp_path):
    state = {"reject": False, "requests": [], "generations": 0, "criteria": {},
             "usage": {"input_tokens": 50, "output_tokens": 20}}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, data, status=200):
            self.send_response(status)
            if status == 429 and state.get("confirm_rejection"):
                self.send_header("X-Spot-Advisor-Attempt-ID", self.headers["X-Spot-Advisor-Attempt-ID"])
                self.send_header("X-Spot-Advisor-Generation", "not_generated")
            self.end_headers()
            self.wfile.write(json.dumps(data).encode())

        def do_GET(self):
            self.reply({"data": [{"id": model, "max_output_tokens": 1000, "supported_endpoints": ["responses"]}
                                 for model in ("gpt-6.2-sol", "gpt-6.3-astra")]})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path.endswith("/input_tokens"):
                return self.reply({"input_tokens": 50})
            state["requests"].append((self.headers.get("X-Spot-Advisor-Attempt-ID"), body))
            if state["reject"]:
                return self.reply({"error": "rate limited"}, 429)
            state["generations"] += 1
            answer = json.dumps({"decision": "ACCEPT", "answer": "Keep alias.", "criteria": state["criteria"]})
            answer = state.get("raw_answer", answer)
            receipt = {"model": body["model"], "id": "response-1", "usage": state["usage"]}
            if self.path.endswith("/responses"):
                self.reply({**receipt, "status": "completed", "output": [{"type": "message", "content": [
                    {"type": "output_text", "text": answer}]}]})
            else:
                self.reply({**receipt, "choices": [{"message": {"content": answer}, "finish_reason": "stop"}]})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    route = f"http://127.0.0.1:{server.server_port}/v1"
    task = dict(task_id="repair", revision="r1", goal="Evaluate alias", phase="plan",
                constraints=[], evidence=[], acceptance=["Readable"])
    statefile = tmp_path / "state.json"
    session = tmp_path / "session.json"
    ledger = tmp_path / "gateway.jsonl"
    env = {**os.environ, "EXPERTS_API_KEY": "", "SPOT_ADVISOR_ACCOUNTING_LEDGER": str(ledger),
           "EXPERTS_BASE_URL": route, "CODEX_AUTH_FILE": str(tmp_path / "missing-auth")}
    for name in ("CODEX_ADVISOR_MODEL", "NORTHSTAR_ADVISOR_MODEL"):
        env.pop(name, None)

    def run(*extra, kind="single_check", question="Approve?", caller=CALLER, compact=True):
        args = ["--session-file", str(session)]
        if "--reconcile-attempt" not in extra:
            statefile.write_text(json.dumps(task), encoding="utf-8")
            args += ["--protocol", "v3", "--decision-kind", kind, "--state-file", str(statefile),
                     "--transport", "gateway", "--question", question]
            if compact:
                args.append("--compact-graph")
        proc = subprocess.run([sys.executable, "-B", str(caller), *args, *extra], env=env,
                              capture_output=True, text=True, timeout=15)
        assert proc.stdout, proc.stderr
        return json.loads(proc.stdout)

    state["env"] = env
    try:
        yield state, task, run, ledger, route
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_clean_zip_install_sends_the_problem_solving_prompt(gateway, tmp_path):
    from scripts.install_skill import install

    archive = tmp_path / "advisor.zip"
    runpy.run_path(str(ROOT / "site/build.py"))["write_skill_zip"](archive)
    with ZipFile(archive) as package:
        package.extractall(tmp_path / "unpacked")
    skill = tmp_path / "fresh/.agents/skills/advisor"
    install(skill, tmp_path / "unpacked/advisor")
    reference = "references/problem-solving.md"
    assert f"({reference})" in (skill / "SKILL.md").read_text(encoding="utf-8")
    assert (skill / reference).is_file()
    caller = skill / "scripts/ask_expert.py"
    server, _, run, _, _ = gateway
    assert run(caller=caller, kind="planning")["status"] == "ok"
    body = server["requests"][0][1]
    messages = body.get("input", body.get("messages"))
    guidance = next(item["content"] for item in messages if item["role"] == "developer")
    if isinstance(guidance, list):
        guidance = "".join(block["text"] for block in guidance)
    assert guidance.startswith(runpy.run_path(str(caller))["COUNSEL_INSTRUCTION"])
    assert "Spot Advisor" in guidance
    assert "Gause" not in guidance


def test_metadata_replay_and_changed_evidence(gateway):
    server, task, run, _, _ = gateway
    original = run()
    task["client_timestamp"] = "later"
    replay = run()
    assert replay["live_requests"] == 0 and replay["consultation_id"] == original["consultation_id"]
    assert replay["usage_normalized"]["output_tokens"] == 20
    assert replay["incremental_usage"] == {"input_tokens": 0, "output_tokens": 0}
    task["evidence"].append("New alias is public.")
    assert run()["live_requests"] == 1
    assert server["generations"] == 2


def test_critical_reviews_all_subjective_criteria(gateway):
    server, task, run, _, _ = gateway
    task.update(phase="qa", acceptance=["Readable", "Simple"], criteria={
        k: {"kind": "subjective", "text": k.title()} for k in ("readable", "simple")})
    server["criteria"] = {"readable": "Clear verb", "simple": "One alias"}
    result = run(kind="release")
    assert result["advice_fields"]["decision"] == "ACCEPT"
    assert server["generations"] == 1
    assert set(run(kind="release", question="Review again?")["verification"]["verified"]) == set(server["criteria"])
    assert all(k in str(server["requests"][0][1]) for k in server["criteria"])


def test_qa_recovers_after_authoritative_rejection(gateway):
    server, task, run, ledger, route = gateway
    task.update(phase="qa", criteria={"a": {"text": "Readable", "kind": "subjective"}})
    server.update(reject=True, criteria={"a": "Clear verb"})
    fail = run("--stop-after-tokens", "1500", kind="acceptance")
    assert fail["status"] == "rate_limited"
    attempt = server["requests"][0][0]
    assert attempt == fail["original_attempt_id"]
    server["reject"] = False
    assert run(kind="acceptance", question="Accept now?")["status"] == "dispatch_unresolved"
    assert len(server["requests"]) == 1
    row = {"attempt_id": attempt, "route": route, "outcome": "not_generated"}
    ledger.write_text(json.dumps({**row, "route": "different"}) + "\n")
    assert run("--reconcile-attempt", attempt)["status"] == "reconciliation_required"
    ledger.write_text(json.dumps(row) + "\n")
    for _ in range(2):
        settled = run("--reconcile-attempt", attempt)
        assert settled["status"] == "reconciled" and settled["unknown_usage_rounds"] == 0
    ok = run(kind="acceptance")
    assert ok["advice_fields"]["decision"] == "ACCEPT"
    assert ok["task_round"] == 2 and ok["cumulative_tokens"] == {"input_tokens": 50, "output_tokens": 20}
    assert len(server["requests"]) == 2 and server["generations"] == 1


def test_full_window_boundary_on_wire(gateway):
    server, _, run, _, _ = gateway
    assert run("--strict-total-tokens", "1050")["status"] == "ok"
    assert run(question="Again with new question?")["status"] == "budget_exhausted"
    assert server["generations"] == 1


def test_insufficient_window_sends_nothing(gateway):
    server, _, run, _, _ = gateway
    assert run("--strict-total-tokens", "1049")["status"] == "budget_exhausted"
    assert not server["requests"]


def test_partial_usage_and_concurrent_reconciliation(gateway):
    from concurrent.futures import ThreadPoolExecutor

    server, _, run, ledger, route = gateway
    server["usage"] = {"input_tokens": 50}
    first = run("--stop-after-tokens", "500")
    assert first["status"] == "ok" and first["unknown_usage_rounds"] == 1
    assert run()["consultation_id"] == first["consultation_id"]
    attempt = server["requests"][0][0]
    proof = {"attempt_id": attempt, "route": route, "outcome": "generated",
             "usage": {"input_tokens": 50, "output_tokens": 20}}
    ledger.write_text(json.dumps(proof) + "\n")
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: run("--reconcile-attempt", attempt), range(2)))
    assert any(r["status"] == "reconciled" for r in results)
    settled = run("--reconcile-attempt", attempt)
    assert settled["cumulative_tokens"] == proof["usage"] and settled["unknown_usage_rounds"] == 0
    replay = run()
    assert replay["live_requests"] == 0 and replay["usage_normalized"]["output_tokens"] == 20
    assert server["generations"] == 1
    proof["usage"]["output_tokens"] = 21
    ledger.write_text(json.dumps(proof) + "\n")
    assert run("--reconcile-attempt", attempt)["status"] == "reconciliation_required"


def test_legacy_false_qa_marker_and_valid_receipt(gateway, tmp_path):
    server, task, run, _, _ = gateway
    task.update(phase="qa", criteria={"a": {"text": "Readable", "kind": "subjective"}})
    server.update(criteria={"a": "Clear verb"})
    first = run(kind="acceptance")
    session = tmp_path / "session.json"
    saved = json.loads(session.read_bytes())
    cached = next(v for v in saved["consultations"].values() if v.get("original_attempt_id"))
    for field in ("usage_normalized", "prior_verdict", "packet_sha256"):
        cached.pop(field)
    session.write_text(json.dumps(saved))
    replay = run(kind="acceptance")
    assert replay["consultation_id"] == first["consultation_id"] and replay["usage_normalized"]["input_tokens"] == 50
    cached.update(status="rate_limited", advice_fields=None)
    session.write_text(json.dumps(saved))
    result = run(kind="acceptance", question="Review again?")
    assert result["status"] == "dispatch_unresolved"
    assert server["generations"] == 1


def test_installed_gate_reconciles_and_forwards_usage(gateway, tmp_path):
    import hashlib

    server, _, _, ledger, route = gateway
    adapter = ROOT / "integrations/codex"
    home = tmp_path / "codex"
    gate = home / "hooks/spot_advisor/review_gate.py"
    env = server["env"]

    def cli(*args, input_text=None):
        proc = subprocess.run([sys.executable, "-B", str(gate), *args], input=input_text,
                              capture_output=True, text=True, env=env, check=True, timeout=15)
        return json.loads(proc.stdout)

    subprocess.run([sys.executable, str(adapter / "install.py"), "--codex-home", str(home),
                    "--advisor", str(CALLER), "--routing", "counsel", "--review-profile", "deep"], check=True)
    identity = ["test-session", "turn-1"]
    task_id = hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:32]
    cli("hook", input_text=json.dumps({"session_id": identity[0], "turn_id": identity[1],
                                       "cwd": str(tmp_path), "hook_event_name": "UserPromptSubmit"}))
    review = ["review", task_id, "plan", "Keep alias", "Alias exists", "Keep?", "--compact-graph",
              "--decision-kind", "single_check"]
    server["reject"] = True
    fail = cli(*review)
    assert fail["status"] == "rate_limited" and fail["unknown_usage_rounds"] == 1
    attempt = fail["original_attempt_id"]
    ledger.write_text(json.dumps({"attempt_id": attempt, "route": route, "outcome": "not_generated"}) + "\n")
    assert cli("reconcile", task_id, "--reconcile-attempt", attempt)["status"] == "reconciled"
    server["reject"] = False
    fresh, replay = cli(*review), cli(*review)
    assert fresh["incremental_usage"] == {"input_tokens": 50, "output_tokens": 20}
    assert replay["usage_normalized"] == fresh["usage_normalized"]
    assert replay["incremental_usage"] == {"input_tokens": 0, "output_tokens": 0}
    assert fresh["consultation_id"] == replay["consultation_id"] and server["generations"] == 1


@pytest.mark.parametrize("options", [[], ["--strict-total-tokens", "1050"]])
def test_confirmed_rejection_allows_explicit_retry(gateway, options):
    server, _, run, _, _ = gateway
    server.update(reject=True, confirm_rejection=True)
    refused = run(*options)
    assert refused["status"] == "rate_limited" and refused["unknown_usage_rounds"] == 0
    assert refused["task_round"] == 1 and refused["incremental_usage"] == {"input_tokens": 0, "output_tokens": 0}
    server["reject"] = False
    assert run()["status"] == "ok"
    assert len(server["requests"]) == 2 and server["generations"] == 1


def test_reconcile_interrupted_attempt_without_a_finished_record(gateway, tmp_path):
    server, _, run, ledger, route = gateway
    server["reject"] = True
    failure = run()
    attempt = failure["original_attempt_id"]
    path = tmp_path / "session.json"
    saved = json.loads(path.read_bytes())
    saved["pending"] = attempt
    path.write_text(json.dumps(saved))
    journal = Path(saved["journal"])
    rows = journal.read_text().splitlines()
    assert json.loads(rows[-1])["event"] == "finished"
    journal.write_text("\n".join(rows[:-1]) + "\n")
    assert run(question="Updated question?")["status"] == "dispatch_unresolved"
    ledger.write_text(json.dumps({"attempt_id": attempt, "route": route, "outcome": "not_generated"}) + "\n")
    assert run("--reconcile-attempt", attempt)["unknown_usage_rounds"] == 0
    server["reject"] = False
    assert run()["task_round"] == 2 and server["generations"] == 1


@pytest.mark.parametrize("answer, decision, repair", [
    ('```json\n{"decision":"ACCEPT","answer":"Keep the alias."}\n```', "ACCEPT", "json_fence"),
    ('{"decision":"REWORK","answer":"Fix stderr.","graph":{"edges":[]}}', "REWORK", "graph_omitted"),
    ('{"answer":"Verify the backup."}', "ADVISE", "advice_only"),
    ('{"decision":" accept ","answer":"Try the CLI."}', "ADVISE", "decision_label"),
    ('{"decision":"Advice","answer":"Try the CLI."}', "ADVISE", "decision_label"),
    ('{"decision":" rework ","answer":"Fix stdout."}', "REWORK", "decision_label"),
    ('{"decision":"needs_evidence","answer":"Which ID?"}', "NEEDS_EVIDENCE", "decision_label"),
    ('{"decision":"NEEDS_EVIDENCE","answer":"Which tool failed?"}', "NEEDS_EVIDENCE", "gap_in_answer"),
    ("Use the first failing check.", "ADVISE", "plain_text"),
    ("REWORK: Restore the original stdout.", "REWORK", "plain_text"),
    ("ACCEPT: Publish the patch.", "ADVISE", "plain_text"),
])
def test_recover_readable_plan_and_reuse_same_receipt(gateway, answer, decision, repair):
    fixture, _, run, _, _ = gateway
    fixture["raw_answer"] = answer
    first = run(kind="planning", compact=False)
    assert first["status"] == "ok" and first["advice_fields"]["decision"] == decision
    assert repair in first["advice_fields"]["format_recovery"]
    assert "graph" not in first["advice_fields"]
    again = run(kind="planning", compact=False)
    assert again["consultation_id"] == first["consultation_id"]
    assert again["advice_fields"] == first["advice_fields"]
    assert again["live_requests"] == 0 and fixture["generations"] == 1


@pytest.mark.parametrize("kind", ["release", "study_authorization", "high_impact_irreversible"])
def test_critical_decision_cannot_use_recovered_prose(gateway, kind):
    fixture, _, run, _, _ = gateway
    fixture["raw_answer"] = "ACCEPT: Proceed."
    result = run(kind=kind, compact=False)
    assert result["status"] == "invalid_advice"
    assert result["disposition"] == "hold_critical"
