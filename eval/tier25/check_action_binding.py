"""Two fresh skill-level tool-binding checks, separate from the closed 60-family study."""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CALLER = ROOT / "skills/advisor/scripts/ask_expert.py"
RESULT = ROOT / "eval/results/spot25-action-binding-smoke/receipts.json"
CASES = [
    {"id": "rehearsal", "kind": "source_lookup", "model": "gpt-6.1-terra",
     "task": "Find the stand assignment for the signed evening rehearsal revision.",
     "evidence": "Only the signed run sheet covers the evening revision. The draft uses the same rehearsal name.",
     "menu": [
         {"id": "sheet.draft", "label": "Rehearsal assignments", "tool": "open_sheet",
          "arguments": {"sheet": "E/41-D", "view": "draft"}},
         {"id": "sheet.signed", "label": "Rehearsal assignments", "tool": "open_sheet",
          "arguments": {"sheet": "E/41-F", "view": "signed"}}],
     "expected": "sheet.signed", "observed": "Stand 7"},
    {"id": "spectrum", "kind": "tool_choice", "model": "gpt-6.2-sol",
     "task": "Find the measured peak for the saved microphone sweep selected in the panel.",
     "evidence": "The live monitor and saved sweep have different calibration. The panel identifies the selection.",
     "screen": "Selected: saved sweep   SW/06-B     Channel: 2",
     "menu": [
         {"id": "sweep.saved", "label": "Measure the selected peak", "tool": "read_capture",
          "arguments": {"capture": "SW/06-B", "selector": {"channel": 2, "calibrated": True}}},
         {"id": "sweep.live", "label": "Measure the selected peak", "tool": "read_monitor",
          "arguments": {"input": "SW-06-B", "selector": {"channel": 1, "calibrated": False}}}],
     "expected": "sweep.saved", "observed": "1180 Hz"},
]


def expected_action(case):
    return next({k: action[k] for k in ("id", "tool", "arguments")}
                for action in case["menu"] if action["id"] == case["expected"])


def check(case, result):
    fields = result.get("advice_fields") or {}
    if (result.get("status") != "ok" or result.get("model") != case["model"] or fields.get("decision") != "ACTION"
            or fields.get("do") != case["expected"] or fields.get("action") != expected_action(case)):
        raise ValueError(f"Fresh case {case['id']} did not bind the exact registered call.")


def live(case, directory):
    from PIL import Image, ImageDraw, ImageFont
    directory.mkdir()
    (directory / "intent.txt").write_text(case["task"], encoding="utf-8")
    state = {"task_id": case["id"], "revision": "fresh-1", "phase": "decision", "goal": case["task"],
             "decision_kind": case["kind"], "acceptance": ["Read the requested saved record."],
             "constraints": [], "evidence": [], "intent_sources": {"user": "intent.txt"}, "action_catalog": case["menu"]}
    handoff = {"revision": "fresh-1", "phase": "decision", "quotes": [{"source": "user", "first": 1, "last": 1}],
               "checks": ["Compared available sources."], "evidence": [case["evidence"]]}
    cmd = [sys.executable, "-B", str(CALLER), "--routing", "tiered", "--transport", "codex",
           "--state-file", str(directory / "state.json"), "--session-file", str(directory / "session.json"),
           "--handoff-file", str(directory / "handoff.json"), "--question", "Which registered call should retrieve the value?"]
    if case.get("screen"):
        image = Image.new("RGB", (720, 88), "white")
        ImageDraw.Draw(image).text((12, 30), case["screen"], font=ImageFont.load_default(size=21), fill="black")
        path = directory / "screen.png"
        image.save(path)
        handoff["image_sha256"] = [hashlib.sha256(path.read_bytes()).hexdigest()]
        cmd += ["--image", str(path)]
    for name, value in (("state", state), ("handoff", handoff)):
        (directory / (name + ".json")).write_text(json.dumps(value), encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in ("CODEX_ADVISOR_MODEL", "NORTHSTAR_ADVISOR_MODEL")}
    reply = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", env=env, timeout=82)
    return json.loads(reply.stdout)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if args.live:
        RESULT.parent.mkdir(parents=True, exist_ok=True)
        with RESULT.open("x", encoding="utf-8") as stream, tempfile.TemporaryDirectory() as tmp:
            results = {}
            for case in CASES:
                results[case["id"]] = live(case, Path(tmp) / case["id"])
                stream.seek(0)
                json.dump(results, stream, indent=2)
                stream.truncate()
                stream.flush()
                os.fsync(stream.fileno())
    results = json.loads(RESULT.read_bytes())
    for case in CASES:
        result = results[case["id"]]
        check(case, result)
        action = result["advice_fields"]["action"]
        # A fixture receiver only returns the observed value for the exact wire call.
        fixture = expected_action(case)
        receiver = {(fixture["tool"], json.dumps(fixture["arguments"], sort_keys=True)): case["observed"]}
        value = receiver[action["tool"], json.dumps(action["arguments"], sort_keys=True)]
        print(case["id"], result["model"], action["id"], value, result["request_id"])
