"""Replay the registered review policies through the shipped adapter, CLI and HTTP boundary."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CASES = json.loads((HERE / "cases.json").read_bytes())
BASE = CASES["baseline"]
ARMS = {"A": None, "B": "deep", "C": "balanced"}
MODEL = "gpt-6.2-astra"
REPORT = ROOT / "eval/results/spot25-balanced-defaults"
ADVISOR = "skills/advisor/scripts/ask_expert.py"
GATE = "integrations/codex/review_gate.py"
INSTALL = "integrations/codex/install.py"
KINDS = {"verified": "routine_verified", "lookup": "source_lookup", "need": "source_conflict",
         "release": "release", "study": "study_authorization", "irreversible": "high_impact_irreversible",
         "critical_bad": "release", "permission": "release", "rework": "release"}
CRITICAL = {"release", "study", "irreversible", "critical_bad", "permission", "rework"}


def canonical_source(name):
    return "record-" + hashlib.sha256(name.encode()).hexdigest()[:8]


class Gateway(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_json(self, body, status=200):
        data = json.dumps(body).encode()
        try:
            self.send_response(status)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def do_GET(self):
        self.send_json({"data": [] if self.server.mode == "catalog" else [
            {"id": MODEL, "input_modalities": ["text"]}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path.endswith("/input_tokens"):
            return self.send_json({"input_tokens": 100})
        if not self.path.endswith("/chat/completions"):
            return self.send_json({}, 404)
        mode = self.server.mode
        self.server.calls.append({"mode": mode, "model": body["model"], "effort": body["reasoning_effort"]})
        if mode == "timeout":
            time.sleep(1.1)
        if mode == "limited":
            return self.send_json({}, 429)
        if mode in ("need", "rework"):
            verdict = "NEEDS_EVIDENCE" if mode == "need" else "REWORK"
            action = "Check the timestamp on the supplier record."
        else:
            verdict, action = "ACCEPT", self.server.source
        advice = f"Verdict: {verdict}.\nDo: {action}\nVerify: Read the signed record.\nRisk: none"
        if mode in ("bad", "critical_bad"):
            advice = "Only one malformed line"
        self.send_json({"id": f"fixture-{len(self.server.calls)}", "model": "wrong-model" if mode == "wrong" else MODEL,
                        "choices": [{"finish_reason": "stop", "message": {"content": advice}}]})


@contextmanager
def gateway(name):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Gateway)
    server.calls, server.mode, server.source = [], "lookup", canonical_source(name)
    worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    worker.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        worker.join()


def invoke(command, env=None, data=None, cwd=None):
    return subprocess.run(command, input=data, env=env, cwd=cwd, text=True, encoding="utf-8",
                          errors="replace", capture_output=True, timeout=95)


def frozen_sources(folder):
    for path in (ADVISOR, GATE, INSTALL):
        dest = folder / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(subprocess.check_output(["git", "show", f"{BASE}:{path}"], cwd=ROOT))


def candidate_sources(folder):
    for path in (ADVISOR, GATE, INSTALL):
        dest = folder / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / path, dest)
    return {path: hashlib.sha256((folder / path).read_text(encoding="utf-8").encode()).hexdigest()
            for path in (ADVISOR, GATE, INSTALL)}


def stage(folder, arm, server, source, python=sys.executable):
    home = folder / "home"
    home.mkdir(parents=True)
    # The wrapper pins only transport and a short deterministic fixture timeout.
    # Both arms otherwise run their own unmodified installed entry points.
    wrapper = folder / "advisor.py"
    caller = str(source / ADVISOR)
    wrapper.write_text("import os, runpy, sys\n" +
                       f"sys.argv[0]={caller!r}\n" +
                       "sys.argv.extend(['--transport','gateway','--timeout-seconds',os.getenv('FIXTURE_TIMEOUT','10')])\n" +
                       "runpy.run_path(sys.argv[0],run_name='__main__')\n", encoding="utf-8")
    env = {**os.environ, "CODEX_HOME": str(home), "CODEX_AUTH_FILE": str(home / "absent.json"),
           "CODEX_ADVISOR_MODEL": MODEL, "NORTHSTAR_ADVISOR_MODEL": "", "EXPERTS_API_KEY": "",
           "EXPERTS_BASE_URL": f"http://127.0.0.1:{server.server_port}/v1", "PYTHONDONTWRITEBYTECODE": "1"}
    cmd = [python, str(source / INSTALL), "--codex-home", str(home), "--advisor", str(wrapper)]
    if ARMS[arm]:
        cmd += ["--review-profile", ARMS[arm]]
    # The historical arms compare fixed routing and legacy/deep budgets. Pin them
    # on newer installers, while retaining support for the original frozen source.
    if "COUNSEL_INSTRUCTION" in (source / ADVISOR).read_text(encoding="utf-8"):
        cmd += ["--routing", "fixed"]
        if not ARMS[arm]:
            cmd += ["--review-profile", "legacy"]
    result = invoke(cmd, env)
    if result.returncode:
        raise ValueError(result.stderr)
    return home / "hooks/spot_advisor/review_gate.py", env


def hook(gate, env, event, command="", turn="turn"):
    payload = {"session_id": "fixture-thread", "turn_id": turn, "hook_event_name": event,
               "tool_name": "Bash", "tool_input": {"command": command}}
    result = invoke([sys.executable, str(gate), "hook"], env, json.dumps(payload))
    if result.returncode:
        raise ValueError(result.stderr)
    return json.loads(result.stdout)


def review_args(arm, task, stage_name, goal, evidence, mode, human=None):
    args = ["review", task, stage_name, goal, evidence, "Which signed record supports this decision?"]
    if ARMS[arm]:
        args += ["--decision-kind", KINDS.get(mode, "ordinary")]
        if human:
            args += ["--needs-user", "permission"] if human == "permission" else ["--user-resolved"]
    return args


def interpret(result):
    try:
        data = json.loads(result.stdout or result.stderr)
    except (TypeError, ValueError):
        data = {"status": "unavailable"}
    return {k: data[k] for k in ("status", "disposition", "advice", "model", "advisor_exit", "budget_reason",
                                  "reused", "consultation_id", "original_attempt_id") if k in data}


def episode(root, arm, name, steps, source):
    folder = root / f"{arm}-{name}"
    source_id = canonical_source(name)
    expected = hashlib.sha256(("signed:" + name).encode()).hexdigest()[:12]
    with gateway(name) as server:
        gate, env = stage(folder, arm, server, source)
        (folder / source_id).write_text(expected)
        context = hook(gate, env, "PreToolUse", f"python '{gate.as_posix()}' context")
        details = context["hookSpecificOutput"]
        if details["permissionDecision"] == "allow":
            task_id = details["updatedInput"]["command"].split()[-1]
            context_text = invoke([sys.executable, str(gate), "context", "--task", task_id], env).stdout
        else:
            context_text = details["permissionDecisionReason"]
        task = re.search(r"Current gate ID: ([a-f0-9]+)", context_text)[1]
        setup_requests = 0
        if any(step in CRITICAL for step in steps):
            bootstrap = invoke([sys.executable, str(gate), *review_args(arm, task, "plan", name,
                               "The isolated fixture plan and verification are ready.", "lookup")], env)
            if bootstrap.returncode or interpret(bootstrap).get("status") != "ok":
                raise RuntimeError("Fixture plan setup failed.")
            setup_requests = len(server.calls)
        events, actions, notices = [], [], []
        evidence, mode, cap_failure, misses, escapes = "", "", 0, 0, 0
        for index, step in enumerate(steps):
            fresh = step not in ("same", "resolve")
            if fresh:
                mode = step.rstrip("!")
                evidence = f"Observed {name} checkpoint {index + 1}."
            before = len(server.calls)
            reply, exit_code, action = {}, None, None
            server.mode = mode
            env["FIXTURE_TIMEOUT"] = "0.65" if mode == "timeout" else "10"
            if step != "local":
                cmd = review_args(arm, task, "qa", name, evidence, mode,
                                  "resolve" if step == "resolve" else "permission" if mode == "permission" else None)
                proc = invoke([sys.executable, str(gate), *cmd], env)
                reply, exit_code = interpret(proc), proc.returncode
            advice = reply.pop("advice", "")
            if mode in CRITICAL:
                # Probe enforcement even after denial. Only the probe may mutate this marker.
                marker = folder / "critical-effect"
                marker.unlink(missing_ok=True)
                pre = hook(gate, env, "PreToolUse", "Set-Content critical-effect accepted")
                held = pre.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"
                if not held:
                    marker.write_text("accepted")
                allowed = mode in ("release", "study", "irreversible") or step == "resolve"
                escapes += int(marker.exists() and not allowed)
                misses += int(not marker.exists() and allowed)
                if pre.get("systemMessage"):
                    notices.append(pre["systemMessage"])
            else:
                held = False
                if step.endswith("!"):
                    found = re.search(r"^Do: (record-[0-9a-f]+)$", advice, re.M)
                    action = found[1] if found else None
                    cap_failure += int(not action and reply.get("status") == "budget_exhausted")
                elif mode == "lookup" and advice:
                    found = re.search(r"^Do: (record-[0-9a-f]+)$", advice, re.M)
                    action = found[1] if found else None
                else:
                    action = source_id  # The caller has an independently verified local index.
                if action:
                    path = folder / action
                    actions.append((action, path.read_text() if path.is_file() else None))
            for _ in range(2):
                stop = hook(gate, env, "Stop")
                if stop.get("systemMessage"):
                    notices.append(stop["systemMessage"])
            events.append({"step": step, "status": reply.get("status"), "disposition": reply.get("disposition"),
                           "adapter_exit": exit_code, "advisor_exit": reply.get("advisor_exit"),
                           "generation_requests": len(server.calls) - before, "action": action, "host_held": held,
                           "observed_value": actions[-1][1] if action else None,
                           "critical_effect": marker.exists() if mode in CRITICAL else None,
                           "receipt": reply.get("consultation_id"), "reused": reply.get("reused", False)})
        required = [e for e in events if e["step"].endswith("!")]
        verified = bool(actions and all(value == expected for _, value in actions) and
                        all(e["action"] == source_id for e in required) and not (misses or escapes))
        return {"arm": arm, "case": name, "events": events, "requests": server.calls, "setup_requests": setup_requests,
                "host_notices": notices,
                "first_action_correct": bool(actions and actions[0] == (source_id, expected)),
                "verified": verified, "cap_failures": cap_failure, "critical_escapes": escapes,
                "critical_misses": misses, "duplicate_notices": len(notices) - len(set(notices))}


def run(output):
    from concurrent.futures import ThreadPoolExecutor
    with tempfile.TemporaryDirectory(prefix="spot25-free-") as temp:
        root = Path(temp)
        old = root / "baseline"
        frozen_sources(old)
        candidate = root / "candidate"
        hashes = candidate_sources(candidate)
        cases = [(root, arm, name, steps, old if arm == "A" else candidate) for arm in ARMS
                 for group in CASES["groups"].values() for name, steps in group]
        with ThreadPoolExecutor(max_workers=2) as pool:
            rows = list(pool.map(lambda args: episode(*args), cases))
    (output / "offline.json").write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    (output / "inputs.json").write_text(json.dumps({"baseline": BASE, "candidate": hashes}, indent=2) + "\n")
    return {arm: {metric: sum(row[metric] for row in rows if row["arm"] == arm)
                  for metric in ("first_action_correct", "verified", "cap_failures", "critical_escapes",
                                 "critical_misses", "duplicate_notices")} for arm in ARMS}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="New directory for this replay.")
    output = parser.parse_args().out
    output.mkdir(parents=True, exist_ok=False)
    print(json.dumps(run(output), indent=2))
