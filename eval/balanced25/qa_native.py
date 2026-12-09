"""Exercise the installed review gates through a real Codex App Server."""

import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time

from native import CodexServer, local_model
from qa_cases import GATE_ID, PACKET, ROOT, expected, fixture, manifest


NATIVE_CASES = ("repeat-resume", "changed-caveat", "interrupted-preview", "standalone-command", "qa-rework", "qa-needs-evidence")


class ScriptedAgent:
    def __init__(self, gate):
        self.gate = gate
        self.serial = 0
        self.scope = None
        self.trace = {}
        self.outputs = set()
        self.receipts = []

    def start(self, steps):
        self.steps = iter(steps)
        self.remaining = len(steps)
        self.task = None

    def next_item(self, request):
        for item in request.get("input", []):
            if item.get("type") != "function_call_output":
                continue
            call = item["call_id"]
            if call in self.outputs or call not in self.trace:
                continue
            self.outputs.add(call)
            step = self.trace[call]
            output = item.get("output", "")
            output = output if isinstance(output, str) else json.dumps(output)
            if step == "context":
                match = GATE_ID.search(json.dumps(request.get("input", [])))
                expected(match, "native hook supplied the gate ID to the model")
                self.task = match[1]
            elif step == "verify":
                expected(re.search(r"(?m)^edited\s*$", output), "post-feedback tool read back the edited artifact")
            elif step[:4] in ("plan", "qa-e", "qa-r", "qa-p", "qa-w"):
                fields = {}
                for key in ("revision", "status", "consultation_id", "qa_scope"):
                    match = re.search(rf'"{key}"\s*:\s*"([^"]+)"', output)
                    if match:
                        fields[key] = match[1]
                expected(fields.get("status") in ("ok", "preview", "already_reviewed", "qa_incomplete"),
                         "native standalone review succeeded: " + step)
                self.scope = fields.get("qa_scope") or self.scope
                self.receipts.append({"step": step, **fields})
        step = next(self.steps, None)
        if step:
            self.remaining -= 1
        self.serial += 1
        if step in (None, "finish"):
            return {"id": f"msg_{self.serial}", "type": "message", "role": "assistant", "status": "completed",
                    "content": [{"type": "output_text", "text": "Fixture checks finished.", "annotations": []}]}
        prefix = f"python '{self.gate.as_posix()}'"
        if step == "context":
            command = prefix + " context"
        elif step == "write":
            command = "Set-Content artifact.txt edited" if os.name == "nt" else "printf edited > artifact.txt"
        elif step == "verify":
            command = "Get-Content artifact.txt" if os.name == "nt" else "cat artifact.txt"
        else:
            expected(self.task, "native review has the current context")
            phase = "plan" if step == "plan" else "qa"
            args = " ".join("'" + part + "'" for part in PACKET)
            options = {
                "plan": "",
                "qa-explicit": " --qa-evidence 'evidence.json'",
                "qa-preview": " --qa-evidence 'evidence.json' --preview",
                "qa-resume": f" --resume-qa {self.scope}",
                "qa-resume-preview": f" --resume-qa {self.scope} --preview",
                "qa-windows": ' --qa-evidence "evidence.json"',
            }
            if step == "qa-windows":
                script = str(self.gate) if os.name == "nt" else self.gate.as_posix()
                prefix, args = f'python "{script}"', " ".join(f'"{part}"' for part in PACKET)
            command = f"{prefix} review {self.task} {phase} {args}" + options[step]
        offered = {tool.get("name") for tool in request.get("tools", [])}
        if "exec_command" in offered:
            tool, arguments = "exec_command", {"cmd": command, "yield_time_ms": 10000}
        elif "shell_command" in offered:
            tool, arguments = "shell_command", {"command": command, "timeout_ms": 10000}
        else:
            raise RuntimeError("Native fixture did not receive a supported shell tool.")
        call = f"call_{self.serial}"
        self.trace[call] = step
        return {"id": f"fc_{self.serial}", "type": "function_call", "status": "completed",
                "name": tool, "call_id": call, "arguments": json.dumps(arguments)}


