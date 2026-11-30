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


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("initial", "final", "confirmation", "exhaustion", "control"):
        p.add_argument("--" + arg, type=Path, required=True)
    args = p.parse_args()
    final = read(args.final / "native.json")
    confirmation = read(args.confirmation / "native.json")
    assert len(final["rows"]) + len(final["errors"]) == 12
    assert len(confirmation["rows"]) == 12 and not confirmation["errors"]
    for path in (ADVISOR, GATE, INSTALL):
        digest = hashlib.sha256((ROOT / path).read_text(encoding="utf-8").encode()).hexdigest()
        assert confirmation["candidate"][path] == digest
    for error in final["errors"]:
        folder = args.final / (error["arm"] + "-" + error["case"])
        error["native_hooks"] = read(folder / "hook-events.json")
    save("native.json", final)
    save("native-retest.json", confirmation)
    save("native-initial.json", read(args.initial / "native.json"))
    save("exhaustion-control.json", read(args.exhaustion / "native.json"))
    save("human-control.json", read(args.control / "native.json"))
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
