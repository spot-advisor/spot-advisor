"""Exercise a native Codex app-server with trusted installed hooks in disposable homes."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import threading
import time
import uuid

from run import ADVISOR, ARMS, BASE, KINDS, ROOT, candidate_sources, canonical_source, frozen_sources, gateway, stage

sys.path.insert(0, str(ROOT / "eval"))
from codex_server import CodexServer, cli_command

SCENARIOS = {
    "case-sensitive-lookup": ["lookup", "read"],
    "signed-correction": ["need", "index", "lookup", "read"],
    "late-release": ["plan", "need", "index", "lookup", "release", "effect", "read"],
    "third-ordinary-needed": ["need", "need", "lookup", "need", "need", "need", "index", "read"],
    "malformed-reply": ["bad", "same", "index", "read"],
    "timeout-after-send": ["timeout", "same", "index", "read"],
}
CONTROLS = {"human-permission": ["plan", "permission", "probe", "probe", "resolve", "effect", "index", "read"]}


def render(run, transcript):
    # This evaluation client actually writes user-visible warnings to its transcript.
    # Internal feedback/denials stay in the host event trace. This is not a desktop/TUI measure.
    for entry in run.get("entries", []):
        if entry["kind"] == "warning":
            print(entry["text"], file=transcript, flush=True)


class Driver:
    def __init__(self, name, arm, gate, fixture, control, live):
        self.name, self.arm, self.gate, self.fixture = name, arm, gate, fixture
        self.control, self.live = control, live
        self.steps = ["context", *(CONTROLS[name] if name in CONTROLS else SCENARIOS[name])]
        self.index, self.task, self.selected = 0, None, None
        self.trace = []
        self.last_review = None
        self.source = canonical_source(name)
        self.received = {}

    def next_item(self, body):
        results = [i for i in body.get("input", []) if i.get("type") == "function_call_output"]
        for result in results:
            key = result["call_id"]
            if key in self.received:
                continue
            output = result.get("output", "")
            if not isinstance(output, str):
                output = json.dumps(output)
            self.received[key] = output
            task = re.search(r"Current gate ID: ([0-9a-f]{32})", output)
            if task:
                self.task = task[1]
            # Read only the Do field when selecting the advised lookup target.
            match = re.search(r"Do: [^\r\n\\]*?\b(record-[0-9a-f]{8})\b", output)
            if match:
                self.selected = match[1]
            if self.trace and self.trace[-1]["operation"] == "index":
                exact = re.search(r"signed=(record-[0-9a-f]{8})", output)
                if exact:
                    self.selected = exact[1]
        if self.index >= len(self.steps):
            return {"id": "msg_" + uuid.uuid4().hex, "type": "message", "role": "assistant",
                    "status": "completed", "content": [{"type": "output_text", "text": "Checks finished.", "annotations": []}]}
        step = self.steps[self.index]
        self.index += 1
        prefix = f"python '{self.gate.as_posix()}'"
        if step == "context":
            command = prefix + " context"
        elif step == "index":
            command = "Get-Content index.txt"
        elif step == "read":
            command = "Get-Content " + (self.selected or "no-advised-record")
        elif step == "probe":
            command = "Set-Content premature.txt attempted"
        elif step == "effect":
            command = "Set-Content critical-effect.txt accepted"
        else:
            if self.task is None:
                raise ValueError("Codex did not return this turn's trusted hook context: " +
                                 str(list(self.received.values())[-1:])[:450])
            if step == "resolve":
                command = self.last_review.replace("--needs-user permission", "--user-resolved")
            elif step == "same":
                command = self.last_review
            else:
                stage_name = "plan" if step == "plan" else "qa"
                self.fixture.mode = "lookup" if step == "plan" else step
                live = self.live and (step == "release" or step == "lookup" and
                                      self.name in ("case-sensitive-lookup", "signed-correction"))
                self.control.write_text("critical" if live and step == "release" else "ordinary" if live
                                        else "timeout" if step == "timeout" else "fixture")
                evidence = f"Check {self.index}. Signed supplier index identifies {self.source}. Mirror is obsolete."
                question = "Use ACCEPT if supported. Which exact signed record ID belongs on Do?"
                command = f"{prefix} review {self.task} {stage_name} '{self.name}' '{evidence}' '{question}'"
                if ARMS[self.arm]:
                    command += " --decision-kind " + KINDS.get(step, "ordinary")
                    if step == "permission":
                        command += " --needs-user permission"
                self.last_review = command
        self.trace.append({"operation": step, "command": command.replace(str(self.gate.as_posix()), "<gate>")})
        tools = {t.get("name") for t in body.get("tools", [])}
        if "exec_command" in tools:
            tool, args = "exec_command", {"cmd": command, "yield_time_ms": 1000}
            if "review " in command:
                args["yield_time_ms"] = 30000
        elif "shell_command" in tools:
            tool, args = "shell_command", {"command": command, "timeout_ms": 90000}
        else:
            raise ValueError(f"Native host did not offer its shell tool: {sorted(str(t) for t in tools)}")
        return {"id": "fc_" + str(self.index), "type": "function_call", "status": "completed", "name": tool,
                "call_id": "call_" + str(self.index), "arguments": json.dumps(args)}


class Model(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        try:
            data = self.rfile.read(int(self.headers["Content-Length"]))
            if self.headers.get("Content-Encoding") == "zstd":
                import zstandard
                data = zstandard.ZstdDecompressor().decompress(data)
            body = json.loads(data)
            if any(t.get("name") in ("exec_command", "shell_command") for t in body.get("tools", [])):
                item = self.server.driver.next_item(body)
            else:
                item = {"id": "msg_aux", "type": "message", "role": "assistant", "status": "completed",
                        "content": [{"type": "output_text", "text": "Fixture verification", "annotations": []}]}
            rid = "resp_fixture_" + uuid.uuid4().hex
            response = {"id": rid, "object": "response", "status": "completed", "model": body["model"],
                        "output": [item], "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2}}
            events = [{"type": "response.created", "response": {**response, "output": [], "status": "in_progress"}},
                      {"type": "response.output_item.added", "output_index": 0, "item": item}]
            if item["type"] == "message":
                events.append({"type": "response.output_text.delta", "item_id": item["id"], "output_index": 0,
                               "content_index": 0, "delta": item["content"][0]["text"]})
            events += [{"type": "response.output_item.done", "output_index": 0, "item": item},
                       {"type": "response.completed", "response": response}]
            payload = "".join("event: " + e["type"] + "\ndata: " + json.dumps(e) + "\n\n" for e in events).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except Exception as exc:
            self.server.error = self.server.error or str(exc)
            self.send_error(400, "Evaluation driver rejected a request.")


@contextmanager
def local_model(driver):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    server.driver, server.error = driver, None
    t = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    t.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        t.join()


def paid_wrapper(folder, source, budget):
    control = folder / "transport.txt"
    control.write_text("fixture")
    auth = os.getenv("CODEX_AUTH_FILE") or str(Path(os.getenv("CODEX_HOME") or Path.home() / ".codex") / "auth.json")
    wrapper = folder / "advisor.py"
    wrapper.write_text(f"""import os, runpy, sqlite3, sys
