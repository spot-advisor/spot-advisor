"""Exercise the installed command hooks and advisor CLI boundary on a temporary Codex home."""
import json
from pathlib import Path
import re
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
        max_rounds=a.review_limit or 5, advice_fields={'verify':'check'},
        attempts=[{'status':'ok','dispatch_possible':True,'consultation_id':receipt}])))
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


def event(script, kind, tool="Bash", command="", turn="1", continued=False):
    payload = dict(hook_event_name=kind, session_id="session", turn_id=turn,
                   tool_name=tool, tool_input={"command": command}, stop_hook_active=continued)
    p = subprocess.run([sys.executable, str(script), "hook"], input=json.dumps(payload),
                       text=True, capture_output=True, check=True)
    return json.loads(p.stdout)


def consult(script, key, phase, *extra, question="Check this?"):
    return subprocess.run([sys.executable, str(script), "review", key, phase, "goal",
                           "observed evidence", question, *extra], capture_output=True, text=True)


def test_review_lifecycle(home):
    def pre(**kw):
        return event(home, "PreToolUse", **kw)

    def stop(**kw):
        return event(home, "Stop", **kw)

    blocked = pre(command="Set-Content early.txt too-soon")["hookSpecificOutput"]
    key = re.search(r" review ([0-9a-f]{32}) plan ", blocked["permissionDecisionReason"])[1]
    assert blocked["permissionDecision"] == "deny"
    assert pre(command="Get-Content -LiteralPath 'a b.txt'") == {}
    assert pre(command="rg -n 'pattern' src") == {}
    assert pre(command="pwd; run-unknown")["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert pre(command=f"python '{home.as_posix()}' review {key} plan 'g' 'e' 'q?'") == {}
    assert pre(command=f"python '{home.as_posix()}' review {key} plan 'g' 'e' 'q?' --review-limit 10 --preview") == {}
    assert consult(home, key, "plan", "--preview").returncode == 0
    assert pre(tool="apply_patch")["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert consult(home, key, "plan", question="fail?").returncode != 0
    assert pre(tool="apply_patch")["hookSpecificOutput"]["permissionDecision"] == "deny"
    first = json.loads(consult(home, key, "plan").stdout)
    second = json.loads(consult(home, key, "plan", "--review-limit", "10", question="Another risk?").stdout)
    assert second["max_rounds"] == 10 and second["consultation_id"] != first["consultation_id"]
    assert json.loads(consult(home, key, "plan").stdout)["consultation_id"] == first["consultation_id"]
    assert pre(tool="apply_patch") == {}
    assert consult(home, key, "qa", question="soft?").returncode != 0
    assert stop()["decision"] == "block"
    assert consult(home, key, "qa", "--preview").returncode == 0
    assert stop(continued=True) == stop() == {}
    assert consult(home, key, "qa", question="fail?").returncode != 0
    assert stop(continued=True) == {}
    first = json.loads(consult(home, key, "qa").stdout)
    second = json.loads(consult(home, key, "qa", question="Other coverage?").stdout)
    assert second["consultation_id"] != first["consultation_id"]
    assert json.loads(consult(home, key, "qa").stdout)["status"] == "already_reviewed"
    assert pre(command="Get-Content -Raw 'example.txt'") == {}
    assert stop(continued=True) == {}
    assert pre(command="Set-Content reviewed.txt change") == {}
    assert stop()["decision"] == "block"  # A later edit invalidates earlier QA.
    assert json.loads(consult(home, key, "qa").stdout)["consultation_id"] != first["consultation_id"]
    assert stop() == {}
    assert pre(tool="apply_patch") == {}
    assert consult(home, key, "qa", "--preview", question="terminal?").returncode != 0
    assert "incomplete" in stop()["systemMessage"]
    assert stop(continued=True) == {}
    assert pre(tool="apply_patch", turn="another")["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert stop(turn="another")["decision"] == "block"
