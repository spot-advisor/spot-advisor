"""Export sanitized observations and source identities from completed disposable host runs."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from run import ADVISOR, BASE, GATE, INSTALL, REPORT, ROOT


def read(path):
    value = json.loads(path.read_bytes())
    def redact(v):
        if isinstance(v, list):
            return [redact(item) for item in v]
        if isinstance(v, dict):
            return {k: redact(item) for k, item in v.items()}
        if isinstance(v, str):
            return re.sub(r"(?:[A-Z]:[/\\]|/)[^'\n]*?[/\\]review_gate\.py", "<installed-review-gate>", v)
        return v
    return redact(value)


def save(name, value):
    (REPORT / name).write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def host_run(folder):
    data = read(folder / "native.json")
    for row in data["rows"]:
        adapter = folder / (row["arm"] + "-" + row["case"]) / "home/hooks/spot_advisor"
        row["installed_hook_sha256_lf"] = hashlib.sha256((adapter / "review_gate.py").read_text(encoding="utf-8").encode()).hexdigest()
        # Stock TUI replays can append other turns in these disposable homes.
        ids = {a["consultation_id"] for a in row["receipts"]}
        digests = {a["script_sha256_lf"] for journal in adapter.glob("sessions/*/*.attempts.jsonl")
                   for line in journal.read_text(encoding="utf-8").splitlines() if (a := json.loads(line)).get("consultation_id") in ids}
        row["observed_caller_sha256_lf"] = sorted(digests)
    return data


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("initial", "final", "confirmation", "exhaustion", "control", "offline"):
        p.add_argument("--" + arg, type=Path, required=True)
    args = p.parse_args()
    final = host_run(args.final)
    confirmation = host_run(args.confirmation)
    assert len(final["rows"]) + len(final["errors"]) == 12
    assert len(confirmation["rows"]) == 12 and not confirmation["errors"]
    for path in (ADVISOR, GATE, INSTALL):
        digest = hashlib.sha256((ROOT / path).read_text(encoding="utf-8").encode()).hexdigest()
        assert confirmation["candidate"][path] == digest
        assert read(args.offline / "inputs.json")["candidate"][path] == digest
    save("offline.json", read(args.offline / "offline.json"))
    for error in final["errors"]:
        folder = args.final / (error["arm"] + "-" + error["case"])
        error["native_hooks"] = read(folder / "hook-events.json")
    save("native.json", final)
    save("native-retest.json", confirmation)
    save("native-initial.json", host_run(args.initial))
    save("exhaustion-control.json", host_run(args.exhaustion))
    save("human-control.json", host_run(args.control))
    tui = read(args.confirmation / "tui.json")
    assert len(tui) == 12 and all(row["complete"] and not row["error"] for row in tui)
    save("stock-terminal.json", tui)
    totals = []
    for folder in (args.initial, args.final):
        with sqlite3.connect(folder / "reservations.sqlite") as db:
            totals.append(dict(db.execute("SELECT mode, count(*) FROM reservations GROUP BY mode")))
    save("manifest.json", {"baseline": BASE, "product_sha256_lf": confirmation["candidate"],
                           "case_file_sha256_lf": hashlib.sha256((ROOT / "eval/balanced25/cases.json").read_text().encode()).hexdigest(),
                           "native_provider_reservations": totals, "native_budget": 12,
                           "executor": "local deterministic Responses SSE fixture",
                           "live_advisor": "authenticated Codex subscription for the lookup, follow-up and release",
                           "fault_provider": "local fixture gateway", "platform": "Windows"})
