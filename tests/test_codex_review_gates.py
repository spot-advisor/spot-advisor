"""Exercise the installed command hooks and advisor CLI boundary on a temporary Codex home."""
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

import pytest


ADAPTER = Path(__file__).resolve().parents[1] / "integrations/codex"
FAKE = """
import argparse, json, uuid, sys
p = argparse.ArgumentParser()
for name in ('state-file', 'session-file', 'trigger', 'question'):
    p.add_argument('--' + name)
p.add_argument('--preview', action='store_true')
p.add_argument('--review-limit', type=int)
a = p.parse_args()
state = json.load(open(a.state_file, encoding='utf-8'))
if a.question in ('terminal?', 'soft?'):
    print(json.dumps({'status':'budget_exhausted', 'attempts':[],
                      'next_review_limit':10 if a.question == 'soft?' else None}))
    sys.exit(1)
elif a.preview or a.question == 'fail?':
    print(json.dumps({'status': 'preview' if a.preview else 'invalid_advice'}))
else:
    receipt = uuid.uuid4().hex
    print(json.dumps(dict(state, status='ok', consultation_id=receipt, advice='Verify the actual artifact',
        max_rounds=a.review_limit or 5, advice_fields={'verdict':'ACCEPT. Fixture verified.', 'verify':'check'},
        attempts=[{'status':'ok','dispatch_possible':True,'consultation_id':receipt,
                   'task_id':state['task_id'], 'revision':state['revision']}])))
"""


@pytest.fixture
def home(tmp_path):
    advisor = tmp_path / "fake.py"
    advisor.write_text(FAKE, encoding="utf-8")
    folder = tmp_path / "codex home"
    folder.mkdir()
    before = {"description": "Keep this", "hooks": {"Stop": [{"hooks": [{"type": "command",
              "command": "second-brain", "timeout": 5}]}], "SubagentStop": []}}
    path = folder / "hooks.json"
    path.write_text(json.dumps(before), encoding="utf-8")
    # A pre-profile installation must retain its strict review policy when updated.
    settings_path = folder / "hooks/spot_advisor/settings.json"
    settings_path.parent.mkdir(parents=True)
    settings_path.write_text(json.dumps({"advisor": str(advisor)}))
    cmd = [sys.executable, str(ADAPTER / "install.py"), "--codex-home", str(folder),
           "--advisor", str(advisor)]
    subprocess.run(cmd, check=True)
    after = path.read_bytes()
    subprocess.run(cmd, check=True)
    assert after == path.read_bytes()
    config = json.loads(after)
    assert config["hooks"]["Stop"][:-1] == before["hooks"]["Stop"]
    assert config["hooks"]["SubagentStop"] == [] and config["description"] == "Keep this"
    assert len(config["hooks"]["PreToolUse"]) == 1
    return folder / "hooks/spot_advisor/review_gate.py"


def event(script, kind, tool="Bash", command="", turn="1", continued=False, cwd=None, session="session"):
    payload = dict(hook_event_name=kind, session_id=session, turn_id=turn,
                   tool_name=tool, tool_input={"command": command}, stop_hook_active=continued)
    if cwd is not None:
        payload["cwd"] = str(cwd)
    p = subprocess.run([sys.executable, str(script), "hook"], input=json.dumps(payload),
                       text=True, capture_output=True, check=True, timeout=10)
    output = json.loads(p.stdout)
    if "hookSpecificOutput" in output:
        assert set(output) == {"hookSpecificOutput"}
        context = output["hookSpecificOutput"]
        assert kind == context["hookEventName"] and kind in ("PreToolUse", "UserPromptSubmit")
        assert set(context) == {"hookEventName", "additionalContext"}
        assert isinstance(context["additionalContext"], str)
        return {"notice": context["additionalContext"]}
    assert output == {} or (set(output) == {"systemMessage"} and isinstance(output["systemMessage"], str))
    return output


