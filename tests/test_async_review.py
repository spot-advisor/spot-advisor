"""Offline caller-level checks for the installed non-blocking review bridge."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

import pytest


ROOT = Path(__file__).resolve().parents[1]
ADAPTER = ROOT / "integrations/codex"
INSTALLER = ADAPTER / "install.py"
FAKE_ADVISOR = r"""
import argparse, json, os, sqlite3, sys, time
from pathlib import Path
p = argparse.ArgumentParser(add_help=False)
for key in ('state-file', 'session-file', 'trigger', 'question', 'review-profile', 'decision-kind',
            'routing', 'model', 'critical-model', 'review-limit'):
    p.add_argument('--' + key)
p.add_argument('--preview', action='store_true')
a, _ = p.parse_known_args()
state = json.load(open(a.state_file, encoding='utf-8'))
if a.preview:
    packet = json.dumps({'state': state, 'decision_kind': a.decision_kind}, sort_keys=True)
    if os.getenv("FAKE_PRIOR_VERDICT"):
        packet += " prior decision"
    print(json.dumps({'status': 'preview', 'packet': packet, 'task_id': state['task_id'],
                      'revision': state['revision'], 'routing': {'mode': 'counsel', 'decision_kind': a.decision_kind},
                      'live_requests': 0}))
    sys.exit(0)
log = os.environ['FAKE_ADVISOR_LOG']
with open(log, 'a', encoding='utf-8') as stream:
    stream.write(json.dumps({'state': state, 'decision_kind': a.decision_kind}) + '\n')
    stream.flush()
if os.environ.get('FAKE_ADVISOR_MODE') == 'crash':
    os._exit(37)
if os.environ.get('FAKE_ADVISOR_MODE') in ('reconcile_crash', 'not_generated', 'invalid_advice', 'mismatched_dispatch'):
    task, revision = state['task_id'], state['revision']
    session_file = Path(a.session_file)
    async_db = session_file.parents[2] / 'async_reviews.sqlite3'
    with sqlite3.connect(async_db) as con:
        row = con.execute('SELECT request_json FROM reviews WHERE task=? AND status="running" ORDER BY created DESC LIMIT 1',
                          (task,)).fetchone()
    captured = json.loads(row[0])
    model, kind = 'gpt-6.3-astra', a.decision_kind
    receipt, attempt_id = 'fixture-' + task[:8], 'attempt-' + task[:8]
    generated = os.environ.get('FAKE_ADVISOR_MODE') == 'reconcile_crash'
    attempt = dict(event='finished', status='ok' if generated else 'not_generated',
                   generation_outcome=None if generated else 'not_generated',
                   attempt_id=attempt_id, dispatch_possible=True,
                   task_id=task, revision=revision, model=model, reasoning_effort='low',
                   routing={'mode':'counsel', 'decision_kind':kind}, consultation_id=receipt,
                   packet_sha256=captured['advisor_packet_sha256'])
    journal = session_file.with_name(session_file.name + '.attempts.jsonl')
    if os.environ.get('FAKE_ADVISOR_MODE') in ('invalid_advice', 'mismatched_dispatch'):
        attempt.pop('generation_outcome')
        dispatch = dict(attempt, event='dispatch', status=None, dispatch_possible=True)
        if os.environ['FAKE_ADVISOR_MODE'] == 'mismatched_dispatch':
            dispatch['attempt_id'] = "another-attempt"
        attempt.update(status="invalid_advice", dispatch_possible=True, usage={"output_tokens": 281})
        with journal.open('a', encoding='utf-8') as stream:
            for event in (dispatch, attempt):
                stream.write(json.dumps(event) + '\n')
        sys.exit(1)
    with journal.open('a', encoding='utf-8') as stream:
        stream.write(json.dumps(attempt) + '\n')
        stream.flush()
    if generated:
        cached = dict(status='ok', advice='Recovered from the original session.',
                      advice_fields={'verdict':'ACCEPT. Recovered receipt matches the captured request.'},
                      model=model, task_id=task, revision=revision, consultation_id=receipt,
                      original_attempt_id=attempt_id, contract='grounded-2')
        session_file.write_text(json.dumps({'consultations': {'fixture': cached}}), encoding='utf-8')
    os._exit(37)
