"""Qualify six known development fixtures and inspect included Codex allowance."""

import argparse
import hashlib
import io
import json
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path
from itertools import permutations

from eval.luna85.score import ROOT

# The historical runner is a script collection with sibling imports.
sys.path.insert(0, str(ROOT / "eval"))
from codex_server import CodexServer
from eval.run import ADVISOR, dump, ensure_image, grade, run_arm, source_digest
from receipt_costs import estimate, fully_observed, requests
from suites import diagnostic_tasks


# These reference repairs are grader controls, exclusively for the six development tasks.
REFERENCES = {
    "expiry-boundary": """
entries = {'zero': ('z', 0), 'open': ('o', None), 'soon': ('s', 10)}
def operation(key, now):
    row = entries.get(key)
    if row and (row[1] is None or now < row[1]):
        return row[0]
""",
    "route-segment-boundary": """
def operation(path, rules):
    for prefix in sorted(rules, key=len, reverse=True):
        if path == prefix or path.startswith(prefix.rstrip('/') + '/'):
            return rules[prefix]
""",
    "overlapping-ranges": """
def operation(ranges):
    out = []
    for start, end in sorted(ranges):
        if start >= end:
            continue
        if out and start <= out[-1][1]:
            out[-1] = (out[-1][0], max(end, out[-1][1]))
        else:
            out.append((start, end))
    return out
""",
    "nested-config-copy": """
from copy import deepcopy
def operation(base, override):
    result = deepcopy(base)
    for key, value in override.items():
        if isinstance(result.get(key), dict) and isinstance(value, dict):
            result[key] = operation(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result
""",
    "event-replay-tombstone": """
def operation(events):
    latest = {}
    for key, seq, value in events:
        if key not in latest or seq >= latest[key][0]:
            latest[key] = (seq, value)
    return {key: value for key, (_, value) in latest.items() if value is not None}
""",
    "lru-read-touch": """
from collections import OrderedDict
def operation(operations, capacity):
    values = OrderedDict()
    results = []
    for action, key, *data in operations:
        if action == 'get':
            results.append(values.get(key))
            if key in values:
                values.move_to_end(key)
        else:
            values[key] = data[0]
            values.move_to_end(key)
            if len(values) > capacity:
                values.popitem(last=False)
    return results
""",
}


def archive(files):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w") as tar:
        for name, text in files.items():
            content = text.encode("utf-8")
            member = tarfile.TarInfo(name)
            member.size = len(content)
            tar.addfile(member, io.BytesIO(content))
    return data.getvalue()


def controls():
    tasks = {t.id.removeprefix("diagnostic-"): t for t in diagnostic_tasks()}
    results = {}
    with tempfile.TemporaryDirectory() as tmp:
        for name, reference in REFERENCES.items():
            task = tasks[name]
            ensure_image(task)
            grades = {}
            for condition, files in (("original", task.inputs), ("reference", {**task.inputs, "core.py": reference})):
                folder = Path(tmp) / name / condition
                folder.mkdir(parents=True)
                grades[condition], _ = grade(task, folder, archive(files), folder)
            results[name] = grades
    return {"live_requests": 0, "grades": results,
            "passed": all(v == {"original": False, "reference": True} for v in results.values())}


def allowance(response, now):
    data = (response.get("rateLimitsByLimitId") or {}).get("codex") or response.get("rateLimits") or {}
    windows = [data[key] for key in ("primary", "secondary") if data.get(key)]
    if not windows or any(type(w.get("usedPercent")) not in (int, float)
                          or not 0 <= w["usedPercent"] <= 100
                          or type(w.get("resetsAt")) is not int or w["resetsAt"] <= now for w in windows):
        return {"status": "unknown", "may_start": False}
    exhausted = [w for w in windows if w["usedPercent"] >= 100]
    if exhausted or data.get("rateLimitReachedType"):
        return {"status": "exhausted", "may_start": False,
                "reset_epoch": max((w["resetsAt"] for w in exhausted), default=None)}
    return {"status": "included_allowance_available", "may_start": True}


def check_subscription():
    with tempfile.TemporaryDirectory() as tmp, CodexServer(Path(tmp)) as server:
        server.subscription()
        return allowance(server.call("account/rateLimits/read"), time.time())


class QuotaHold(RuntimeError):
    pass


def require_included(server):
    state = allowance(server.call("account/rateLimits/read"), time.time())
    if not state["may_start"]:
        raise QuotaHold(json.dumps(state))


def collect(output):
    from study22 import freeze

    # Start with a read-only check. An exhausted plan can also have drawdown credits.
    state = check_subscription()
    if not state["may_start"]:
        raise QuotaHold(json.dumps(state))
    if (output / "advisor-21-frozen.py").exists():
        raise ValueError("Use a dedicated Luna development run directory")
    output.mkdir(parents=True, exist_ok=True)
    tasks = {t.id.removeprefix("diagnostic-"): t for t in diagnostic_tasks()}
    arms = ("luna_only", "spot_advisor_22", "astra_only")
    orders = list(permutations(arms))
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    code = source_digest()
    manifest = {"revision": revision, "runner_sha256": code, "stage": "development",
                "run_id": output.name, "development_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                "assignments": {name: list(order) for name, order in zip(REFERENCES, orders, strict=True)}}
    freeze(output / "manifest.json", json.dumps(manifest, sort_keys=True, indent=2).encode())
    freeze(output / "advisor-frozen.py", ADVISOR.read_bytes())
    for name, order in manifest["assignments"].items():
        task = tasks[name]
        ensure_image(task)
        for arm in order:
            folder = output / task.id / arm
            result = folder / "result.json"
            if result.is_file():
                row = json.loads(result.read_bytes())
            else:
                if folder.exists():
                    raise ValueError(f"Reconcile the interrupted assignment before retry: {folder}")
                row = run_arm(task, arm, folder, "pilot", 20261209, revision, code, subscription_guard=require_included)
                dump(result, row)
            if (row.get("reroutes") or not fully_observed(row)
                    or any(estimate(r) is None for r in requests(row))
                    or row["verdict"] in {"infrastructure_error", "incomplete_turn", "model_rerouted"}):
                raise ValueError(f"Check transport, grade and receipts before continuing: {result}")
    return {"stage": "development", "dispositions": 18, "points_awarded": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", choices=("controls", "quota", "collect"))
    parser.add_argument("--output", type=Path, help="Dedicated local run directory for development")
    args = parser.parse_args()
    if args.check == "collect":
        if not args.output:
            parser.error("collect requires --output")
        try:
            result = collect(args.output)
        except QuotaHold as exc:
            print(exc)
            return 2
        print(json.dumps(result, indent=2))
        return 0
    result = controls() if args.check == "controls" else check_subscription()
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("passed", result.get("may_start")) else 2


if __name__ == "__main__":
    raise SystemExit(main())
