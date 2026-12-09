"""Deterministic issue #13 scenarios through the installed hook and loopback Advisor."""

from contextlib import contextmanager
import json
import os
import re
import subprocess
import sys
import time

from run import ADVISOR, GATE, INSTALL, MODEL, ROOT, gateway, stage


GATE_ID = re.compile(r"(?:Current gate ID: | review )([0-9a-f]{32})")
PACKET = ("Verify the fixture setup", "Fixture checks passed with MiniBot unverified", "Does this evidence support QA?")
CASES = ("unchanged-git", "explicit-resume", "evidence-change", "interrupted-preview",
         "standalone-command", "changed-in-flight", "unverified-evidence", "quiet-hold")


def expected(condition, check):
    if not condition:
        raise AssertionError(check)


def initialise(work):
    no_hooks = work.parent / "empty-hooks"
    no_hooks.mkdir()
    for args in (("init", "-q"), ("add", "artifact.txt"),
                 ("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                  "-c", "commit.gpgsign=false", "commit", "-qm", "Fixture")):
        subprocess.run(["git", "-C", str(work), "-c", f"core.hooksPath={no_hooks}", *args],
                       check=True, capture_output=True, timeout=8)


def manifest(work, caveat="MiniBot unverified"):
    (work / "evidence.json").write_text(json.dumps({
        "target": "Fixture setup", "artifacts": ["artifact.txt"],
        "verification": ["Read artifact.txt"], "caveats": [caveat],
    }), encoding="utf-8")


class Fixture:
    def __init__(self, gate, env, work, server):
        self.gate, self.env, self.work, self.server = gate, env, work, server
        self.events = []

    def invoke(self, *args, data=None):
        try:
            return subprocess.run([sys.executable, str(self.gate), *args], cwd=self.work,
                                  env=self.env, input=data, capture_output=True,
                                  encoding="utf-8", timeout=15)
        except subprocess.TimeoutExpired as exc:
            event = json.loads(data).get("hook_event_name") if args[0] == "hook" else None
            step = event or args[0]
            raise TimeoutError(f"Installed fixture {step} timed out after {len(self.events)} recorded steps.") from exc

    def hook(self, kind, *, turn="turn", session="session", line="", continued=False, cwd=None):
        result = self.invoke("hook", data=json.dumps({
            "hook_event_name": kind, "cwd": str(cwd or self.work), "session_id": session,
            "turn_id": turn, "tool_name": "Bash", "tool_input": {"command": line},
            "stop_hook_active": continued,
        }))
        expected(result.returncode == 0, "hook process succeeded")
        value = json.loads(result.stdout)
        if self.gate.read_bytes() == (ROOT / GATE).read_bytes():
            context = value.get("hookSpecificOutput")
            valid_context = (kind == "PreToolUse" and isinstance(context, dict)
                             and set(context) == {"hookEventName", "additionalContext"}
                             and context["hookEventName"] == kind and isinstance(context["additionalContext"], str))
            expected(value == {} or (set(value) == {"systemMessage"} and isinstance(value["systemMessage"], str))
                     or (set(value) == {"hookSpecificOutput"} and valid_context), "hook output is advisory only")
        self.events.append({"hook": kind, "decision": value.get("decision") or
                            value.get("hookSpecificOutput", {}).get("permissionDecision") or
                            ("notice" if "systemMessage" in value else "quiet")})
        return value

    def context(self, turn="turn", session="session", cwd=None):
        result = self.hook("PreToolUse", turn=turn, session=session, cwd=cwd,
                           line=f"python '{self.gate.as_posix()}' context")
        found = GATE_ID.search(json.dumps(result))
        expected(found, "context returned the current gate ID")
        return found[1]

    def review(self, task, *options, phase="qa", packet=PACKET, ok=True):
        result = self.invoke("review", task, phase, *packet, *options)
        expected((result.returncode == 0) == ok, "review returned expected process status: " + result.stderr[:220])
        if not ok:
            return result.stderr
        value = json.loads(result.stdout)
        self.events.append({k: value.get(k) for k in ("status", "revision", "consultation_id")})
        return value

    def plan(self):
        task = self.context()
        self.review(task, phase="plan")
        return task

    def activity(self):
        expected(self.hook("PreToolUse", line="git status --porcelain") == {},
                 "a covered verification command could run after planning")

    def summary(self):
        return {"events": self.events, "fixture_dispatches": len(self.server.calls)}


@contextmanager
def fixture(folder, case, source=ROOT, profile="A"):
    work = folder / "workspace"
    work.mkdir(parents=True)
    (work / "artifact.txt").write_text("initial\n", encoding="utf-8")
    with gateway(case) as server:
        gate, env = stage(folder, profile, server, source)
        if profile != "A":
            settings = gate.parent / "settings.json"
            configured = json.loads(settings.read_bytes())
            settings.write_text(json.dumps({**configured, "model": MODEL, "critical_model": MODEL}),
                                encoding="utf-8")
        for key in list(env):
            if key.upper().endswith("_PROXY") or key.upper() in (
                "OPENAI_API_KEY", "OPENAI_BASE_URL", "ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL",
            ):
                del env[key]
        env["NO_PROXY"] = "127.0.0.1,localhost"
        # The fixture transport is loopback. Refuse conventional proxy-routed external requests.
        for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
            env[key] = "http://127.0.0.1:1"
        yield Fixture(gate, env, work, server)


def unchanged_git(f):
    initialise(f.work)
    task = f.plan()
    f.activity()
    expected(f.hook("Stop") == {}, "a no-op run does not produce final QA")
    (f.work / "artifact.txt").write_text("changed\n", encoding="utf-8")
    expected(f.hook("Stop").get("systemMessage"), "a genuine write requests QA")
    receipt = f.review(task)
    calls = len(f.server.calls)
    for _ in range(4):
        f.activity()
        expected(f.hook("Stop", continued=True) == {}, "covered no-op activity preserves approval")
        result = f.review(task)
        expected(result["consultation_id"] == receipt["consultation_id"] and
                 result["revision"] == receipt["revision"], "repeat returns the original receipt and revision")
    expected(len(f.server.calls) == calls, "repeat approval caused no Advisor dispatch")
    original_path = f.env["PATH"]
    try:
        f.env["PATH"] = str(f.work)
        expected("incomplete" in f.hook("Stop", continued=True).get("systemMessage", ""),
                 "a temporary Git read failure reports unverified QA without blocking")
        f.review(task, ok=False)
    finally:
        f.env["PATH"] = original_path
    expected(f.review(task)["consultation_id"] == receipt["consultation_id"]
             and len(f.server.calls) == calls, "Git recovery retains the original approval")
    subprocess.run(["git", "add", "artifact.txt"], cwd=f.work, check=True, timeout=8)
    result = f.review(task)
    expected(result["revision"] != receipt["revision"], "staging a change opens a fresh revision")
    (f.work / "new.txt").write_text("new untracked evidence", encoding="utf-8")
    expected(f.review(task)["revision"] != result["revision"], "untracked files are observed")


def explicit_resume(f):
    manifest(f.work)
    old = f.context()
    first = f.review(old, "--qa-evidence", "evidence.json")
    calls = len(f.server.calls)
    for i in range(1, 5):
        turn = str(i)
        task = f.context(turn)
        expected(f.hook("Stop", turn=turn) == {}, "a fresh turn without work stays quiet")
        opts = ("--resume-qa", first["qa_scope"])
        for mode in (("--preview",), ()):
            reuse = f.review(task, *opts, *mode)
            expected(reuse["consultation_id"] == first["consultation_id"] and
                     reuse["status"] == "already_reviewed", "resume reused the approved receipt")
        expected(f.hook("Stop", turn=turn) == {}, "resumed scope stays quiet")
    expected(len(f.server.calls) == calls, "scope reuse had zero additional dispatches")
    f.review(f.context(session="another"), "--resume-qa", first["qa_scope"], ok=False)
    elsewhere = f.work / "other"
    elsewhere.mkdir()
    f.review(f.context("different-cwd", cwd=elsewhere), "--resume-qa", first["qa_scope"], ok=False)


def evidence_change(f):
    manifest(f.work)
    task = f.context()
    first = f.review(task, "--qa-evidence", "evidence.json")
    (f.work / "artifact.txt").write_text("updated\n", encoding="utf-8")
    expected(f.hook("Stop").get("systemMessage"), "artifact change requests fresh QA")
    second = f.review(task, "--resume-qa", first["qa_scope"])
    expected(second["revision"] != first["revision"], "artifact bytes determine the revision")
    manifest(f.work, "MiniBot authenticated")
    third = f.review(task, "--resume-qa", first["qa_scope"])
    expected(third["revision"] != second["revision"], "changed caveat determines the revision")
    # A new decision on the same bytes still requires a new packet.
    f.server.mode = "rework"
    result = f.review(task, "--resume-qa", first["qa_scope"], packet=(*PACKET[:2], "Any coverage missing?"))
    expected(result["status"] == "qa_incomplete", "REWORK is advice, not approval")
    expected(f.hook("Stop", continued=True).get("systemMessage"), "REWORK reports unresolved QA")
    expected(f.hook("Stop", continued=True) == {}, "REWORK recovery cannot loop")


def interrupted_preview(f):
    task = f.plan()
    f.activity()
    expected(f.hook("Stop").get("systemMessage"), "first Stop prompts with outstanding QA")
    manifest(f.work)
    calls = len(f.server.calls)
    preview = f.review(task, "--qa-evidence", "evidence.json", "--preview")
    expected(preview["status"] == "preview" and len(f.server.calls) == calls, "preview did not dispatch")
    expected(f.hook("Stop", continued=True) == {}, "preview does not repeat the same advisory notice")
    f.activity()
    expected("incomplete" in f.hook("Stop", continued=True).get("systemMessage", ""),
             "new covered activity requires fresh QA outside Git")
    expected(all(f.hook("Stop", continued=True) == {} for _ in range(6)), "continuations cannot loop")
    expected(f.review(task, "--qa-evidence", "evidence.json")["status"] == "ok", "retry can submit")
    expected(f.hook("Stop", continued=True) == {}, "approval after retry is quiet")


def standalone_command(f):
    task = f.context()
    text_args = ' '.join(f'"{part}"' for part in PACKET)
    stem = f'python "{f.gate}" review '
    valid = stem + task + " qa " + text_args + " --preview"
    expected(f.hook("PreToolUse", line=valid) == {}, "native path and double-quotes work before plan")
    expected(f.hook("PreToolUse", line=valid.replace("python ", "python.exe -B -X utf8 ", 1)) == {},
             "Windows Python invocation is recognized")
    stale = f.hook("PreToolUse", turn="another", line=valid)
    expected("Stale Spot Advisor gate ID" in json.dumps(stale), "stale IDs get a context recovery message")
    expected("plan review is pending" in json.dumps(f.hook("PreToolUse", line=valid + " ; git status")),
             "compound command still receives planning advice")
    calls = len(f.server.calls)
    expected(f.review(task, "--preview")["status"] == "preview", "standalone review executes without a plan")
    expected(len(f.server.calls) == calls, "preview stays offline")


def changed_in_flight(f):
    task = f.context()
    manifest(f.work)
    f.server.mode = "timeout"  # The fixture delays its otherwise affirmative answer for 1.1 seconds.
    args = ("review", task, "qa", *PACKET, "--qa-evidence", "evidence.json")
    with subprocess.Popen([sys.executable, str(f.gate), *args], cwd=f.work, env=f.env,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8") as child:
        try:
            deadline = time.monotonic() + 4
            while not f.server.calls and child.poll() is None and time.monotonic() < deadline:
                time.sleep(.02)
            expected(f.server.calls and child.poll() is None, "QA reached the fixture provider")
            (f.work / "artifact.txt").write_text("raced\n", encoding="utf-8")
            expected("in progress" in f.review(task, "--qa-evidence", "evidence.json", ok=False),
                     "concurrent reply cannot duplicate a dispatch")
            _, error = child.communicate(timeout=5)
            expected(child.returncode != 0 and "changed during review" in error, "stale approval rejected")
        finally:
            if child.poll() is None:
                child.kill()
                child.communicate()
    expected(len(f.server.calls) == 1, "race had one dispatch")
    f.server.mode = "lookup"
    expected(f.review(task, "--qa-evidence", "evidence.json")["status"] == "ok", "new revision can approve")


def unverified_evidence(f):
    task = f.context()
    manifest(f.work)
    first = f.review(task, "--qa-evidence", "evidence.json")
    (f.work / "artifact.txt").unlink()
    expected(f.hook("Stop").get("systemMessage"), "missing artifact makes QA outstanding")
    f.review(task, "--resume-qa", first["qa_scope"], ok=False)
    f.review(task, "--qa-evidence", "../evidence.json", ok=False)
    expected(len(f.server.calls) == 1, "missing or outside evidence never dispatches")
    (f.work / "artifact.txt").write_text("initial\n", encoding="utf-8")
    expected(f.review(task, "--resume-qa", first["qa_scope"])["revision"] != first["revision"],
             "observed invalidation is not forgotten when a file returns")


def quiet_hold(f):
    context = f.hook("PreToolUse", line=f"python '{f.gate.as_posix()}' context")
    task = re.search(GATE_ID.pattern, json.dumps(context))[1]
    f.server.mode = "rework"
    options = ("--decision-kind", "release")
    expected(f.review(task, *options)["disposition"] == "hold_critical", "REWORK keeps the critical hold")
    expected("critical review is pending" in json.dumps(f.hook("PreToolUse", line="git add artifact.txt")),
             "critical hold is advisory at the hook")
    expected(f.hook("Stop", continued=True) == {}, "quiet profile stays quiet")
    f.server.mode = "lookup"
    expected(f.review(task, *options, packet=(PACKET[0], "New signed record checked", PACKET[2]))[
        "disposition"] == "reviewed", "matching critical approval clears the hold")
    expected(f.hook("PreToolUse", line="git add artifact.txt") == {}, "covered write resumes")


SCENARIOS = dict(zip(CASES, (unchanged_git, explicit_resume, evidence_change, interrupted_preview,
                            standalone_command, changed_in_flight, unverified_evidence, quiet_hold)))
DISPATCHES = dict(zip(CASES, (4, 1, 4, 2, 0, 2, 2, 2)))


def run_case(folder, case, source=ROOT):
    with fixture(folder, case, source, "B" if case == "quiet-hold" else "A") as installed:
        SCENARIOS[case](installed)
        expected(len(installed.server.calls) == DISPATCHES[case], "installed exact dispatch count")
        return installed.summary()


def negative_control(folder):
    source = folder / "rc3"
    for path in (GATE, ADVISOR, INSTALL):
        target = source / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(subprocess.check_output(["git", "show", f"v2.5.1-rc.3:{path}"], cwd=ROOT, timeout=8))
    with fixture(folder / "installed", "rc3-negative-control", source) as f:
        initialise(f.work)
        task = f.plan()
        f.activity()
        first = f.review(task)
        f.activity()
        expected(f.hook("Stop", continued=True).get("decision") == "block",
                 "rc.3 asks for QA after approval and a no-op")
        second = f.review(task)
        expected(second["revision"] != first["revision"] and len(f.server.calls) == 3,
                 "rc.3 emits a duplicate consultation for unchanged evidence")
        command = f'python "{f.gate}" review {task} qa ' + " ".join(f"'{part}'" for part in PACKET)
        expected("plan review required" in json.dumps(f.hook("PreToolUse", turn="new", line=command)),
                 "rc.3 sends a review retry to the plan gate")
        return f.summary()