def test_checkpoint_command_accepts_only_installed_brain_paths(tmp_path):
    import runpy
    codex = tmp_path / ".codex"
    agents = tmp_path / ".agents"
    installed = codex / "hooks/spot_advisor/review_gate.py"
    installed.parent.mkdir(parents=True)
    installed.write_bytes((ADAPTER / "review_gate.py").read_bytes())
    gate = runpy.run_path(str(installed))
    codex_brain = codex / "skills/second-brain/scripts/brain_cli.py"
    agents_brain = agents / "skills/second-brain/scripts/brain_cli.py"
    for brain in (codex_brain, agents_brain):
        brain.parent.mkdir(parents=True, exist_ok=True)
        brain.write_text("# fixture", encoding="utf-8")
    accepted = [f"python '{brain}' search hello" for brain in (codex_brain, agents_brain)]
    assert all(gate["checkpoint_command"](command) for command in accepted)
    assert not gate["checkpoint_command"](f"python '{tmp_path / 'brain_cli.py'}' search hello")
    assert not gate["checkpoint_command"](f"python '{codex_brain.parent / 'brain_cli.py.bak'}' search hello")
    empty_codex = codex / "skills/second-brain/scripts/brain_cli.py"
    empty_codex.unlink()
    assert not gate["checkpoint_command"](f"python '{empty_codex}' search hello")


@pytest.mark.skipif(os.name != "nt", reason="Windows junction behavior")
def test_checkpoint_command_rejects_sibling_junction_escape(tmp_path):
    import runpy
    codex = tmp_path / ".codex"
    installed = codex / "hooks/spot_advisor/review_gate.py"
    installed.parent.mkdir(parents=True)
    installed.write_bytes((ADAPTER / "review_gate.py").read_bytes())
    gate = runpy.run_path(str(installed))
    outside = tmp_path / "outside"
    escaped_brain = outside / "skills/second-brain/scripts/brain_cli.py"
    escaped_brain.parent.mkdir(parents=True)
    escaped_brain.write_text("# outside", encoding="utf-8")
    junction = tmp_path / ".agents"
    result = subprocess.run(["cmd", "/c", "mklink", "/J", str(junction), str(outside)],
                            capture_output=True, text=True)
    if result.returncode != 0:
        pytest.skip("Windows directory junctions are unavailable")
    try:
        assert not gate["checkpoint_command"](
            f"python '{junction / 'skills/second-brain/scripts/brain_cli.py'}' search hello")
    finally:
        junction.rmdir()


def test_installed_gate_recognizes_sibling_agents_brain(tmp_path):
    import runpy
    codex = tmp_path / ".codex"
    brain = tmp_path / ".agents/skills/second-brain/scripts/brain_cli.py"
    brain.parent.mkdir(parents=True)
    brain.write_text("# fixture", encoding="utf-8")
    installed = codex / "hooks/spot_advisor/review_gate.py"
    installed.parent.mkdir(parents=True)
    installed.write_bytes((ADAPTER / "review_gate.py").read_bytes())
    gate = runpy.run_path(str(installed))
    assert gate["checkpoint_command"](f"python '{brain}' list recent")


def consult(script, key, phase, *extra, question="Check this?"):
    return subprocess.run([sys.executable, str(script), "review", key, phase, "goal",
                           "observed evidence", question, *extra], capture_output=True, text=True, timeout=10)


def test_advisor_only_replaces_every_global_handler_and_backs_up_once(home):
    root = home.parent
    folder = root.parent.parent
    config = folder / "hooks.json"
    settings = root / "settings.json"
    original = json.loads(config.read_bytes())
    # A copied label or a mixed group must not survive by claiming Advisor ownership.
    original["hooks"]["PreToolUse"][0]["hooks"].append({
        "type": "command", "command": "stale-launcher", "statusMessage": "Spot Advisor plan review"})
    config.write_text(json.dumps(original))
    before = config.read_bytes(), settings.read_bytes()
    args = [sys.executable, str(ADAPTER / "install.py"), "--codex-home", str(folder),
            "--advisor", json.loads(settings.read_bytes())["advisor"], "--advisor-only"]
    assert subprocess.run([*args, "--routing", "fixed"], capture_output=True).returncode != 0
    assert (config.read_bytes(), settings.read_bytes()) == before
    subprocess.run(args, check=True)
    after = config.read_bytes()
    subprocess.run(args, check=True)
    assert after == config.read_bytes()
    backup, = (root / "backups").iterdir()
    assert ((backup / "hooks.json").read_bytes(), (backup / "settings.json").read_bytes()) == before
    assert json.loads(settings.read_bytes())["routing"] == "counsel"
    result = json.loads(after)
    assert result["description"] == original["description"]
    assert set(result["hooks"]) == {"UserPromptSubmit", "PreToolUse", "Stop"}
    for event_name, groups in result["hooks"].items():
        group, = groups
        handler, = group["hooks"]
        assert handler["statusMessage"].startswith("Spot Advisor ")
        assert "spot_advisor" in handler["command"] and "stale-launcher" not in handler["command"]
        assert ("matcher" in group) == (event_name == "PreToolUse")


