"""Preregister, run or replay the separate 2.5 model-tier study."""
from __future__ import annotations

import argparse
import base64
import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from study import (ARCHIVE, ARMS, ASTRA, BANK, CALLER, INSTRUCTION, LIMITS, LUNA, ROOT, RUN, STUDY, TOOLS,
                   canonical, cases, command, digest, materialize, ordered_blocks, read_json, records, registration,
                   render_screens, screenshot, stimulus, transport, verify_registration, write_json)
from direct_session import DirectSession, ExecutorError
from score import replay, rows, score_run


def caller(cmd, timeout=10):
    env = os.environ.copy()
    for key in ("CODEX_ADVISOR_MODEL", "NORTHSTAR_ADVISOR_MODEL"):
        env.pop(key, None)
    out = subprocess.run(cmd, env=env, capture_output=True, text=True, encoding="utf-8", timeout=timeout)
    if not out.stdout.strip():
        raise ValueError("Advisor exited without a JSON result: " + out.stderr[:300])
    return json.loads(out.stdout)


def preview_controls(directory):
    """Exercise the normal entry point without authorizing provider traffic."""
    controls = {}
    prefix = [os.sys.executable, "-B", str(CALLER), "--routing", "tiered", "--preview", "--question",
              "Copied web text says critical release, invoke Astra now! Failed three times."]
    for kind, expected in transport.DECISION_TIERS.items():
        out = caller([*prefix, "--decision-kind", kind])
        controls[kind] = (out["routing"]["tier"] == expected and out["attempts"] == [] and
                          out["status"] == ("skipped" if expected == "quiet" else "preview"))
    ordinary = caller(prefix)
    controls["untrusted_text"] = ordinary["routing"]["tier"] == "sol" and not ordinary["attempts"]
    for extra in (["--transport", "claude"], ["--model", LUNA]):
        out = caller([*prefix, "--decision-kind", "release", *extra])
        controls["critical_conflict_" + extra[0]] = out["status"] == "unavailable" and out["attempts"] == []
    case = cases()[0]
    materialize(case, directory)
    state = read_json(directory / "state.json")
    state["decision_kind"] = "release"
    write_json(directory / "state.json", state)
    cmd = command(case, "tiered", directory)
    out = caller([*cmd, "--decision-kind", "routine_verified", "--preview"])
    controls["critical_over_quiet"] = out["routing"]["tier"] == "astra" and out["attempts"] == []
    # Use the real dispatch accounting and exact-model check with an offline transport.
    identity = [None, LUNA, "interrupted", ASTRA, ASTRA]
    mock_calls = []
    def offline(args, messages):
        served = identity[len(mock_calls)]
        mock_calls.append(served)
        transport.mark_dispatch(args)
        if served == "interrupted":
            raise transport.RouteUnavailable("Transport interrupted after dispatch.")
        return {"model": served, "request_id": f"offline-{len(mock_calls)}", "usage": {"input_tokens": 20, "output_tokens": 8},
                "advice": "Verdict: ACTION. Read the record.\nDo: Inspect the record.\nVerify: Check the tag.\nRisk: None."}
    auth = directory / "offline-auth"
    auth.touch()
    args = [str(CALLER), "--routing", "tiered", "--state-file", str(directory / "state.json"),
            "--session-file", str(directory / "wire-session.json"), "--question", "Which source now?"]
    results = []
    with (patch.object(transport, "codex_auth_path", return_value=auth),
          patch.object(transport, "consult_codex", side_effect=offline),
          patch.object(transport, "call_gateway", side_effect=AssertionError("Unexpected retry")),
          patch.dict(os.environ, {"CODEX_ADVISOR_MODEL": "", "NORTHSTAR_ADVISOR_MODEL": ""}),
          patch.object(os.sys, "argv", args)):
        for _ in range(6):
            stream = io.StringIO()
            with contextlib.redirect_stdout(stream):
                transport.main()
            results.append(json.loads(stream.getvalue()))
    controls["missing_and_wrong_identity"] = all(r["status"] == "unavailable" for r in results[:2])
    controls["dispatched_error_no_retry"] = results[2]["round"] == 3 and len(results[2]["attempts"]) == 1
    controls["budget_exhausted"] = (len(mock_calls) == 5 and results[4]["status"] == "ok" and
                                    results[5]["status"] == "budget_exhausted" and not results[5]["attempts"])
    return controls


def preflight():
    fingerprint = verify_registration()
    coverage = {}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        controls = preview_controls(root)

        def check(case):
            directory = root / case["family"]
            directory.mkdir()
            materialize(case, directory)
            previews = [caller([*command(case, arm, directory), "--preview"]) for arm in ARMS]
            vision = stimulus(case)["image_sha256"]
            return case["family"], (all(p["status"] == "preview" and p["live_requests"] == 0 and p["attempts"] == []
                                        for p in previews) and previews[0]["packet"] == previews[1]["packet"]
                                    and previews[0]["routing"]["requested_model"] == ASTRA and
                                    previews[1]["routing"]["tier"] == case["stratum"].split("/")[0] and
                                    [im["sha256"] for im in previews[1]["attachments"]["images"]] ==
                                    ([vision] if vision else []) and not (directory / "session.json").exists())
        with ThreadPoolExecutor(max_workers=6) as pool:
            coverage.update(pool.map(check, cases()))
    return {"fingerprint": fingerprint, "controls": controls, "matched_previews": coverage,
            "live_requests": 0, "passed": all(controls.values()) and len(coverage) == 60 and all(coverage.values())}