release = os.environ.get('FAKE_ADVISOR_RELEASE')
if release:
    deadline = time.time() + 20
    while not os.path.exists(release) and time.time() < deadline:
        time.sleep(0.02)
    if not os.path.exists(release):
        os._exit(38)
task, revision = state['task_id'], state['revision']
model = a.model or 'gpt-6.3-astra'
kind = a.decision_kind or 'ordinary'
receipt = 'fixture-' + task[:8]
advice = os.environ.get('FAKE_ADVISOR_ADVICE', 'Use the captured packet.')
attempt = dict(status='ok', dispatch_possible=True, model=model, task_id=task,
               revision=revision, reasoning_effort='low',
               routing={'mode': 'counsel', 'decision_kind': kind}, consultation_id=receipt)
print(json.dumps(dict(status='ok', disposition='reviewed', task_id=task, revision=revision,
                      consultation_id=receipt, model=model, attempts=[attempt], advice=advice,
                      contract='grounded-2',
                      advice_fields={'verdict':'ACCEPT. The captured evidence supports the plan.'})))
"""


def install(home, advisor, *extra):
    return subprocess.run([sys.executable, str(INSTALLER), "--codex-home", str(home), "--advisor", str(advisor),
                           *extra], capture_output=True, text=True, check=True, timeout=10)


def task_for(gate, session, turn):
    task = hashlib.sha256(json.dumps([session, turn]).encode()).hexdigest()[:32]
    payload = {"hook_event_name": "PreToolUse", "session_id": session, "turn_id": turn,
               "tool_name": "apply_patch", "tool_input": {}}
    result = subprocess.run([sys.executable, str(gate), "hook"], input=json.dumps(payload),
                            capture_output=True, text=True, check=True, timeout=10)
    assert json.loads(result.stdout) == {}
    return task


def packet_file(path, *, goal="Captured plan", evidence="Observed evidence", question="Which step first?",
                acceptance=None, constraints=None):
    path.write_text(json.dumps({"goal": goal, "evidence": evidence, "question": question,
                                "acceptance": acceptance or ["Preserve the existing task identity"],
                                "constraints": constraints or ["Use one review"]}), encoding="utf-8")
    return path


def command(script, *args):
    return [sys.executable, str(script), *map(str, args)]


def status_until(script, review_id, terminal, timeout=20):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = subprocess.run(command(script, "status", review_id), capture_output=True, text=True,
                                check=True, timeout=5)
        value = json.loads(result.stdout)
        if value["status"] in terminal:
            return value
        time.sleep(0.05)
    raise AssertionError(f"Review {review_id} did not reach {terminal} before timeout")


def provider_calls(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_installed_submit_is_prompt_duplicate_safe_and_recovers_receipt(tmp_path, monkeypatch):
    home = tmp_path / "codex home"
    advisor = tmp_path / "fake advisor.py"
    advisor.write_text(FAKE_ADVISOR, encoding="utf-8")
    install(home, advisor, "--review-profile", "deep", "--routing", "counsel")
    root = home / "hooks/spot_advisor"
    bridge, gate = root / "async_review.py", root / "review_gate.py"
    assert bridge.is_file()
    task = task_for(gate, "async-session", "turn-one")
    log, release = tmp_path / "provider.jsonl", tmp_path / "release.signal"
    monkeypatch.setenv("FAKE_ADVISOR_LOG", str(log))
    monkeypatch.setenv("FAKE_ADVISOR_RELEASE", str(release))
    monkeypatch.setenv("PYTHONIOENCODING", "cp1252")
    monkeypatch.setenv("FAKE_ADVISOR_ADVICE", "Stan’s café — 已核对")
    original = packet_file(tmp_path / "packet.json", goal="Plan for Stan’s café",
                           evidence="  观察结果—Observed\nwith a second line  ", question="Which step first? “one” ?",
                           acceptance=["  Preserve the existing task identity  ", "Keep the second criterion"])
    duplicate = packet_file(tmp_path / "same packet.json", goal="Plan for Stan’s café",
                            evidence="  观察结果—Observed\nwith a second line  ", question="Which step first? “one” ?",
                            acceptance=["  Preserve the existing task identity  ", "Keep the second criterion"])

    started = time.monotonic()
    submitted = subprocess.run(command(bridge, "submit", task, "--packet-file", original,
                                        "--decision-kind", "planning"), capture_output=True,
                               text=True, check=True, timeout=3)
    elapsed = time.monotonic() - started
    job = json.loads(submitted.stdout)
    assert elapsed < 3
    assert job["review_id"] and job["revision"] == "plan-0"
    assert job["decision_kind"] == "planning"

    # Alter the caller's file after submit. The worker uses the immutable stored copy.
    packet_file(original, goal="Changed after submit", evidence="Changed evidence", question="Different question?")
    duplicate_result = subprocess.run(command(bridge, "submit", task, "--packet-file", duplicate,
                                                "--decision-kind", "planning"), capture_output=True,
                                  text=True, check=True, timeout=3)
    duplicate_job = json.loads(duplicate_result.stdout)
    assert duplicate_job["review_id"] == job["review_id"]

    competing = packet_file(tmp_path / "competing.json", goal="Another request")
    blocked = subprocess.run(command(bridge, "submit", task, "--packet-file", competing,
                                     "--decision-kind", "planning"), capture_output=True, text=True, timeout=3)
    assert blocked.returncode == 2 and "active review" in blocked.stderr
    assert len(provider_calls(log)) == 1
    captured = provider_calls(log)[0]
    assert captured["state"]["goal"] == "Plan for Stan’s café"
    assert captured["state"]["evidence"] == ["  观察结果—Observed\nwith a second line  "]
    assert captured["state"]["acceptance"] == ["  Preserve the existing task identity  ", "Keep the second criterion"]
    assert captured["decision_kind"] == "planning"

    release.touch()
    finished = status_until(bridge, job["review_id"], {"complete"})
    assert finished["task_id"] == task
    assert finished["decision_kind"] == "planning" and finished["revision"] == "plan-0"
    assert finished["result"]["consultation_id"] == "fixture-" + task[:8]
    assert finished["result"]["advice"] == "Stan’s café — 已核对"
    replay = subprocess.run(command(bridge, "submit", task, "--packet-file", duplicate,
                                    "--decision-kind", "planning"), capture_output=True,
                           text=True, check=True, timeout=3)
    assert json.loads(replay.stdout)["review_id"] == job["review_id"]
    assert len(provider_calls(log)) == 1


def test_crashed_worker_becomes_unknown_and_is_never_retried(tmp_path, monkeypatch):
    home = tmp_path / "codex"
    advisor = tmp_path / "provider.py"
    advisor.write_text(FAKE_ADVISOR, encoding="utf-8")
    install(home, advisor, "--review-profile", "deep", "--routing", "counsel")
    bridge, gate = home / "hooks/spot_advisor/async_review.py", home / "hooks/spot_advisor/review_gate.py"
    task = task_for(gate, "crash-session", "turn-one")
    log = tmp_path / "crash-provider.jsonl"
    monkeypatch.setenv("FAKE_ADVISOR_LOG", str(log))
    monkeypatch.delenv("FAKE_ADVISOR_RELEASE", raising=False)
    monkeypatch.setenv("FAKE_ADVISOR_MODE", "crash")
    packet = packet_file(tmp_path / "crash.json")
    submitted = subprocess.run(command(bridge, "submit", task, "--packet-file", packet,
                                        "--decision-kind", "planning"), capture_output=True,
                               text=True, check=True, timeout=3)
    job = json.loads(submitted.stdout)
    result = status_until(bridge, job["review_id"], {"unknown"})
    assert "No retry" in result["error"]
    assert len(provider_calls(log)) == 1
    duplicate = subprocess.run(command(bridge, "submit", task, "--packet-file", packet,
                                       "--decision-kind", "planning"), capture_output=True,
                              text=True, check=True, timeout=3)
    assert json.loads(duplicate.stdout)["review_id"] == job["review_id"]
    competing = packet_file(tmp_path / "blocked.json", goal="Different plan")
    rejected = subprocess.run(command(bridge, "submit", task, "--packet-file", competing,
                                      "--decision-kind", "planning"), capture_output=True,
                             text=True, timeout=3)
    assert rejected.returncode == 2 and "unknown" in rejected.stderr
    assert len(provider_calls(log)) == 1


def test_status_reconciles_original_receipt_without_replay(tmp_path, monkeypatch):
    home = tmp_path / "codex"
    advisor = tmp_path / "provider.py"
    advisor.write_text(FAKE_ADVISOR, encoding="utf-8")
    install(home, advisor, "--review-profile", "deep", "--routing", "counsel")
    bridge, gate = home / "hooks/spot_advisor/async_review.py", home / "hooks/spot_advisor/review_gate.py"
    task = task_for(gate, "reconcile-session", "turn-one")
    log = tmp_path / "reconcile-provider.jsonl"
    monkeypatch.setenv("FAKE_ADVISOR_LOG", str(log))
    monkeypatch.setenv("FAKE_ADVISOR_MODE", "reconcile_crash")
    monkeypatch.delenv("FAKE_ADVISOR_RELEASE", raising=False)
    packet = packet_file(tmp_path / "reconcile.json")
    submitted = subprocess.run(command(bridge, "submit", task, "--packet-file", packet,
                                        "--decision-kind", "planning"), capture_output=True,
                               text=True, check=True, timeout=3)
    job = json.loads(submitted.stdout)
    result = status_until(bridge, job["review_id"], {"complete"})
    assert result["result"]["reconciled"] is True
    assert result["result"]["consultation_id"] == "fixture-" + task[:8]
    assert result["result"]["advice"] == "Recovered from the original session."
    assert len(provider_calls(log)) == 1
    reconciled = subprocess.run(command(bridge, "reconcile", job["review_id"]), capture_output=True,
                                text=True, check=True, timeout=3)
    assert json.loads(reconciled.stdout)["result"]["consultation_id"] == "fixture-" + task[:8]
    assert len(provider_calls(log)) == 1


def test_verified_not_generated_attempt_can_be_retried_by_resubmitting(tmp_path, monkeypatch):
    home = tmp_path / "codex"
    advisor = tmp_path / "provider.py"
    advisor.write_text(FAKE_ADVISOR, encoding="utf-8")
    install(home, advisor, "--review-profile", "deep", "--routing", "counsel")
    bridge, gate = home / "hooks/spot_advisor/async_review.py", home / "hooks/spot_advisor/review_gate.py"
    task = task_for(gate, "not-generated-session", "turn-one")
    log = tmp_path / "not-generated-provider.jsonl"
    monkeypatch.setenv("FAKE_ADVISOR_LOG", str(log))
    monkeypatch.setenv("FAKE_ADVISOR_MODE", "not_generated")
    monkeypatch.delenv("FAKE_ADVISOR_RELEASE", raising=False)
    packet = packet_file(tmp_path / "retry.json")
    submitted = subprocess.run(command(bridge, "submit", task, "--packet-file", packet,
                                        "--decision-kind", "planning"), capture_output=True,
                               text=True, check=True, timeout=3)
    job = json.loads(submitted.stdout)
    not_generated = status_until(bridge, job["review_id"], {"retryable"})
    assert not_generated["result"]["attempt"]["retry_safe"] is True
    assert "not_generated" in not_generated["error"]
    assert len(provider_calls(log)) == 1

    # A retry requires an explicit submit; status/reconcile do not restart it.
    monkeypatch.delenv("FAKE_ADVISOR_MODE", raising=False)
    retry = subprocess.run(command(bridge, "submit", task, "--packet-file", packet,
                                   "--decision-kind", "planning"), capture_output=True,
                          text=True, check=True, timeout=3)
    assert json.loads(retry.stdout)["review_id"] == job["review_id"]
    completed = status_until(bridge, job["review_id"], {"complete"})
    assert completed["result"]["consultation_id"] == "fixture-" + task[:8]
    assert len(provider_calls(log)) == 2


def test_status_does_not_start_a_queued_job(tmp_path, monkeypatch):
    home = tmp_path / "codex"
    advisor = tmp_path / "provider.py"
    advisor.write_text(FAKE_ADVISOR, encoding="utf-8")
    install(home, advisor, "--review-profile", "deep", "--routing", "counsel")
    bridge = home / "hooks/spot_advisor/async_review.py"
    spec = importlib.util.spec_from_file_location("queued_async_review", bridge)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    task, review_id = "d" * 32, "e" * 32
    packet = {"goal": "g", "evidence": "e", "question": "q?", "acceptance": [], "constraints": []}
    request = {"task": task, "stage": "plan", "requested_decision_kind": "planning",
               "decision_kind": "planning", "revision": "plan-0", "advisor_packet_sha256": "f" * 64,
               "packet": packet, "review_limit": None, "gate_digest": module.digest((bridge.parent / "review_gate.py").read_bytes())}
    request_json = module.canonical_json(request)
    request_hash = module.digest(request_json.encode("utf-8"))
    now = time.time()
    with module.database() as con:
        con.execute("INSERT INTO reviews(id,task,request_hash,request_json,gate_digest,revision,decision_kind,"
                    "status,created,updated) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (review_id, task, request_hash, request_json, request["gate_digest"], "plan-0",
                     "planning", "queued", now, now))
        con.execute("INSERT INTO active_reviews(task,review_id) VALUES (?,?)", (task, review_id))
    log = tmp_path / "queued-provider.jsonl"
    monkeypatch.setenv("FAKE_ADVISOR_LOG", str(log))
    result = subprocess.run(command(bridge, "status", review_id), capture_output=True, text=True,
                            check=True, timeout=3)
    assert json.loads(result.stdout)["status"] == "queued"
    assert not log.exists()


def test_malformed_and_qa_requests_do_not_create_jobs(tmp_path, monkeypatch):
    home = tmp_path / "codex"
    advisor = tmp_path / "provider.py"
    advisor.write_text(FAKE_ADVISOR, encoding="utf-8")
    install(home, advisor, "--review-profile", "deep", "--routing", "counsel")
    bridge, gate = home / "hooks/spot_advisor/async_review.py", home / "hooks/spot_advisor/review_gate.py"
    task = task_for(gate, "malformed-session", "turn-one")
    log = tmp_path / "malformed-provider.jsonl"
    monkeypatch.setenv("FAKE_ADVISOR_LOG", str(log))
    invalid = tmp_path / "bad.json"
    invalid.write_text("{", encoding="utf-8")
    result = subprocess.run(command(bridge, "submit", task, "--packet-file", invalid,
                                    "--decision-kind", "planning"), capture_output=True, text=True, timeout=3)
    assert result.returncode == 2 and "valid UTF-8 JSON" in result.stderr
    valid = packet_file(tmp_path / "valid.json")
    qa = subprocess.run(command(bridge, "submit", task, "--packet-file", valid,
                                "--decision-kind", "planning", "--stage", "qa"), capture_output=True,
                        text=True, timeout=3)
    assert qa.returncode != 0
    bad_task = subprocess.run(command(bridge, "submit", "not-a-gate-id", "--packet-file", valid,
                                      "--decision-kind", "planning"), capture_output=True,
                              text=True, timeout=3)
    assert bad_task.returncode == 2
    assert not log.exists()
    minimal = tmp_path / "minimal.json"
    minimal.write_text(json.dumps({"goal": "Minimal goal", "evidence": "One checked fact",
                                   "question": "Which next step?"}), encoding="utf-8")
    accepted = subprocess.run(command(bridge, "submit", task, "--packet-file", minimal,
                                      "--decision-kind", "planning"), capture_output=True,
                             text=True, check=True, timeout=3)
    job = json.loads(accepted.stdout)
    result = status_until(bridge, job["review_id"], {"complete"})
    assert result["result"]["consultation_id"] == "fixture-" + task[:8]
    assert len(provider_calls(log)) == 1


def test_installer_backs_up_a_replaced_companion(tmp_path):
    home = tmp_path / "codex"
    advisor = tmp_path / "provider.py"
    advisor.write_text(FAKE_ADVISOR, encoding="utf-8")
    install(home, advisor)
    companion = home / "hooks/spot_advisor/async_review.py"
    old = b"older companion version\n"
    companion.write_bytes(old)
    install(home, advisor, "--advisor-only")
    backups = list((companion.parent / "backups").iterdir())
    backup, = backups
    assert (backup / "async_review.py").read_bytes() == old
    assert companion.read_bytes() == (ADAPTER / "async_review.py").read_bytes()


@pytest.mark.skipif(os.name != "nt", reason="Win32 process inspection must be exercised on Windows")
def test_repeated_status_polls_do_not_terminate_a_live_windows_worker(tmp_path):
    home = tmp_path / "codex"
    advisor = tmp_path / "provider.py"
    advisor.write_text(FAKE_ADVISOR, encoding="utf-8")
    install(home, advisor)
    bridge = home / "hooks/spot_advisor/async_review.py"
    spec = importlib.util.spec_from_file_location("installed_async_review", bridge)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    task, review_id = "a" * 32, "b" * 32
    packet = {"goal": "g", "evidence": "e", "question": "q?", "acceptance": [], "constraints": []}
    request = {"task": task, "stage": "plan", "requested_decision_kind": "ordinary",
               "decision_kind": "ordinary", "revision": "plan-0", "advisor_packet_sha256": "c" * 64,
               "packet": packet, "review_limit": None, "gate_digest": module.digest((bridge.parent / "review_gate.py").read_bytes())}
    request_json = module.canonical_json(request)
    request_hash = module.digest(request_json.encode("utf-8"))
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
    try:
        now = time.time()
        with module.database() as con:
            con.execute("INSERT INTO reviews(id,task,request_hash,request_json,gate_digest,revision,decision_kind,"
                        "status,worker_pid,created,updated) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (review_id, task, request_hash, request_json, request["gate_digest"], "plan-0",
                         "ordinary", "running", child.pid, now, now))
            con.execute("INSERT INTO active_reviews(task,review_id) VALUES (?,?)", (task, review_id))
        for _ in range(5):
            status = subprocess.run(command(bridge, "status", review_id), capture_output=True, text=True,
                                    check=True, timeout=3)
            assert json.loads(status.stdout)["status"] == "running"
            assert child.poll() is None
            time.sleep(0.03)
    finally:
        if child.poll() is None:
            child.terminate()
            child.wait(timeout=5)


@pytest.mark.skipif(os.name != "nt", reason="Win32 console inheritance must be exercised on Windows")
def test_submit_from_consoleless_parent_keeps_worker_and_descendants_consoleless(tmp_path):
    home = tmp_path / "codex"
    advisor = tmp_path / "provider.py"
    advisor.write_text(FAKE_ADVISOR, encoding="utf-8")
    install(home, advisor, "--review-profile", "deep", "--routing", "counsel")
    bridge, gate = home / "hooks/spot_advisor/async_review.py", home / "hooks/spot_advisor/review_gate.py"
    task = task_for(gate, "consoleless-session", "turn-one")
    packet = packet_file(tmp_path / "consoleless.json", goal="Check UTF-8 — 接受")
    log = tmp_path / "consoleless-provider.jsonl"
    probe_dir = tmp_path / "probe"
    probe_dir.mkdir()
    probe_log = tmp_path / "console-processes.jsonl"
    sitecustomize = r"""