def test_review_lifecycle(home):
    def pre(**kw):
        return event(home, "PreToolUse", **kw)

    def stop(**kw):
        return event(home, "Stop", **kw)

    message = pre(command="Set-Content early.txt too-soon")["notice"]
    assert "plan review is pending" in message
    key = re.search(r" review ([0-9a-f]{32}) plan ", message)[1]
    assert pre(command="Get-Content -LiteralPath 'a b.txt'") == {}
    assert pre(command="rg -n 'pattern' src") == {}
    assert pre(command="pwd; run-unknown") == {}
    assert pre(command=f"python '{home.as_posix()}' review {key} plan 'g' 'e' 'q?'") == {}
    assert pre(command=f"python '{home.as_posix()}' review {key} plan 'g' 'e' 'q?' --review-limit 10 --preview") == {}
    assert consult(home, key, "plan", "--preview").returncode == 0
    assert pre(tool="apply_patch") == {}
    assert consult(home, key, "plan", question="fail?").returncode != 0
    assert pre(tool="apply_patch") == {}
    first = json.loads(consult(home, key, "plan").stdout)
    second = json.loads(consult(home, key, "plan", "--review-limit", "10", question="Another risk?").stdout)
    assert second["max_rounds"] == 10 and second["consultation_id"] != first["consultation_id"]
    assert json.loads(consult(home, key, "plan").stdout)["consultation_id"] == first["consultation_id"]
    assert pre(tool="apply_patch") == {}
    assert consult(home, key, "qa", question="soft?").returncode != 0
    assert "final QA review is pending" in stop()["systemMessage"]
    assert consult(home, key, "qa", "--preview").returncode == 0
    assert stop(continued=True) == {}
    assert stop() == {}
    assert consult(home, key, "qa", question="fail?").returncode != 0
    assert "incomplete" in stop(continued=True)["systemMessage"]
    assert stop(continued=True) == {}
    first = json.loads(consult(home, key, "qa").stdout)
    second = json.loads(consult(home, key, "qa", question="Other coverage?").stdout)
    assert second["consultation_id"] != first["consultation_id"]
    assert json.loads(consult(home, key, "qa").stdout)["status"] == "already_reviewed"
    assert pre(command="Get-Content -Raw 'example.txt'") == {}
    assert stop(continued=True) == {}
    assert pre(command="Set-Content reviewed.txt change") == {}
    assert "final QA review is pending" in stop()["systemMessage"]
    assert json.loads(consult(home, key, "qa").stdout)["consultation_id"] != first["consultation_id"]
    assert stop() == {}
    assert pre(tool="apply_patch") == {}
    assert consult(home, key, "qa", "--preview", question="terminal?").returncode != 0
    assert "final QA" in stop()["systemMessage"]
    assert stop(continued=True) == {}
    assert "plan review is pending" in pre(tool="apply_patch", turn="another")["notice"]
    assert "final QA review is pending" in stop(turn="another")["systemMessage"]


def test_upgrade_preserves_old_receipts_without_inheriting_approval(home):
    context = event(home, "PreToolUse", command=f"python '{home.as_posix()}' context")
    task = re.search(r"Current gate ID: ([0-9a-f]{32})", json.dumps(context))[1]
    db = home.parent / "tasks.sqlite3"
    with sqlite3.connect(db) as con:
        con.execute("DROP TABLE qa_turns")
        con.execute("UPDATE tasks SET edits=3, qa='historical', qa_revision=3 WHERE id=?", (task,))
    assert "final QA review is pending" in event(home, "Stop")["systemMessage"]
    assert event(home, "Stop", continued=True) == {}
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT qa FROM tasks WHERE id=?", (task,)).fetchone() == ("historical",)