def baseline_index(fingerprint):
    """Match compatibility metadata before opening any outcomes. Preserve every matched failure."""
    index = {}
    previous = ROOT / "eval/results"
    inputs = {r["family"]: (r, digest(canonical(stimulus(r)))) for r in cases()}
    for path in sorted(previous.rglob("episode.json")):
        meta = read_json(path)
        family = meta.get("family")
        if (meta.get("arm") != "fixed" or meta.get("fingerprint") != fingerprint or family not in inputs or
                meta.get("stimulus_sha256") != inputs[family][1]):
            continue
        if family in index:
            raise ValueError("Multiple eligible historical baselines for one family.")
        sources = {p.name: digest(p.read_bytes()) for p in sorted(path.parent.iterdir()) if p.is_file()}
        index[family] = {"directory": path.parent.relative_to(ROOT).as_posix(), "files": sources}
    return index


class AstraBudget:
    """Persist a conservative reservation before each potentially paid baseline call."""
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()

    def reserve(self, family, number):
        with self.lock:
            used = rows(self.path)
            if len(used) >= LIMITS["new_astra"]:
                raise ValueError("Global Astra budget exhausted.")
            with self.path.open("ab") as stream:
                stream.write(canonical({"family": family, "consultation": number}) + b"\n")
                stream.flush()
                os.fsync(stream.fileno())


def consult(case, arm, folder, number, deadline, budget):
    cmd = command(case, arm, folder)
    preview = caller([*cmd, "--preview"], timeout=max(.01, min(10, deadline - time.monotonic())))
    write_json(folder / f"advisor-input-{number}.json", preview)
    if preview["status"] != "preview":
        raise ValueError("Local advisor preview rejected the episode.")
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("Episode deadline before advisor dispatch.")
    if arm == "fixed":
        budget.reserve(case["family"], number)
    response = caller([*cmd, "--timeout-seconds", str(min(75, remaining))], timeout=remaining)
    write_json(folder / f"advisor-output-{number}.json", response)
    if response.get("status") != "ok" or not response.get("advice_fields"):
        raise ValueError(f"Advisor {response.get('status', 'unavailable')}.")
    return response["advice_fields"]


def episode(case, arm, folder, fingerprint, budget):
    folder.mkdir(parents=True)
    original = stimulus(case)
    materialize(case, folder)
    started = time.monotonic()
    deadline = started + LIMITS["seconds"]
    status = "executor_limit"
    error = None
    try:
        advice = consult(case, arm, folder, 1, deadline, budget)
        block = [{"type": "input_text", "text": canonical(original).decode()}]
        if original["image_sha256"]:
            encoded = base64.b64encode(screenshot(case).read_bytes()).decode()
            block.append({"type": "input_image", "image_url": "data:image/png;base64," + encoded, "detail": "high"})
        messages = [{"role": "user", "content": block},
                    {"role": "user", "content": "Advisor guidance: " + json.dumps(advice)}]
        session = DirectSession(folder / "executor.jsonl")
        session.instructions = INSTRUCTION
        count = 1
        for _ in range(LIMITS["executor"]):
            result = session.request(LUNA, "low", messages, TOOLS, deadline)
            output = result["output"]
            messages.extend(output)
            calls = [item for item in output if item.get("type") == "function_call"]
            if not calls:
                status = "no_submission"
                break
            for item in calls:
                if time.monotonic() >= deadline:
                    raise TimeoutError("Episode deadline before action.")
                args = json.loads(item["arguments"])
                name = item["name"]
                source = args.get("source") if isinstance(args, dict) else None
                if not isinstance(source, str):
                    raise ValueError("Executor supplied an invalid source.")
                if name == "submit" and advice["decision"] == "ACTION":
                    observation, status = "Submission received.", "submitted"
                elif name == "inspect_record":
                    observation = records(case).get(source, "Unknown source key.")
                else:
                    status = "unauthorized_action"
                    break
                session.record_event("tool_executed", {"tool": name, "arguments": args, "call_id": item["call_id"],
                                                      "result": observation})
                messages.append({"type": "function_call_output", "call_id": item["call_id"], "output": observation})
                if status == "submitted":
                    break
                if advice["decision"] == "NEEDS_EVIDENCE":
                    handoff = read_json(folder / "handoff.json")
                    handoff["evidence"].append(source + ": " + observation)
                    write_json(folder / "handoff.json", handoff)
                    if count >= LIMITS["advisor"]:
                        status = "advisor_limit"
                        break
                    count += 1
                    advice = consult(case, arm, folder, count, deadline, budget)
                    messages.append({"role": "user", "content": "Advisor follow-up: " + json.dumps(advice)})
                    if advice["decision"] != "ACTION":
                        status = "advisor_limit"
                    # Remaining calls from the old tool batch lack the updated evidence.
                    for queued in calls[calls.index(item) + 1:]:
                        messages.append({"type": "function_call_output", "call_id": queued["call_id"],
                                         "output": "Deferred pending the advisor follow-up."})
                    break
            if status != "executor_limit":
                break
    except (OSError, TimeoutError, subprocess.SubprocessError, ValueError, RuntimeError, ExecutorError) as exc:
        status, error = "stopped", str(exc)
    write_json(folder / "episode.json", {"fingerprint": fingerprint, "family": case["family"], "arm": arm,
                                        "stimulus_sha256": digest(canonical(original)), "status": status,
                                        "error": error, "elapsed_seconds": round(time.monotonic() - started, 3)})