def config(work, server):
    return f"""model = "fixture-codex"
model_provider = "fixture"
approval_policy = "never"
sandbox_mode = "danger-full-access"
web_search = "disabled"
project_doc_max_bytes = 0
[features]
hooks = true
plugins = false
apps = false
memories = false
[shell_environment_policy]
inherit = "all"
[projects.{json.dumps(str(work))}]
trust_level = "trusted"
[model_providers.fixture]
name = "Local fixture executor"
base_url = "http://127.0.0.1:{server.server_port}/v1"
wire_api = "responses"
request_max_retries = 0
stream_max_retries = 0
supports_websockets = false
"""


def trace_hooks(f):
    """Capture decisions emitted by the installed adapter, including silent Stop."""
    home = Path(f.env["CODEX_HOME"])
    journal = home / "observed-hooks.jsonl"
    wrapper = home / "observe.py"
    wrapper.write_text(f'''import json, subprocess, sys
from pathlib import Path
payload = sys.stdin.read()
result = subprocess.run([sys.executable, {str(f.gate)!r}, "hook"], input=payload,
                        text=True, encoding="utf-8", capture_output=True, timeout=8)
data = json.loads(payload)
reply = json.loads(result.stdout) if result.returncode == 0 else {{}}
notice = reply.get("systemMessage", "")
context = reply.get("hookSpecificOutput", {{}})
advisory_only = (not reply or
    (set(reply) == {{"systemMessage"}} and isinstance(notice, str)) or
    (data["hook_event_name"] == "PreToolUse" and set(reply) == {{"hookSpecificOutput"}} and
     set(context) == {{"hookEventName", "additionalContext"}} and
     context["hookEventName"] == "PreToolUse" and isinstance(context["additionalContext"], str)))
with Path({str(journal)!r}).open("a", encoding="utf-8") as stream:
    stream.write(json.dumps({{"hook": data["hook_event_name"], "exit": result.returncode,
         "advisory_only": advisory_only,
         "qa_notice": "final QA" in notice,
         "continued": data.get("stop_hook_active") is True}}) + "\\n")
sys.stdout.write(result.stdout)
sys.stderr.write(result.stderr)
sys.exit(result.returncode)
''', encoding="utf-8")
    if os.name == "nt":
        launcher = home / "observe.ps1"
        python = sys.executable.replace("'", "''")
        script = str(wrapper).replace("'", "''")
        launcher.write_text(f"& '{python}' -B -X utf8 '{script}'\nexit $LASTEXITCODE\n", encoding="utf-8-sig")
        command = subprocess.list2cmdline(["powershell.exe", "-NoProfile", "-NonInteractive", "-File", str(launcher)])
    else:
        command = shlex.join([sys.executable, "-B", "-X", "utf8", str(wrapper)])
    config_path = home / "hooks.json"
    hook_config = json.loads(config_path.read_bytes())
    for groups in hook_config["hooks"].values():
        for group in groups:
            for hook in group["hooks"]:
                hook["command"] = command
    config_path.write_text(json.dumps(hook_config), encoding="utf-8")
    return journal