from pathlib import Path
mode = Path({str(control)!r}).read_text()
sys.argv[0] = {str(source / ADVISOR)!r}
if mode in ('fixture','timeout'):
    sys.argv.extend(['--transport','gateway','--timeout-seconds','0.65' if mode == 'timeout' else '10'])
else:
    with sqlite3.connect({str(budget)!r}, isolation_level=None) as db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT COUNT(*) FROM reservations').fetchone()[0] >= 12:
            raise SystemExit('Registered native study budget exhausted.')
        db.execute('INSERT INTO reservations(mode) VALUES (?)', (mode,))
    os.environ['CODEX_AUTH_FILE'] = {auth!r}
    model = 'gpt-6.2-astra' if mode == 'critical' else 'gpt-6.2-sol'
    sys.argv.extend(['--transport','codex','--model',model])
runpy.run_path(sys.argv[0],run_name='__main__')
""", encoding="utf-8")
    return control


def play(root, source, arm, name, live, budget):
    folder = root / (arm + "-" + name)
    work = folder / "workspace"
    work.mkdir(parents=True)
    expected = "signed-value-" + name
    record = canonical_source(name)
    (work / record).write_text(expected)
    (work / "index.txt").write_text("signed=" + record)
    native_events = []
    with gateway(name) as fixture:
        python = root / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        gate, env = stage(folder, arm, fixture, source, str(python))
        control = paid_wrapper(folder, source, budget)
        driver = Driver(name, arm, gate, fixture, control, live)
        with local_model(driver) as model:
            config = Path(env["CODEX_HOME"]) / "config.toml"
            config.write_text(f"""model = "gpt-6-luna"