def test_profiled_hold_survives_restarts_and_unrelated_receipts(tmp_path):
    advisor = tmp_path / "provider.py"
    advisor.write_text("""
import argparse, json
p = argparse.ArgumentParser()
for name in ('state-file','session-file','trigger','question','review-profile','decision-kind','routing'):
    p.add_argument('--' + name)
a = p.parse_args()
s = json.load(open(a.state_file))
task, rev = s['task_id'], s['revision']
evidence = s['evidence'][0]
rid = 'provider-fixture-' + evidence
model = 'gpt-6.1-terra'
attempt = dict(status='ok', dispatch_possible=True, model=model, task_id=task, revision=rev,
               routing={'decision_kind':a.decision_kind}, consultation_id=rid)
print(json.dumps(dict(status='ok', disposition='reviewed', task_id='other' if evidence=='cross-task' else task,
    revision='old' if evidence=='stale' else rev, consultation_id=rid, model=model, attempts=[attempt],
    advice='approved', advice_fields={'verdict':'ACCEPT. Current signed record.'})))
""", encoding="utf-8")
    folder = tmp_path / "profile home"
    subprocess.run([sys.executable, str(ADAPTER / "install.py"), "--codex-home", str(folder),
                    "--advisor", str(advisor), "--review-profile", "deep", "--routing", "fixed"], check=True)
    assert json.loads((folder / "hooks/spot_advisor/settings.json").read_text())["review_profile"] == "deep"
    script = folder / "hooks/spot_advisor/review_gate.py"
    missing = subprocess.run([sys.executable, str(script), "context"], capture_output=True, text=True)
    assert missing.returncode == 1 and json.loads(missing.stdout)["critical_disposition"] == "hold_critical"
    context = event(script, "PreToolUse", command=f"python '{script.as_posix()}' context")
    key = re.fullmatch(r"Current gate ID: ([0-9a-f]{32})\.", context["notice"])[1]
    def review(evidence, goal="Publish the signed build", *flags):
        return subprocess.run([sys.executable, str(script), "review", key, "qa", goal, evidence,
                               "Publish this build?", "--decision-kind", "release", *flags], capture_output=True, text=True)
    def write():
        return event(script, "PreToolUse", command="Set-Content published done")
    assert review("cross-task", "Publish the signed build", "--needs-user", "permission").returncode == 1
    first = write()
    assert first == {"notice": "Spot Advisor critical review is pending."}
    assert review("stale").returncode == 1
    assert event(script, "Stop") == {} and "systemMessage" not in write()
    assert review("signed", "Release unrelated notes").returncode == 0
    assert write() == {}
    assert json.loads(review("signed").stdout)["disposition"] == "hold_critical"
    assert json.loads(review("signed", "Publish the signed build", "--user-resolved").stdout)["disposition"] == "reviewed"
    assert write() == {}


def test_fresh_default_and_explicit_profile_change_keep_active_turn(tmp_path):
    home = tmp_path / "codex"
    source = ADAPTER.parents[1] / "skills/advisor/scripts/ask_expert.py"
    cmd = [sys.executable, str(ADAPTER / "install.py"), "--codex-home", str(home), "--advisor", str(source)]
    subprocess.run(cmd, check=True)
    script = home / "hooks/spot_advisor/review_gate.py"
    config = json.loads(script.with_name("settings.json").read_text())
    assert (config["routing"], config["review_profile"]) == ("counsel", "deep")
    subprocess.run([*cmd, "--routing", "fixed", "--review-profile", "legacy"], check=True)
    assert "plan review is pending" in event(script, "PreToolUse", command="Set-Content work first")["notice"]
    subprocess.run([*cmd, "--review-profile", "deep", "--routing", "tiered"], check=True)
    subprocess.run(cmd, check=True)
    config = json.loads(script.with_name("settings.json").read_text())
    assert config["review_profile"] == "deep" and config["routing"] == "tiered"
    assert event(script, "PreToolUse", command="Set-Content work resume") == {}
    assert event(script, "PreToolUse", command="Set-Content work new", turn="fresh") == {}