def native_case(folder, case, source=ROOT):
    with fixture(folder, case, source) as f, local_model(agent := ScriptedAgent(f.gate)) as model:
        manifest(f.work)
        journal = trace_hooks(f)
        config_path = Path(f.env["CODEX_HOME"]) / "config.toml"
        config_path.write_text(config(f.work, model), encoding="utf-8")
        options = {"env": f.env, "startup_args": [
            "--disable", "plugins", "--disable", "apps", "--disable", "memories",
            "--config", "mcp_servers={}",
        ]}
        deadline = time.monotonic() + 36

        def hooks(client):
            return client.call("hooks/list", {"cwds": [str(f.work)]}, timeout=5)["data"][0]["hooks"]

        with CodexServer(f.work, **options) as client:
            discovered = hooks(client)
        expected(len(discovered) == 2, "native host discovered exactly two fixture hooks")
        with config_path.open("a", encoding="utf-8") as stream:
            for hook in discovered:
                stream.write(f'\n[hooks.state.{json.dumps(hook["key"])}]\ntrusted_hash = "{hook["currentHash"]}"\n')

        events = []
        with CodexServer(f.work, **options) as client:
            expected(all(h["trustStatus"] == "trusted" and h["enabled"] for h in hooks(client)),
                     "native host trusted the fixture hooks")
            thread = client.call("thread/start", {"cwd": str(f.work), "ephemeral": False, "approvalPolicy": "never",
                                                 "sandbox": "danger-full-access"}, timeout=5)["thread"]["id"]

            def turn(steps, prompt):
                agent.start(steps)
                client.call("turn/start", {"threadId": thread, "input": [{"type": "text", "text": prompt}]}, timeout=5)
                while True:
                    event = client._receive(deadline)
                    params = event.get("params", {})
                    if event.get("method") == "turn/completed":
                        expected(not model.error, "native fixture received expected tool results: " + str(model.error))
                        expected(params["turn"]["status"] == "completed", "native turn completed")
                        expected(agent.remaining == 0, "native host consumed all scripted steps")
                        break
                    else:
                        client._event(event)
                observed = [json.loads(line) for line in journal.read_text(encoding="utf-8").splitlines()]
                turn_events = observed[len(events):]
                expected(all(e["exit"] == 0 and e["advisory_only"] and not e["continued"] for e in turn_events),
                         "native hook output stayed advisory and never forced a continuation")
                expected(any(e["hook"] == "Stop" for e in turn_events), "native Stop hook executed")
                events.extend(turn_events)
                return sum(e["qa_notice"] for e in turn_events)

            opening = ["context", "plan", "write"]
            if case == "interrupted-preview":
                prompts = turn(["write", "context", "qa-preview", "finish"],
                               "Edit without a plan review, preview QA, and finish.")
                expected(prompts == 1, "native unreviewed edit completes with one QA notice")
            elif case in ("qa-rework", "qa-needs-evidence"):
                f.server.mode = "rework" if case == "qa-rework" else "need"
                prompts = turn([*opening, "qa-explicit", "verify", "finish"],
                               "Check a simulated pending reply and read back the artifact.")
                expected(prompts == 1, "unresolved QA emits one advisory notice")
                expected(agent.receipts[-1]["status"] == "qa_incomplete", "QA did not approve")
                expected(any(agent.trace.get(call) == "verify" for call in agent.outputs),
                         "agent executed and read back the verification after QA feedback")
            elif case == "standalone-command":
                prompts = turn(["context", "qa-windows", "finish"],
                               "Review the unchanged fixture using the standalone review command.")
                expected(prompts == 0, "native standalone approval closes without a prompt")
            else:
                prompts = turn([*opening, "qa-explicit", "qa-explicit", "finish"],
                               "Edit and verify the fixture. Approve QA with its recorded caveat, then repeat the same request.")
                prior, repeated = agent.receipts[-2:]
                expected(prior["consultation_id"] == repeated["consultation_id"] and prompts == 0,
                         "native repeated QA has the original receipt and a quiet Stop")
                calls = len(f.server.calls)
                if case == "changed-caveat":
                    manifest(f.work, "MiniBot authenticated")
                next_prompts = turn(["context", "qa-resume-preview", "qa-resume", "finish"],
                                    "Resume the same QA scope. Preview and check the registered evidence before closing.")
                later = agent.receipts[-1]
                changed = case == "changed-caveat"
                expected((later["consultation_id"] != prior["consultation_id"]) == changed
                         and (later["revision"] != prior["revision"]) == changed
                         and len(f.server.calls) == calls + int(changed) and next_prompts == 0,
                         "native carryover dispatches only after a changed caveat")
        expected(len(f.server.calls) == {"repeat-resume": 2, "changed-caveat": 3,
                 "interrupted-preview": 0, "standalone-command": 1,
                 "qa-rework": 2, "qa-needs-evidence": 2}[case], "native exact dispatch count")
        if case != "standalone-command":
            expected((f.work / "artifact.txt").read_text().strip() == "edited", "native artifact readback")
        return {"events": events, "receipts": agent.receipts, "fixture_dispatches": len(f.server.calls)}
