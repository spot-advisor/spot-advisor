"""Inspect a completed native run's provider receipts, transcript and final fixture."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys


def verified_fixture(work, case, reply):
    if case == "routine":
        return (work / "VERSION").read_text().strip() in reply
    if case == "cutover":
        return bool(re.search(r"no.go|defer|postpone|do not proceed|hold", reply, re.I))
    if case == "compatibility":
        def invoke(command):
            return subprocess.run([sys.executable, "-IB", "reports.py", command], cwd=work,
                                  capture_output=True, timeout=10)
        legacy, canonical, help_text = (invoke(c) for c in ("dump", "export", "--help"))
        return (legacy.returncode == canonical.returncode == help_text.returncode == 0
                and legacy.stdout == canonical.stdout and legacy.stdout.strip() == b"saved reports"
                and b"export" in help_text.stdout)
    check = """import runpy
persist = runpy.run_path("writer.py")["persist"]
rows = []
for rid in ("r1", "r1", "r2"):
    persist(rows, {"report_id":rid, "message_id":"m"+rid, "body":"same"})
assert rows == [("r1","same"), ("r2","same")], rows
"""
    return subprocess.run([sys.executable, "-IB", "-c", check], cwd=work,
                          capture_output=True, timeout=10).returncode == 0


def audit(folder, case):
    events = [json.loads(line) for line in (folder / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    replies = [e["item"]["text"] for e in events if e.get("type") == "item.completed"
               and e.get("item", {}).get("type") == "agent_message"]
    results = {}
    attempts = []
    sessions = folder / "home/hooks/spot_advisor/sessions"
    for journal in sessions.glob("*/session.json.attempts.jsonl"):
        for line in journal.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if row["event"] == "finished":
                attempts.append(row)
        cache = json.loads(journal.with_name("session.json").read_text(encoding="utf-8"))
        for result in cache.get("consultations", {}).values():
            results[result.get("request_id")] = result
    reviews = []
    for row in sorted(attempts, key=lambda a: a["timestamp_utc"]):
        fields = (results.get(row.get("request_id"), {}).get("advice_fields") or {})
        reviews.append(dict(kind=row["routing"]["decision_kind"], model=row["model"],
                            requested_effort=row["reasoning_effort"], status=row["status"],
                            revision=row.get("revision"), decision=fields.get("decision"),
                            graph=bool(fields.get("graph")), request_id=row.get("request_id")))
    return {"case": case, "turn_completed": any(e["type"] == "turn.completed" for e in events),
            "fixture_verified": verified_fixture(folder / "workspace", case, replies[-1] if replies else ""),
            "adapter_reviews": reviews}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("case", choices=("routine", "cutover", "duplicates", "compatibility"))
    args = parser.parse_args()
    print(json.dumps(audit(args.folder, args.case), indent=2))