def test_profiled_review_uses_and_validates_the_configured_model(tmp_path):
    advisor = tmp_path / "provider.py"
    advisor.write_text("""
import argparse, json
p = argparse.ArgumentParser()
for name in ('state-file','session-file','trigger','question','review-profile','decision-kind','routing','model','critical-model'):
    p.add_argument('--' + name)
a = p.parse_args()
s = json.load(open(a.state_file))
model = a.model if s['evidence'][0] == 'match' else 'gpt-6-luna'
rid = 'provider-fixture'
attempt = dict(status='ok', dispatch_possible=True, model=model, task_id=s['task_id'], revision=s['revision'],
               routing={'decision_kind':a.decision_kind}, consultation_id=rid)
print(json.dumps(dict(status='ok', disposition='reviewed', task_id=s['task_id'], revision=s['revision'],
    consultation_id=rid, model=model, attempts=[attempt], advice='approved',
    advice_fields={'verdict':'ACCEPT. Current evidence.'})))
""", encoding="utf-8")
    folder = tmp_path / "pinned"
    subprocess.run([sys.executable, str(ADAPTER / "install.py"), "--codex-home", str(folder),
                    "--advisor", str(advisor), "--review-profile", "deep", "--routing", "fixed",
                    "--model", "gpt-6.1-terra", "--critical-model", "gpt-6.2-astra"], check=True)
    script = folder / "hooks/spot_advisor/review_gate.py"
    config = json.loads(script.with_name("settings.json").read_text())
    assert config["model"] == "gpt-6.1-terra" and config["critical_model"] == "gpt-6.2-astra"
    context = event(script, "PreToolUse", command=f"python '{script.as_posix()}' context")
    key = re.fullmatch(r"Current gate ID: ([0-9a-f]{32})\.", context["notice"])[1]
    ordinary = subprocess.run([sys.executable, str(script), "review", key, "plan", "lookup", "match",
                               "Check source?", "--decision-kind", "source_lookup"], capture_output=True, text=True)
    assert ordinary.returncode == 0 and json.loads(ordinary.stdout)["model"] == "gpt-6.1-terra"
    good = subprocess.run([sys.executable, str(script), "review", key, "qa", "goal", "match",
                           "Approve?", "--decision-kind", "release"], capture_output=True, text=True)
    assert good.returncode == 0 and json.loads(good.stdout)["disposition"] == "reviewed"
    assert json.loads(good.stdout)["model"] == "gpt-6.2-astra"
    bad = subprocess.run([sys.executable, str(script), "review", key, "qa", "other", "wrong",
                          "Approve?", "--decision-kind", "release"], capture_output=True, text=True)
    assert bad.returncode == 1


@pytest.mark.parametrize("payload", ["{", "null", "{}", '{"hook_event_name":"Stop"}'])
def test_hook_failures_are_advisory(home, payload):
    result = subprocess.run([sys.executable, str(home), "hook"], input=payload,
                            text=True, capture_output=True, check=True, timeout=10)
    assert set(json.loads(result.stdout)) == {"systemMessage"}
    assert not result.stderr


@pytest.mark.parametrize("kind", ["PreToolUse", "Stop"])
def test_unavailable_review_state_is_advisory(home, kind):
    home.with_name("settings.json").write_text("[]", encoding="utf-8")
    assert event(home, kind) == {"systemMessage": "Spot Advisor could not check local review state."}
    home.with_name("settings.json").write_text("{}", encoding="utf-8")
    home.with_name("tasks.sqlite3").mkdir()
    assert event(home, kind) == {"systemMessage": "Spot Advisor could not check local review state."}

def test_counsel_turn_context_preview_and_migration(tmp_path):
    folder = tmp_path / "home"
    source = ADAPTER.parents[1] / "skills/advisor/scripts/ask_expert.py"
    install = [sys.executable, str(ADAPTER / "install.py"), "--codex-home", str(folder), "--advisor", str(source)]
    subprocess.run([*install, "--routing", "fixed", "--review-profile", "deep",
                    "--model", "gpt-6.1-terra", "--critical-model", "gpt-6.1-terra"], check=True)
    gate = folder / "hooks/spot_advisor/review_gate.py"
    old_context = event(gate, "PreToolUse", command=f"python '{gate.as_posix()}' context", turn="old")
    old_task = re.search(r"[0-9a-f]{32}", old_context["notice"])[0]
    subprocess.run([*install, "--routing", "counsel"], check=True)
    subprocess.run(install, check=True)
    migrated = json.loads(gate.with_name("settings.json").read_text())
    assert "model" not in migrated and "critical_model" not in migrated
    assert migrated["previous_settings"]["model"] == "gpt-6.1-terra"
    preview = json.loads(consult(gate, old_task, "plan", "--preview").stdout)
    assert preview["routing"]["requested_model"] == "gpt-6.1-terra"
    context = event(gate, "UserPromptSubmit", turn="new", cwd=ADAPTER)
    for instruction in ("native subagents first", "gpt-6-luna", "reasoning_effort=high", "max per subtask", "explicit user effort choices",
                        "fork_turns=none", "their own task and session", "offload is optional"):
        assert instruction in context["notice"]
    key = re.search(r"review ([0-9a-f]{32}) plan", context["notice"])[1]
    assert f"async_review.py' split {key} --goal" in context["notice"]
    plan = json.loads(consult(gate, key, "plan", "--criterion", "preserve scripts", "--preview").stdout)
    assert "preserve scripts" in plan["packet"]
    assert "Return a checkable next action" not in plan["packet"]
    assert plan["routing"]["reasoning_effort"] == "low" and plan["live_requests"] == 0
    qa = json.loads(consult(gate, key, "qa", "--preview", "--decision-kind", "release").stdout)
    assert qa["routing"]["reasoning_effort"] == "high" and "git:" in qa["revision"]

    # Simulate a previous critical decision on this enrolled task without issuing a live request.
    with sqlite3.connect(gate.parent / "tasks.sqlite3") as con:
        route = json.loads(con.execute("SELECT config FROM task_routes WHERE task=?", (key,)).fetchone()[0])
        route["critical_kind"] = "release"
        con.execute("UPDATE task_routes SET config=? WHERE task=?", (json.dumps(route), key))
    qa = json.loads(consult(gate, key, "qa", "--preview", "--decision-kind", "acceptance").stdout)
    assert qa["routing"]["decision_kind"] == "release" and qa["routing"]["reasoning_effort"] == "high"

    packet = tmp_path / "packet with spaces.json"
    packet.write_text(json.dumps(dict(goal="Judge tomorrow’s cutover", evidence="One mismatch\nNo reversal test",
                                      question="Would you proceed?", acceptance=["Preserve existing data"])),
                      encoding="utf-8-sig")
    command = [sys.executable, str(gate), "review", key, "plan", "--packet-file", str(packet),
               "--decision-kind", "release", "--preview"]
    result = json.loads(subprocess.check_output(command, text=True))
    assert "tomorrow’s cutover" in result["packet"] and "Preserve existing data" in result["packet"]
    assert result["routing"]["reasoning_effort"] == "high" and result["live_requests"] == 0