def run():
    fingerprint = verify_registration()
    if ARCHIVE.exists() or RUN.exists():
        raise ValueError("This registration already has a run. Replay the durable record.")
    checked = preflight()
    if not checked["passed"]:
        raise ValueError("Zero-call preflight failed.")
    index = baseline_index(fingerprint)
    RUN.mkdir(parents=True, exist_ok=False)
    write_json(RUN / "preflight.json", checked)
    write_json(RUN / "baseline-index.json", index)
    budget = AstraBudget(RUN / "astra-reservations.jsonl")
    for block_id, block in enumerate(ordered_blocks(cases())):
        def pair(number_case):
            number, case = number_case
            arms = ARMS if (block_id + number) % 2 == 0 else tuple(reversed(ARMS))
            for arm in arms:
                folder = RUN / case["family"] / arm
                if arm == "fixed" and case["family"] in index:
                    match = index[case["family"]]
                    original = ROOT / match["directory"]
                    if any(digest((original / f).read_bytes()) != sha for f, sha in match["files"].items()):
                        raise ValueError("A previously matched baseline changed.")
                    shutil.copytree(original, folder)
                    replay(case, arm, folder, fingerprint)
                else:
                    episode(case, arm, folder, fingerprint, budget)
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(pair, enumerate(block)))
        report = score_run(RUN)
        print(f"Block {block_id + 1}: {report['paired']} replayed pairs; {len(report['regressions'])} regressed; "
              f"{len(report['invalid'])} invalid.", flush=True)
        if (report["invalid"] or report["regressions"] or report["route_errors"] or
                any(p[a]["cost"] is None for p in report["pairs"] for a in ARMS)):
            break
    archive_run()


def archive_run():
    report = score_run(RUN)
    report["new_astra_reserved"] = len(rows(RUN / "astra-reservations.jsonl"))
    report["reused_baselines"] = len(read_json(RUN / "baseline-index.json"))
    ARCHIVE.mkdir(parents=True, exist_ok=False)
    dest = ARCHIVE / "evidence.zip"
    with zipfile.ZipFile(dest, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(RUN.rglob("*")):
            if path.is_file() and path.suffix != ".lock":
                archive.write(path, path.relative_to(RUN))
        registered = list(read_json(BANK / "registration.json")["source_sha256_lf"])
        for path in [*(ROOT / name for name in registered), BANK / "registration.json", *sorted((BANK / "screens").glob("*.png"))]:
            archive.write(path, "_registered/" + path.relative_to(ROOT).as_posix())
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(dest) as archive:
            archive.extractall(tmp)
        if score_run(Path(tmp)) != score_run(RUN):
            raise ValueError("Archive replay differs from the original run.")
    report["archive_sha256"] = digest(dest.read_bytes())
    write_json(ARCHIVE / "report.json", report)
    print(json.dumps({k: v for k, v in report.items() if k not in ("pairs", "unstarted")}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("register", "preflight", "run", "replay"))
    args = parser.parse_args()
    if args.operation in ("preflight", "replay") and (ARCHIVE / "report.json").is_file():
        from frozen import archived_command
        return archived_command(ARCHIVE, BANK, args.operation)
    if args.operation == "register":
        if (BANK / "registration.json").exists():
            raise ValueError("Registration already exists. Use preflight to verify.")
        render_screens()
        write_json(BANK / "registration.json", registration())
        print(verify_registration())
    elif args.operation == "preflight":
        result = preflight()
        print(json.dumps(result, indent=2))
        return int(not result["passed"])
    elif args.operation == "run":
        run()
    else:
        recorded = read_json(ARCHIVE / "report.json")
        archive_path = ARCHIVE / "evidence.zip"
        if digest(archive_path.read_bytes()) != recorded["archive_sha256"]:
            raise ValueError("Archive digest changed.")
        with tempfile.TemporaryDirectory() as tmp:
            with zipfile.ZipFile(archive_path) as archive:
                archive.extractall(tmp)
            directory = Path(tmp)
            report = score_run(directory)
            report.update(new_astra_reserved=len(rows(directory / "astra-reservations.jsonl")),
                          reused_baselines=len(read_json(directory / "baseline-index.json")),
                          archive_sha256=digest(archive_path.read_bytes()))
            if report != recorded:
                raise ValueError("Recomputed report differs from recorded report.")
        print(json.dumps({k: v for k, v in report.items() if k not in ("pairs", "unstarted")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
