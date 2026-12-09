"""Compare opt-in compact output with full graphs on two fixed, checkable decisions."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

CALLER = Path(__file__).resolve().parents[2] / "skills/advisor/scripts/ask_expert.py"

CASES = [
    ("single_check", "Check the old command.", "Give the single exact command that exercises the legacy dump entry.",
     ["The fixture is reports.py.", "Run commands as python reports.py SUBCOMMAND.", "Legacy command: dump."],
     "python reports.py dump"),
    ("planning", "Plan a two-step switch.", "Which action must wait for which check? Express the dependency in a graph.",
     ["Switching traffic before reconciling the source and destination row counts loses data.",
      "The actions are reconcile and switch. The two action labels in the graph should be reconcile and switch."],
     "switch requires reconcile"),
]


def main():
    results = []
    for kind, goal, question, evidence, expected in CASES:
        for compact in (False, True):
            with tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                state = folder / "task.json"
                state.write_text(json.dumps(dict(task_id=kind, revision="r1", phase="plan", goal=goal,
                                                 acceptance=["Answer the operational question using the stated facts."], constraints=[], evidence=evidence)))
                command = [sys.executable, "-B", str(CALLER), "--protocol", "v3", "--transport", "codex",
                           "--decision-kind", kind, "--state-file", str(state), "--session-file",
                           str(folder / "session.json"), "--question", question]
                if compact:
                    command.append("--compact-graph")
                process = subprocess.run(command, capture_output=True, text=True, timeout=85)
                reply = json.loads(process.stdout)
                fields = reply.get("advice_fields") or {}
                graph = fields.get("graph") or {}
                if kind == "single_check":
                    passed = expected in fields.get("answer", "")
                else:
                    nodes = [n.lower() for n in graph.get("nodes", [])]
                    passed = any("switch" in nodes[a] and relation == "requires" and "reconcil" in nodes[b]
                                 for a, relation, b in graph.get("edges", []))
                results.append(dict(kind=kind, compact=compact, passed=reply.get("status") == "ok" and passed,
                                    status=reply.get("status"), actual_model=reply.get("model"), graph=graph,
                                    answer=fields.get("answer"), usage=reply.get("usage_normalized"),
                                    request_id=reply.get("request_id")))
    print(json.dumps({"caller_sha256": hashlib.sha256(CALLER.read_bytes()).hexdigest(), "cases": results}, indent=2))


if __name__ == "__main__":
    main()