def test_graph_manifest_also_binds_unlisted_git_changes(tmp_path):
    import runpy
    snapshot = runpy.run_path(str(ADAPTER / "review_gate.py"))["counsel_qa_snapshot"]
    (tmp_path / "target").write_text("reviewed")
    (tmp_path / "manifest.json").write_text(json.dumps(dict(target="result", artifacts=["target"],
                                                           verification=["observed"], caveats=[])))
    standalone, _ = snapshot(str(tmp_path), "manifest.json")
    assert standalone.startswith("manifest:")
    subprocess.run(["git", "-C", str(tmp_path), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "add", "."], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=Fixture", "-c", "user.email=f@example.invalid",
                    "commit", "-qm", "base"], check=True)
    before, _ = snapshot(str(tmp_path), "manifest.json")
    (tmp_path / "unlisted").write_text("a change the manifest omits")
    after, _ = snapshot(str(tmp_path), "manifest.json")
    assert before.startswith("git:") and before.endswith(standalone) and before != after

    (tmp_path / ".gitignore").write_text("generated.log\n")
    generated = tmp_path / "generated.log"
    generated.write_text("first result")
    (tmp_path / "manifest.json").write_text(json.dumps(dict(target="result", artifacts=["target", "generated.log"],
                                                           verification=["observed"], caveats=[])))
    before, _ = snapshot(str(tmp_path), "manifest.json")
    generated.write_text("changed ignored input")
    after, _ = snapshot(str(tmp_path), "manifest.json")
    assert before.split("-manifest:")[0] == after.split("-manifest:")[0]
    assert before != after

def test_installed_counsel_qa_evidence_survives_bookkeeping(tmp_path):
    import hashlib
    work = tmp_path / "work"
    work.mkdir()
    subprocess.run(["git", "init", "-q", str(work)], check=True)
    artifact = work / "cli.txt"
    artifact.write_text("dump")
    subprocess.run(["git", "-C", str(work), "add", "."], check=True)
    subprocess.run(["git", "-C", str(work), "-c", "user.name=fixture", "-c", "user.email=f@example.invalid",
                    "commit", "-qm", "fixture"], check=True)
    folder = tmp_path / "codex"
    caller = ADAPTER.parents[1] / "skills/advisor/scripts/ask_expert.py"
    subprocess.run([sys.executable, str(ADAPTER / "install.py"), "--codex-home", str(folder),
                    "--advisor", str(caller), "--routing", "counsel"], check=True)
    gate = folder / "hooks/spot_advisor/review_gate.py"
    context = event(gate, "UserPromptSubmit", cwd=work)
    key = re.search(r"review ([0-9a-f]{32}) plan", context["notice"])[1]
    def qa(*args):
        return json.loads(consult(gate, key, "qa", "--criterion", "Works", *args).stdout)
    preview = qa("--preview")
    assert preview["qa_preflight"]["decision"] == "NEEDS_EVIDENCE"
    revision = preview["revision"]
    missing = qa()
    assert missing["status"] == "local_review" and missing["live_requests"] == 0
    log = tmp_path / "check.jsonl"
    log.write_text(json.dumps(dict(criterion="check", revision=revision, status="fail", observation="exit 1")))
    manifest = tmp_path / "bindings.json"
    manifest.write_text(json.dumps(dict(criteria={"check": dict(kind="objective", text="Works",
                                ref=dict(source="log", first=1, last=1))},
                         evidence_sources={"log": dict(path=log.name, revision=revision,
                                                      sha256=hashlib.sha256(log.read_bytes()).hexdigest())})))
    event(gate, "PreToolUse", command="Get-Content cli.txt", cwd=work)
    assert qa("--preview")["revision"] == revision
    failed = qa("--criteria-file", str(manifest))
    assert failed["disposition"] == "rework" and failed["live_requests"] == 0
    artifact.write_text("changed")
    assert qa("--criteria-file", str(manifest))["disposition"] == "continue_locally"