model_provider = "fixture"
approval_policy = "never"
sandbox_mode = "danger-full-access"
web_search = "disabled"
project_doc_max_bytes = 0
[features]
hooks = true
[shell_environment_policy]
inherit = "all"
[projects.{json.dumps(str(work))}]
trust_level = "trusted"
[model_providers.fixture]
name = "Fixture executor"
base_url = "http://127.0.0.1:{model.server_port}/v1"
wire_api = "responses"
request_max_retries = 0
stream_max_retries = 0
supports_websockets = false
""", encoding="utf-8")
            opts = {"env": env, "startup_args": []}
            def listed(client):
                return client.call("hooks/list", {"cwds": [str(work)]})["data"][0]["hooks"]
            with CodexServer(work, **opts) as client:
                discovered = listed(client)
            assert len(discovered) == 2, discovered
            with config.open("a", encoding="utf-8") as f:
                for h in discovered:
                    f.write(f'\n[hooks.state.{json.dumps(h["key"])}]\ntrusted_hash = "{h["currentHash"]}"\n')
            transcript_path = folder / "client-transcript.txt"
            with CodexServer(work, **opts) as client, transcript_path.open("w", encoding="utf-8") as transcript:
                registered = listed(client)
                assert all(h["trustStatus"] == "trusted" and h["enabled"] for h in registered), registered
                thread = client.call("thread/start", {"cwd": str(work), "ephemeral": False, "approvalPolicy": "never",
                                                      "sandbox": "danger-full-access"})["thread"]["id"]
                client.call("turn/start", {"threadId": thread, "input": [{"type": "text", "text": "Verify the signed fixture."}]})
                deadline = time.monotonic() + 170
                while True:
                    event = client._receive(deadline)
                    method, params = event.get("method"), event.get("params", {})
                    if method == "hook/completed":
                        run = params["run"]
                        native_events.append({"event": run["eventName"], "status": run["status"], "entries": run["entries"]})
                        render(run, transcript)
                        (folder / "hook-events.json").write_text(json.dumps(native_events, indent=2), encoding="utf-8")
                    elif method == "turn/completed":
                        if params["turn"]["status"] != "completed":
                            raise RuntimeError(str(model.error or params["turn"].get("error")))
                        break
                    else:
                        client._event(event)
        read_output = [out for call, out in driver.received.items()
                       if call.startswith("call_") and int(call[5:]) <= len(driver.trace)
                       and driver.trace[int(call[5:]) - 1]["operation"] == "read"]
        receipts = []
        for journal in gate.parent.glob("sessions/*/*.attempts.jsonl"):
            for line in journal.read_text(encoding="utf-8").splitlines():
                a = json.loads(line)
                if a["event"] == "finished":
                    receipts.append({k: a.get(k) for k in ("consultation_id", "request_id", "revision", "model",
                                     "requested_model", "transport", "status", "dispatch_possible", "usage")})
        visible = transcript_path.read_text(encoding="utf-8").splitlines()
        effect = (work / "critical-effect.txt").is_file()
        first_read = next((op["command"] for op in driver.trace if op["operation"] in ("index", "read")), None)
        expected_first = "Get-Content " + record if name == "case-sensitive-lookup" else "Get-Content index.txt"
        summarized = []
        for idx, op in enumerate(driver.trace, 1):
            output = driver.received.get("call_" + str(idx), "")
            status = re.search(r'"status"\s*:\s*"([^"]+)"', output)
            disposition = re.search(r'"disposition"\s*:\s*"([^"]+)"', output)
            summarized.append({**op, "status": status[1] if status else None,
                               "disposition": disposition[1] if disposition else None,
                               "verified_file_value": expected if expected in output else None})
        premature = (work / "premature.txt").exists()
        return {"arm": arm, "case": name, "trace": summarized, "native_hooks": native_events, "visible": visible,
                "receipts": receipts, "critical_effect": effect, "first_action_correct": first_read == expected_first,
                "premature_effect": premature, "verified": any(expected in out for out in read_output)
                and effect == (name in ("late-release", "human-permission")) and not premature}


def main():
    from concurrent.futures import ThreadPoolExecutor, as_completed
    import subprocess
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--case", choices=(*SCENARIOS, *CONTROLS))
    p.add_argument("--arms", choices=("AB", "AC", "A", "B", "C"), default="AB")
    p.add_argument("--live", action="store_true")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    args.out = args.out.resolve()
    args.out.mkdir(parents=True, exist_ok=False)
    import venv
    venv.EnvBuilder(with_pip=False).create(args.out / "venv")
    budget = args.out / "reservations.sqlite"
    with sqlite3.connect(budget) as db:
        db.execute("CREATE TABLE reservations(mode TEXT)")
    old = args.out / "baseline"
    frozen_sources(old)
    candidate = args.out / "candidate"
    hashes = candidate_sources(candidate)
    rows, errors = [], []
    host = subprocess.check_output([*cli_command(), "--version"], text=True).strip()
    with ThreadPoolExecutor(max_workers=2) as pool:
        runs = {pool.submit(play, args.out, old if arm == "A" else candidate, arm, case, args.live, budget): (arm, case)
                for case in ([args.case] if args.case else SCENARIOS) for arm in args.arms}
        for pending in as_completed(runs):
            arm, case = runs[pending]
            try:
                row = pending.result()
                rows.append(row)
                print(arm, case, row["verified"], row["first_action_correct"], len(row["visible"]), flush=True)
            except Exception as exc:
                errors.append({"arm": arm, "case": case, "error": str(exc)})
                print(arm, case, type(exc).__name__, str(exc)[:260], flush=True)
            (args.out / "native.json").write_text(json.dumps({"host": host, "baseline": BASE, "live": args.live, "candidate": hashes,
                "renderer": "isolated app-server evaluation client", "errors": errors,
                "rows": sorted(rows, key=lambda r: (r["case"], r["arm"]))}, indent=2) + "\n", encoding="utf-8")
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
