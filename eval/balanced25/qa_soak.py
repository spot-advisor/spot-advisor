"""Run the zero-paid-dispatch issue #13 release soak locally."""

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

from native import cli_command
from qa_cases import CASES, ROOT, run_case
from qa_native import NATIVE_CASES, native_case
from run import ADVISOR, GATE, INSTALL


TOTAL_SECONDS = 20 * 60
EPISODE_SECONDS = 45
SCRIPT = Path(__file__).resolve()
SOURCES = (ADVISOR, GATE, INSTALL, "eval/codex_server.py", "eval/balanced25/native.py",
           "eval/balanced25/run.py", "eval/balanced25/qa_cases.py", "eval/balanced25/qa_native.py",
           "eval/balanced25/qa_soak.py")


def source_hashes():
    return {path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest() for path in SOURCES}


def worker(kind, case):
    scratch = None
    try:
        with tempfile.TemporaryDirectory(prefix="advisor-qa-soak-") as scratch:
            runner = native_case if kind == "native" else run_case
            report = runner(Path(scratch) / "fixture", case)
        return {"status": "passed", **report}
    except Exception as exc:
        if isinstance(exc, (subprocess.TimeoutExpired, TimeoutError)):
            failure = "timeout"
        elif isinstance(exc, AssertionError):
            failure = "case_behavior"
        elif isinstance(exc, (json.JSONDecodeError, subprocess.CalledProcessError)):
            failure = "adapter"
        else:
            failure = "harness"
        hint = str(exc)
        for path, replacement in ((str(ROOT), "<repo>"), (scratch, "<fixture>")):
            if path:
                for spelling in (path, path.replace("\\", "\\\\"), Path(path).as_posix()):
                    hint = hint.replace(spelling, replacement)
        if "auth" in hint.lower() and failure in ("adapter", "harness"):
            failure = "route_or_auth"
        return {"status": "failed", "failure": failure, "detail": f"{type(exc).__name__}: {hint[:320]}"}


def run_bounded(kind, case, deadline):
    t0 = time.monotonic()
    remaining = deadline - t0
    if remaining <= 0:
        return {"status": "failed", "failure": "timeout", "detail": "Overall deadline reached."}
    args = [sys.executable, "-B", "-X", "utf8", str(SCRIPT), "--episode", kind, "--case", case]
    group = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    with subprocess.Popen(args, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          encoding="utf-8", **group) as proc:
        try:
            stdout, _ = proc.communicate(timeout=min(remaining, EPISODE_SECONDS))
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                try:
                    subprocess.run(["taskkill.exe", "/PID", str(proc.pid), "/T", "/F"],
                                   capture_output=True, timeout=4)
                except (OSError, subprocess.TimeoutExpired):
                    pass
                if proc.poll() is None:
                    proc.kill()
            else:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            proc.wait(timeout=4)
            return {"status": "failed", "failure": "timeout", "detail": "Episode exceeded its deadline."}
    try:
        row = json.loads(stdout) if proc.returncode == 0 else {}
    except ValueError:
        row = {}
    if row.get("status") not in ("passed", "failed"):
        row = {"status": "failed", "failure": "harness", "detail": f"Invalid worker result (exit {proc.returncode})."}
    return {**row, "elapsed_seconds": round(time.monotonic() - t0, 3)}


def soak(out, smoke_only):
    out = out.resolve()
    if not out.is_relative_to((ROOT / "eval/runs").resolve()):
        raise ValueError("Keep soak output under eval/runs/.")
    out.mkdir(parents=True, exist_ok=False)
    t0 = time.monotonic()
    phases = [("smoke", "native", "repeat-resume")]
    if not smoke_only:
        phases.extend(("soak", "installed", case) for _ in range(10) for case in CASES)
        phases.extend(("soak", "native", case) for _ in range(3) for case in NATIVE_CASES)
    summary = {
        "status": "incomplete", "fixture_mode": "loopback-only scripted executor and Advisor",
        "codex": subprocess.check_output([*cli_command(), "--version"], text=True, timeout=8).strip(),
        "python": sys.version.split()[0], "platform": sys.platform,
        "git_head": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, timeout=8).strip(),
        "sources": source_hashes(),
        "planned": len(phases), "episode_timeout_seconds": EPISODE_SECONDS,
        "total_timeout_seconds": TOTAL_SECONDS, "concurrency": 1,
    }
    target = out / "summary.json"

    def save():
        target.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    save()
    counts = Counter()
    dispatches = 0
    with (out / "events.jsonl").open("x", encoding="utf-8") as events:
        for number, (phase, kind, case) in enumerate(phases, 1):
            row = run_bounded(kind, case, t0 + TOTAL_SECONDS)
            record = {"episode": number, "phase": phase, "kind": kind, "case": case, **row}
            events.write(json.dumps(record) + "\n")
            events.flush()
            counts[f"{phase}_{kind}_{row['status']}"] += 1
            dispatches += row.get("fixture_dispatches", 0)
            print(f"{number}/{len(phases)} {phase} {kind} {case}: {row['status']}"
                  + (f" ({row['failure']}: {row['detail']})" if row["status"] == "failed" else ""), flush=True)
            summary.update(completed=number, counts=dict(counts), fixture_dispatches=dispatches,
                           elapsed_seconds=round(time.monotonic() - t0, 3))
            if row["status"] == "failed":
                summary["status"] = "failed"
                save()
                return 1
            save()
    unchanged = source_hashes() == summary["sources"]
    within_deadline = time.monotonic() - t0 <= TOTAL_SECONDS
    summary["status"] = "passed" if unchanged and within_deadline else "failed"
    if not unchanged:
        summary["failure"] = "source_changed"
    elif not within_deadline:
        summary["failure"] = "timeout"
    save()
    return 0 if summary["status"] == "passed" else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--episode", choices=("native", "installed"), help=argparse.SUPPRESS)
    parser.add_argument("--case", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.episode:
        print(json.dumps(worker(args.episode, args.case)))
    elif args.out:
        sys.exit(soak(args.out, args.smoke))
    else:
        parser.error("--out is required")