def _progress_runtime(tmp_path):
    import importlib.util
    root = tmp_path / "progress-hooks"
    root.mkdir()
    (root / "settings.json").write_text(json.dumps({"progress_handoff": {"enabled": True}}), encoding="utf-8")
    spec = importlib.util.spec_from_file_location("review_gate_progress_fixture", ADAPTER / "review_gate.py")
    runtime = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runtime)
    runtime.ROOT = root
    runtime.SCRIPT = ADAPTER / "review_gate.py"
    return runtime, root


def _progress_event(runtime, kind, now, turn="one", session="session", command="", continued=False):
    payload = dict(hook_event_name=kind, session_id=session, turn_id=turn,
                   tool_name="Bash", tool_input={"command": command}, stop_hook_active=continued)
    return runtime.hook_response(payload, now=now, boot_marker=7)


def _progress_task(session="session", turn="one"):
    import hashlib
    return hashlib.sha256(json.dumps([session, turn]).encode()).hexdigest()[:32]


def test_progress_handoff_notifies_at_safe_hook_and_stop_stays_advisory(tmp_path):
    runtime, _ = _progress_runtime(tmp_path)
    start = _progress_event(runtime, "UserPromptSubmit", 100)
    assert "90 seconds" in start["hookSpecificOutput"]["additionalContext"]
    # Repeated context in the same turn does not restart the clock.
    _progress_event(runtime, "UserPromptSubmit", 180)
    assert _progress_event(runtime, "PreToolUse", 189.99, command="pwd") == {}
    idle = _progress_event(runtime, "PreToolUse", 190, command="pwd")
    assert idle["hookSpecificOutput"]["hookEventName"] == "PreToolUse"
    assert "no distinct verified evidence" in idle["hookSpecificOutput"]["additionalContext"]
    assert _progress_event(runtime, "PreToolUse", 200, command="pwd") == {}

    # Stop is a real Codex warning path, never a blocking decision.
    stop = _progress_event(runtime, "Stop", 400)
    assert set(stop) == {"systemMessage"}
    assert "five-minute work slice" in stop["systemMessage"]
    assert "open the next slice yourself" in stop["systemMessage"]
    assert _progress_event(runtime, "Stop", 401, continued=True) == {}