import ctypes, json, os, sys
k = ctypes.WinDLL('kernel32', use_last_error=True)
window = k.GetConsoleWindow
window.restype = ctypes.c_void_p
processes = k.GetConsoleProcessList
processes.argtypes = (ctypes.POINTER(ctypes.c_ulong), ctypes.c_ulong)
processes.restype = ctypes.c_ulong
buffer = (ctypes.c_ulong * 128)()
count = int(processes(buffer, len(buffer)))
row = {'pid': os.getpid(), 'argv': sys.argv, 'console_window': int(window() or 0),
       'console_count': count, 'console_pids': list(buffer[:min(count, len(buffer))])}
with open(os.environ['CONSOLE_PROBE_LOG'], 'a', encoding='utf-8') as stream:
    stream.write(json.dumps(row) + '\n')
    stream.flush()
"""
    (probe_dir / "sitecustomize.py").write_text(sitecustomize, encoding="utf-8")
    wrapper = tmp_path / "launch_from_consoleless_parent.py"
    wrapper.write_text(r"""
import json, os, subprocess, sys, time
bridge, task, packet = sys.argv[1:]
hidden = getattr(subprocess, 'CREATE_NO_WINDOW', 0x08000000)
env = dict(os.environ, PYTHONIOENCODING='cp1252')
def invoke(*args):
    return subprocess.run([sys.executable, '-X', 'utf8', bridge, *args], capture_output=True,
                          text=True, encoding='utf-8', errors='strict', env=env,
                          creationflags=hidden, check=True, timeout=5)
