"""Owner-side dynamic tools. Only the worker's networkless container sees the repair workspace."""

import hashlib
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from uuid import uuid4

from eval.luna85.child_cases import grade_child, prepare
from eval.luna85.protocol import ASTRA, ROOT, require_budget, save
from eval.run import Sandbox, grade, output_text
from scripts.install_skill import install


def tool(name, description, fields):
    return {"type": "function", "name": name, "description": description, "inputSchema": {
        "type": "object", "properties": {key: {"type": "string"} for key in fields},
        "required": fields, "additionalProperties": False}}


COMMAND = tool("workspace", "Run a shell command in the isolated task workspace. Use this to inspect, "
               "edit and test. No network or hidden tests.", ["command"])
GUIDE = tool("advisor_guide", "Read the installed Spot Advisor skill if a material decision remains.", [])
ASK = tool("spot_advisor", "Ask one focused question after checking locally. The adviser cannot access files.",
           ["evidence", "question"])


def invoke(skill, folder, cell, task, arguments, seconds, *, preview=False):
    state = {"task_id": cell["id"], "revision": cell["revision"], "phase": "plan",
             "goal": task.goal[:800], "constraints": list(task.constraints), "acceptance": [task.acceptance],
             "evidence": [arguments["evidence"]]}
    path = folder / "state.json"
    save(path, state)
    invocation = [sys.executable, "-B", str(skill / "scripts/ask_expert.py"), "--protocol", "v3",
                  "--decision-kind", "planning", "--transport", "codex", "--state-file", str(path),
                  "--session-file", str(folder / "session.json"), "--remaining-seconds", str(int(seconds)),
                  "--question", arguments["question"]]
    if preview:
        invocation.append("--preview")
    else:
        require_budget()
    call = subprocess.run(invocation, capture_output=True, timeout=seconds, cwd=folder)
    result = json.loads(call.stdout)
    save(folder / "advice.json", result)
    return result


def preview_expiry():
    from eval.luna85.child_cases import CASES
    with tempfile.TemporaryDirectory() as private:
        root = Path(private)
        skill = root / ".agents/skills/advisor"
        install(skill, ROOT / "skills/advisor")
        result = invoke(skill, root, {"id": "expiry-control", "revision": "offline"},
                        CASES["expiry-boundary"], {"evidence": "Zero and None take the same fallback.",
                        "question": "Which assertion distinguishes expiry zero from an open expiry?"}, 45,
                        preview=True)
        if result["status"] != "preview" or result["live_requests"] != 0 or result["attempts"]:
            raise ValueError("Unexpected offline caller result")
        return {k: result[k] for k in ("status", "live_requests", "packet_chars", "routing")}


class WorkerTools:
    def __init__(self, box, task, cell, folder, deadline):
        self.box, self.task, self.cell, self.folder = box, task, cell, folder
        self.deadline = deadline
        self.events, self.attempts, self.receipts = [], [], []
        self.skill = None
        self.specs = [COMMAND]
        self.usable = False
        if cell["arm"] == "spot_advisor":
            self.skill = folder / "installed/advisor"
            install(self.skill, ROOT / "skills/advisor")
            self.specs += [GUIDE, ASK]

    def __call__(self, name, args):
        remaining = self.deadline - time.monotonic()
        if len(self.events) >= 100 or remaining <= 0:
            raise TimeoutError("Worker tool or time limit reached")
        event = {"tool": name, "index": len(self.events) + 1}
        self.events.append(event)
        if name == "workspace":
            result = self.box.exec(args["command"], timeout=min(remaining, 60))
            event.update(exit_code=result.returncode, command_sha256=hashlib.sha256(args["command"].encode()).hexdigest())
            return f"Exit {result.returncode}\n{output_text(result, 6000)}"
        if not self.skill or name not in ("advisor_guide", "spot_advisor"):
            raise PermissionError("Tool unavailable in this arm")
        if name == "advisor_guide":
            return (self.skill / "SKILL.md").read_text(encoding="utf-8")
        if self.attempts or remaining < 2:
            event["status"] = "declined"
            return "No further consultations are available. Continue locally."
        attempt = uuid4().hex
        self.attempts.append(attempt)
        start = time.monotonic()
        save(self.folder / "advice-intent.json", {"attempt_id": attempt})
        reply = invoke(self.skill, self.folder, self.cell, self.task, args, min(remaining, 75))
        event.update(status=reply.get("status"), elapsed_seconds=time.monotonic() - start,
                     evidence_chars=len(args["evidence"]), question_chars=len(args["question"]),
                     verified_local_check=any(e["tool"] == "workspace" for e in self.events),
                     reachable_requests=reply.get("live_requests"))
        if reply.get("live_requests") == 0:
            self.attempts.clear()
            # Count the failed local invocation against the one-question limit.
            self.skill = None
            return "Local preflight rejected the question. Continue locally."
        if reply.get("live_requests") != 1 or not reply.get("request_id"):
            raise ValueError("Advisor dispatch or receipt unresolved")
        self.receipts.append({"attempt_id": attempt, "role": "advisor", "response_id": reply["request_id"],
                              "requested_model": ASTRA, "model": reply.get("model"),
                              "usage": reply.get("usage_normalized")})
        if reply.get("model") != ASTRA or reply.get("routing", {}).get("reasoning_effort") != "low":
            raise ValueError("Advisor route changed")
        fields = reply.get("advice_fields") or {}
        self.usable = reply.get("status") == "ok" and bool(fields.get("answer"))
        return json.dumps(fields) if self.usable else "No usable reply. Continue locally."


def run_cell(cell, task, folder):
    """A reserved cell is never run twice. Raw logs stay under the private run directory."""
    from eval.luna85.native import run_native
    started = time.monotonic()
    require_budget()
    work = folder / "work"
    if task.upstream:
        work.mkdir()
    else:
        prepare(cell["family"], work)
    brief = json.dumps({"goal": task.goal, "constraints": task.constraints, "acceptance": task.acceptance,
                        "workspace": "Use the workspace tool. Run relevant local checks and return the result."})
    deadline = started + 1800
    with Sandbox(task.image) as box, tempfile.TemporaryDirectory() as host:
        box.initial(task, work)
        tools = WorkerTools(box, task, cell, folder, deadline)
        trace = run_native(Path(host), brief, cell["model"], cell["effort"], tools.specs,
                           tools, require_budget, deadline - time.monotonic())
        save(folder / "worker.json", trace)
        save(folder / "tools.json", tools.events)
        patch = None
        if task.upstream:
            patch = box.patch()
        else:
            # Copy only the known names out of the untrusted container, never a submitted tar.
            for name in task.inputs:
                result = box.exec(f"test -f {name} && test ! -L {name} && cat {name}")
                if result.returncode:
                    (work / name).unlink()
                else:
                    (work / name).write_bytes(result.stdout)
    if task.upstream:
        (folder / "repair.diff").write_bytes(patch)
        passed, verdict = grade(task, work, patch, folder)
    else:
        check = grade_child(cell["family"], work)
        passed, verdict = check["passed"], check["verdict"]
    result = {**cell, "attempt_ids": trace["attempt_ids"] + tools.attempts,
              "receipts": trace["receipts"] + tools.receipts, "events": tools.events,
              "parent_id": trace["parent_id"], "child_id": trace["child_id"],
              "reconciled": trace["reconciled"], "completed": trace["completed"],
              "rescued": bool(trace.get("rescued", False)), "advice_usable": tools.usable,
              "accepted": passed, "verdict": verdict, "wall_seconds": time.monotonic() - started}
    return result