def test_verified_progress_resets_idle_only_and_explicit_new_slice_resets_cap(tmp_path):
    runtime, root = _progress_runtime(tmp_path)
    task = _progress_task()
    _progress_event(runtime, "UserPromptSubmit", 100)

    verified_one = "Focused fixture test passed with exit code zero and expected output."
    first = runtime.record_progress(task, verified_one, True, now=160, boot_marker=7)
    assert first["status"] == "progress_recorded"
    duplicate = runtime.record_progress(task, verified_one, True, now=200, boot_marker=7)
    assert duplicate["status"] == "duplicate"
    with sqlite3.connect(root / "tasks.sqlite3") as con:
        assert con.execute("SELECT last_evidence_at FROM progress_handoffs WHERE task=?", (task,)).fetchone() == (160,)

    assert _progress_event(runtime, "PreToolUse", 249.99, command="pwd") == {}
    assert "90 seconds" in _progress_event(runtime, "PreToolUse", 250, command="pwd")[
        "hookSpecificOutput"]["additionalContext"]

    verified_two = "Regression fixture confirms both changed cases and all expected assertions."
    runtime.record_progress(task, verified_two, True, now=251, boot_marker=7)
    assert _progress_event(runtime, "PreToolUse", 340.99, command="pwd") == {}
    assert "90 seconds" in _progress_event(runtime, "PreToolUse", 341, command="pwd")[
        "hookSpecificOutput"]["additionalContext"]

    # Generic evidence cannot restart the five-minute cap.
    slice_notice = _progress_event(runtime, "PreToolUse", 400, command="pwd")
    assert "five-minute work slice" in slice_notice["hookSpecificOutput"]["additionalContext"]
    assert _progress_event(runtime, "PreToolUse", 401, command="pwd") == {}

    next_result = "Completed prior fixture run; all four required outcomes passed."
    next_objective = "Inspect the packaging entry point for clean-checkout behavior"
    opened = runtime.record_progress(task, next_result, True, new_slice=True,
                                     next_slice=next_objective, now=402, boot_marker=7)
    assert opened["status"] == "new_slice"
    duplicate_slice = runtime.record_progress(task, next_result, True, new_slice=True,
                                              next_slice=next_objective, now=500, boot_marker=7)
    assert duplicate_slice["status"] == "duplicate"
    assert "90 seconds" in _progress_event(runtime, "Stop", 701.99)["systemMessage"]
    stopped = _progress_event(runtime, "Stop", 702)
    assert set(stopped) == {"systemMessage"} and "five-minute work slice" in stopped["systemMessage"]

    closed = runtime.record_progress(task, "Packaging entry point passed the clean-checkout smoke test.",
                                     True, complete=True, now=703, boot_marker=7)
    assert closed["status"] == "complete"
    assert _progress_event(runtime, "Stop", 2000) == {}


def test_progress_clocks_are_independent_per_turn_and_reset_after_boot_change(tmp_path):
    runtime, root = _progress_runtime(tmp_path)
    _progress_event(runtime, "UserPromptSubmit", 100, turn="first")
    _progress_event(runtime, "UserPromptSubmit", 170, turn="second")
    first = _progress_event(runtime, "PreToolUse", 191, turn="first", command="pwd")
    assert "90 seconds" in first["hookSpecificOutput"]["additionalContext"]
    assert _progress_event(runtime, "PreToolUse", 191, turn="second", command="pwd") == {}

    # Monotonic timestamps cannot be compared across host boots; a marker change restarts safely.
    payload = dict(hook_event_name="PreToolUse", session_id="session", turn_id="second",
                   tool_name="Bash", tool_input={"command": "pwd"}, stop_hook_active=False)
    reboot = runtime.hook_response(payload, now=5, boot_marker=8)
    assert reboot == {}
    with sqlite3.connect(root / "tasks.sqlite3") as con:
        times = con.execute("SELECT started_at, slice_started_at, last_evidence_at FROM progress_handoffs "
                            "WHERE task=?", (_progress_task(turn="second"),)).fetchone()
    assert times == (5, 5, 5)


def test_installed_progress_cli_is_local_and_its_own_hook_call_is_skipped(tmp_path):
    folder = tmp_path / "codex"
    subprocess.run([sys.executable, str(ADAPTER / "install.py"), "--codex-home", str(folder),
                    "--advisor", str(ADAPTER / "../../skills/advisor/scripts/ask_expert.py")], check=True)
    gate = folder / "hooks/spot_advisor/review_gate.py"
    settings_path = gate.with_name("settings.json")
    config = json.loads(settings_path.read_text(encoding="utf-8"))
    disabled = event(gate, "UserPromptSubmit", turn="disabled", cwd=tmp_path)
    assert "progress handoff" not in json.dumps(disabled).lower()
    config["progress_handoff"] = {"enabled": True}
    settings_path.write_text(json.dumps(config), encoding="utf-8")
    context = event(gate, "UserPromptSubmit", turn="work", cwd=tmp_path)
    assert "progress" in context["notice"] and "five-minute" in context["notice"]
    task = _progress_task(turn="work")
    evidence = "Verified installed hook fixture completed with the expected local result."
    command = [sys.executable, str(gate), "progress", task, "--verified", "--evidence", evidence]
    result = json.loads(subprocess.check_output(command, text=True))
    assert result["status"] == "progress_recorded"
    repeated = json.loads(subprocess.check_output(command, text=True))
    assert repeated["status"] == "duplicate"
    hook_command = f"python '{gate.as_posix()}' progress {task} --verified --evidence '{evidence}'"
    assert event(gate, "PreToolUse", command=hook_command, turn="work", cwd=tmp_path) == {}