submitted = json.loads(invoke('submit', task, '--packet-file', packet, '--decision-kind', 'planning').stdout)
deadline = time.monotonic() + 20
while time.monotonic() < deadline:
    state = json.loads(invoke('status', submitted['review_id']).stdout)
    if state['status'] in ('complete', 'unknown', 'retryable', 'failed'):
        print(json.dumps(state))
        break
    time.sleep(0.05)
else:
    raise SystemExit('async status timed out')
""", encoding="utf-8")
    env = dict(os.environ)
    env["PYTHONPATH"] = str(probe_dir) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env["PYTHONIOENCODING"] = "cp1252"
    env["CONSOLE_PROBE_LOG"] = str(probe_log)
    env["FAKE_ADVISOR_LOG"] = str(log)
    hidden = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    result = subprocess.run([sys.executable, "-X", "utf8", str(wrapper), str(bridge), task, str(packet)],
                            capture_output=True, text=True, encoding="utf-8", errors="strict", env=env,
                            creationflags=hidden, check=True, timeout=30)
    job = json.loads(result.stdout)
    assert job["status"] == "complete"
    assert job["result"]["consultation_id"] == "fixture-" + task[:8]
    assert len(provider_calls(log)) == 1
    records = [json.loads(line) for line in probe_log.read_text(encoding="utf-8").splitlines()]
    assert any("_worker" in row["argv"] and "async_review.py" in row["argv"][0] for row in records)
    assert any("review_gate.py" in row["argv"][0] and "review" in row["argv"] for row in records)
    assert any("provider.py" in row["argv"][0] for row in records)
    assert all(row["console_window"] == 0 for row in records)
    assert all(not row["console_count"] or row["pid"] in row["console_pids"] for row in records)

@pytest.mark.parametrize("with_evidence", [False, True])
def test_installed_split_shares_one_planning_receipt_with_submit(tmp_path, monkeypatch, with_evidence):
    home = tmp_path / "codex home"
    advisor = tmp_path / "fake advisor.py"
    advisor.write_text(FAKE_ADVISOR, encoding="utf-8")
    install(home, advisor, "--review-profile", "deep", "--routing", "counsel")
    root = home / "hooks/spot_advisor"
    bridge = root / "async_review.py"
    task = task_for(root / "review_gate.py", "split-session", "turn-one")
    log = tmp_path / "provider.jsonl"
    monkeypatch.setenv("FAKE_ADVISOR_LOG", str(log))
    goal = "验证既有配置 and report one JSON receipt"
    evidence = "Backup writes to stdout.\nKeep the backup."
    args = command(bridge, "split", task, "--goal", goal)
    if with_evidence:
        args.extend(["--evidence", evidence])
    bad = subprocess.run(command(bridge, "split", task, "--goal", "  "), capture_output=True, timeout=5)
    assert bad.returncode == 2 and not log.exists()
    started = json.loads(subprocess.check_output(args, timeout=10))
    assert started["decision_kind"] == "planning"
    finished = status_until(bridge, started["review_id"], {"complete"})
    assert finished["result"]["consultation_id"]
    with sqlite3.connect(root / "async_reviews.sqlite3") as con:
        stored = con.execute("SELECT request_json FROM reviews WHERE id=?", (started["review_id"],)).fetchone()
    packet = json.loads(stored[0])["packet"]
    assert packet["goal"] == goal
    assert packet["evidence"] == (evidence if with_evidence else "Only the stated goal is available so far.")
    assert all(term in packet["question"] for term in ("ACCEPT", "first testable slice", "independent worker",
                                                       "integrated acceptance test", "parent can do now",
                                                       "source of truth", "compatibility check",
                                                       "evidenced dependency"))
    original = tmp_path / "plan.json"
    original.write_text(json.dumps(packet), encoding="utf-8")
    monkeypatch.setenv("FAKE_PRIOR_VERDICT", "1")
    for replay in (args, command(bridge, "submit", task, "--packet-file", original, "--decision-kind", "planning")):
        assert json.loads(subprocess.check_output(replay, timeout=10))["review_id"] == started["review_id"]
    assert len(provider_calls(log)) == 1


@pytest.mark.parametrize("mode, expected", [("invalid_advice", "failed"), ("mismatched_dispatch", "unknown")])
def test_invalid_plan_needs_matched_dispatch_before_a_correction(tmp_path, monkeypatch, mode, expected):
    home = tmp_path / "codex"
    advisor = tmp_path / "provider.py"
    advisor.write_text(FAKE_ADVISOR, encoding="utf-8")
    install(home, advisor, "--routing", "counsel")
    root = home / "hooks/spot_advisor"
    bridge = root / "async_review.py"
    task = task_for(root / "review_gate.py", "invalid-plan", mode)
    log = tmp_path / "calls.jsonl"
    monkeypatch.setenv("FAKE_ADVISOR_LOG", str(log))
    monkeypatch.setenv("FAKE_ADVISOR_MODE", mode)
    args = command(bridge, "split", task, "--goal", "Check the installed command")
    job = json.loads(subprocess.check_output(args, timeout=10))
    failure = status_until(bridge, job["review_id"], {expected})
    assert json.loads(subprocess.check_output(args, timeout=10))["review_id"] == job["review_id"]
    assert len(provider_calls(log)) == 1
    monkeypatch.delenv("FAKE_ADVISOR_MODE")
    correction = subprocess.run([*args, "--evidence", "The old output fails the JSON check"],
                                capture_output=True, timeout=10)
    if expected == "unknown":
        assert correction.returncode == 2 and b"active review" in correction.stderr
        assert len(provider_calls(log)) == 1
    else:
        assert failure["result"]["status"] == "invalid_advice"
        assert failure["result"]["usage"]["output_tokens"] == 281
        assert correction.returncode == 0
        new_id = json.loads(correction.stdout)["review_id"]
        assert new_id != job["review_id"]
        status_until(bridge, new_id, {"complete"})
        assert len(provider_calls(log)) == 2
