"""Prepare, qualify, collect and replay a bounded native subagent comparison."""

import argparse
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

from eval.luna85 import charges, child_cases, exposure, offline, paired, protocol, runtime
from eval.luna85.episode import preview_expiry, run_cell
from eval.luna85.protocol import (ASTRA, CHILD, LIMITS, LUNA, ROOT, check_approval, code_hashes,
                                  load, preflight, require_budget, revision, save, schedule, sha, summarize)
from eval.luna85.roster import verify_source
from eval.run import ensure_image, grade
from eval.suites import load_swe_instances


def tasks_for(split, private, source):
    if split == "pilot":
        return child_cases.CASES.copy()
    verify_source(source)
    targets = {r["blind_family"]: r["task_id"] for r in private["assignments"] if r["split"] == split}
    return dict(zip(targets, load_swe_instances(source, list(targets.values())), strict=True))


def image_id(task):
    ensure_image(task)
    return subprocess.check_output(["docker", "image", "inspect", "--format", "{{.Id}}", task.image],
                                   text=True).strip()


def real_controls(tasks):
    """Read the reference patch from the pinned Git tree, never the participant workspace."""
    rows = {}
    for family, task in tasks.items():
        image = image_id(task)
        gold = subprocess.check_output(["git", "-C", str(task.upstream), "show", "HEAD:./solution/gold_patch.diff"])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            yes = grade(task, root, gold, root)
            no = grade(task, root, b"", root)
        if yes != (True, "passed") or no != (False, "verifier_failed"):
            raise ValueError(f"Reference or empty patch did not qualify for {family}")
        rows[family] = {"image": image, "reference": True, "empty": False}
    return {"passed": True, "records": rows, "live_requests": 0}


def require_history(review, roster_digest):
    """Bind the private review to the observed corpus. Never infer freshness from absent receipts."""
    audit = review.get("exposure") or {}
    history = audit.get("private_history") or {}
    titles = audit.get("title_inventory") or {}
    if (audit.get("private_roster_sha256") != roster_digest or audit.get("checked_families") != 156
            or audit.get("rules_sha256") != exposure.rules_digest()
            or audit.get("workload_collisions") != {} or history.get("gaps") != {}
            or not history.get("corpus_sha256") or not history.get("unique_task_count")
            or not audit.get("public_count") or audit.get("source_revision") != exposure.roster.SOURCE_REVISION):
        raise ValueError("Missing, changed or overlapping exposure audit")
    if audit.get("status") != "no_overlap_in_observed_history" or titles.get("possible_exposure_unresolved") is not False:
        raise ValueError("Unresolved exposure. Retain the existing locked study and resolve provenance separately.")


def qualify_next(split, roster, prerequisite):
    """Bind an independently retained review and the previous scored cohort to this freeze."""
    if split == "pilot":
        if roster or prerequisite:
            raise ValueError("No private roster or previous cohort belongs in pilot")
        return None
    if not roster or not prerequisite:
        raise ValueError("A reviewed private roster and preceding cohort are required")
    previous = load(prerequisite)
    if (previous["roster_sha256"] != sha(roster) or previous.get("eligibility_reviewed") is not True
            or previous.get("family_reviewed") is not True or previous.get("labels_reviewed") is not True):
        raise ValueError("Missing roster review or changed roster")
    require_history(previous, sha(roster))
    prior = Path(previous["run"]).resolve()
    if prior.parent != (ROOT / "eval/runs").resolve():
        raise ValueError("Invalid prior run")
    earlier = report(prior, previous["freeze_sha256"])
    expected = "pilot" if split == "development" else "development"
    if earlier["split"] != expected or not earlier["reconciled"] or any(
            arm["rescued"] for arm in earlier["totals"].values()):
        raise ValueError("Previous stage incomplete or assisted by rescue")
    if split == "final":
        if load(prior / "manifest.json")["roster_sha256"] != sha(roster):
            raise ValueError("Development did not use this roster")
        costs = earlier["totals"]
        b, c = costs["spot_advisor"], costs["astra_only"]
        if (not c["timely"] or b["timely"] <= costs["luna_only"]["timely"]
                or b["usd_per_timely"] >= c["usd_per_timely"] or b["final"] < costs["luna_only"]["final"]
                or previous.get("candidate_reviewed") is not True):
            raise ValueError("Development did not qualify a candidate")
    return {"review_sha256": sha(prerequisite), "previous_freeze": previous["freeze_sha256"],
            "previous_split": expected, "previous_totals": earlier["totals"]}


def freeze(run, split, checker, roster=None, source=None, attempt=1, prerequisite=None, runtime_pin=None):
    from eval.luna85 import integrity
    if attempt < 1 or run.exists() or run.resolve().parent != (ROOT / "eval/runs").resolve():
        raise ValueError("Use a fresh eval/runs/<run-id> and a positive attempt number")
    qualified = qualify_next(split, roster, prerequisite)
    if split != "pilot" and not source:
        raise ValueError("Need a pinned source for SWE tasks")
    private = load(roster) if roster else None
    cells = schedule(split, private)
    startup = runtime.check(runtime_pin) if runtime_pin else None
    if startup and not startup["empty_parent_verified"]:
        raise ValueError("Native parent or required model efforts unavailable")
    tasks = tasks_for(split, private, source)
    run.mkdir(parents=True)
    save(run / "schedule.json", cells)
    if split == "pilot":
        save(run / "legacy-replay.json", offline.replay())
        controls = child_cases.controls()
        controls["caller"] = preview_expiry()
        controls["images"] = {f: image_id(t) for f, t in tasks.items()}
    else:
        controls = real_controls(tasks)
    if not controls["passed"]:
        raise ValueError("Grader or prefix controls failed")
    controls["runtime"] = startup
    save(run / "controls.json", controls)
    meta = {"prior_evidence": qualified, "checker_sha256": sha(checker),
            "revision": revision(), "source": code_hashes(), "split": split, "run_id": run.name,
            "runtime_pin_sha256": startup["runtime_pin_sha256"] if startup else None,
            "scheduled_ids": [c["id"] for c in cells], "max_assignments": LIMITS[split],
            "confirmation_index": attempt, "max_advice": 1, "additional_usd_cap": 0,
            "roster_sha256": sha(roster) if roster else None,
            "settings": {"parent": [LUNA, "high"], "child": CHILD, "advisor": [ASTRA, "low"],
                         "transport": "codex", "fast": False, "timely": 900, "deadline": 1800,
                         "tool_limit": 100, "service_tier": "default", "model_fallback": False},
            "families": {c["family"]: c["stratum"] for c in cells},
            "scorecard_families": list(dict.fromkeys(c["family"] for c in cells if c["scorecard"]))}
    save(run / "manifest.json", meta)
    packets = integrity.build(run)
    integrity.verify(run, packets, checker)
    save(run / "freeze.json", {"inputs": {name: sha(run / name) for name in
                                         ("controls.json", "manifest.json", "schedule.json")},
                               "packets": packets})
    return {"status": "prepared", "split": split, "assignments": len(cells), "study_dispatches": 0,
            "freeze_sha256": sha(run / "freeze.json"), "study_authorization": "required"}


def reconcile(cell, raw, seen):
    if any(raw.get(k) != v for k, v in cell.items()):
        raise ValueError("Receipt identity differs from assignment")
    if not raw.get("parent_id") or not raw.get("child_id") or raw["parent_id"] == raw["child_id"]:
        raise ValueError("Missing native parent or child")
    if type(raw.get("rescued")) is not bool or type(raw.get("completed")) is not bool:
        raise ValueError("Need explicit handoff and completion status")
    for key in ("parent_id", "child_id"):
        identity = ("thread", raw[key])
        if identity in seen:
            raise ValueError("Native thread reused across assignments")
        seen.add(identity)
    if raw.get("accepted") is not None and type(raw["accepted"]) is not bool:
        raise ValueError("Malformed grade")
    if raw.get("accepted") is not None and (not raw.get("verdict") or (raw["verdict"] == "passed") != raw["accepted"]):
        raise ValueError("Missing independent passing verdict")
    elapsed = raw.get("wall_seconds")
    if type(elapsed) not in (float, int) or not math.isfinite(elapsed) or elapsed < 0:
        raise ValueError("Invalid time through grade")
    roles = []
    for receipt in raw["receipts"]:
        for field in ("attempt_id", "response_id"):
            k = (field, receipt.get(field))
            if not k[1] or k in seen:
                raise ValueError("Missing or reused provider identity")
            seen.add(k)
        role = receipt["role"]
        roles.append(role)
        expected = {"parent": LUNA, "child": cell["model"], "advisor": ASTRA}.get(role)
        if expected and receipt["requested_model"] != expected:
            raise ValueError("Unexpected role model")
    if roles.count("advisor") > int(cell["arm"] == "spot_advisor"):
        raise ValueError("Consultation limit or study arm violated")
    amounts = charges.total(raw["attempt_ids"], raw["receipts"])
    reconciled = (raw.get("reconciled") is True and {"parent", "child"} <= set(roles)
                  and amounts["api_equivalent_usd"] is not None)
    if not reconciled:
        amounts.update(api_equivalent_usd=None, total_tokens=None)
    events = raw["events"]
    if len(events) > 100 or [e["index"] for e in events] != list(range(1, len(events) + 1)):
        raise ValueError("Malformed tool transcript")
    allowed = {"workspace", "spot_advisor", "advisor_guide"} if cell["arm"] == "spot_advisor" else {"workspace"}
    if any(e["tool"] not in allowed for e in events):
        raise ValueError("Unexpected arm tools")
    accepted = raw["accepted"] if raw["completed"] else None
    advice = [e for e in events if e["tool"] == "spot_advisor"]
    if sum(e.get("reachable_requests", 0) for e in advice) != roles.count("advisor"):
        raise ValueError("Advisor receipts do not match dispatched tools")
    commands = [e for e in events if e["tool"] == "workspace"]
    usable = (raw["advice_usable"] is True and roles.count("advisor") == 1
              and any(e.get("status") == "ok" for e in advice))
    return {**cell, **amounts, "accepted": accepted, "rescued": raw["rescued"],
            "wall_seconds": raw["wall_seconds"], "reconciled": reconciled,
            "opened_guide": any(e["tool"] == "advisor_guide" for e in events),
            "repeated_failure": any(a.get("exit_code") and a.get("command_sha256") == b.get("command_sha256")
                                    and b.get("exit_code") for a, b in zip(commands, commands[1:])),
            "checked_before_asking": bool(advice) and any(e["index"] < advice[0]["index"] for e in commands),
            "advice_attempted": bool(advice), "advice_usable": usable,
            "post_advice_action": usable and any(e["tool"] == "workspace" and e["index"] > advice[0]["index"]
                                                 for e in events), "tool_count": len(events)}


def read_results(run, lock_hash):
    if sha(run / "freeze.json") != lock_hash:
        raise ValueError("Untrusted freeze digest")
    lock = load(run / "freeze.json")
    if any(sha(run / name) != h for name, h in lock["inputs"].items()):
        raise ValueError("Changed frozen inputs")
    manifest = load(run / "manifest.json")
    if manifest["run_id"] != run.name:
        raise ValueError("Unexpected run identity")
    if manifest["source"][protocol.RATE] != sha(ROOT / protocol.RATE):
        raise ValueError("Frozen USD rate card changed")
    seen, rows = set(), []
    cells = load(run / "schedule.json")
    if [c["id"] for c in cells] != manifest["scheduled_ids"]:
        raise ValueError("Schedule differs from registered assignments")
    for cell in cells:
        expected = {**cell, "revision": manifest["revision"]}
        path = run / "cells" / cell["id"] / "result.json"
        if path.exists():
            if load(path.with_name("reservation.json")) != expected:
                raise ValueError("Reservation mismatch")
            rows.append(reconcile(expected, load(path), seen))
        else:
            rows.append({**expected, "accepted": None, "rescued": False, "wall_seconds": None,
                         "api_equivalent_usd": None, "total_tokens": None, "reconciled": False})
    return manifest, rows


def report(run, digest):
    manifest, rows = read_results(run, digest)
    complete = all(r["reconciled"] and r["accepted"] is not None for r in rows)
    totals = summarize(rows)
    spots = [r for r in rows if r["arm"] == "spot_advisor"]
    audit = {key: sum(r.get(key) is True for r in spots) for key in
             ("opened_guide", "advice_attempted", "checked_before_asking", "advice_usable",
              "post_advice_action", "repeated_failure")}
    audit["unobserved"] = sum("advice_attempted" not in r for r in spots)
    result = {"split": manifest["split"], "assigned": len(rows), "reconciled": complete, "totals": totals,
              "ungraded": sum(r["accepted"] is None for r in rows), "usability": audit,
              "statistical_gates_passed": None, "savings_established": False,
              "requires_independent_reproduction_and_qa": True}
    if manifest["split"] == "final" and complete:
        result["statistics"] = paired.analyze(manifest, rows)
        result["statistical_gates_passed"] = result["statistics"]["passes"]
    return result


def collect(run, approval, checker, roster=None, source=None, runtime_pin=None):
    from eval.luna85 import integrity
    if approval.resolve().is_relative_to(run.resolve()):
        raise PermissionError("Use independently retained authorization outside the run")
    manifest, packets = check_approval(run, load(approval))
    if sha(checker) != manifest["checker_sha256"]:
        raise ValueError("Integrity checker changed")
    integrity.verify(run, packets, checker)
    controls = load(run / "controls.json")
    if not runtime_pin or manifest.get("runtime_pin_sha256") != sha(runtime_pin):
        raise PermissionError("Collection requires the original runtime pin from the freeze")
    startup = controls.get("runtime") or {}
    if startup.get("eligible") is not True or startup.get("empty_parent_verified") is not True:
        raise PermissionError("Runtime was ineligible at freeze. Qualify a fresh study before dispatch.")
    with runtime.selected(runtime_pin):
        return _run_approved(run, manifest, controls, roster, source)


def _run_approved(run, manifest, controls, roster, source):
    split = manifest["split"]
    if (sha(roster) if roster else None) != manifest["roster_sha256"]:
        raise ValueError("Roster binding differs")
    private = load(roster) if roster else None
    cells = schedule(split, private)
    if cells != load(run / "schedule.json"):
        raise ValueError("Frozen cells differ from reconstructed roster")
    tasks = tasks_for(split, private, source)
    seen = set()
    for cell in cells:
        folder = run / "cells" / cell["id"]
        result = folder / "result.json"
        assignment = {**cell, "revision": manifest["revision"]}
        if not result.exists():
            if folder.exists():
                raise RuntimeError("Interrupted reservation. Reconcile before continuing.")
            require_budget()
            family = cell["family"]
            expected = (controls["images"][family] if split == "pilot"
                        else controls["records"][family]["image"])
            if image_id(tasks[family]) != expected:
                raise RuntimeError("Graded container image changed")
            folder.mkdir(parents=True, exist_ok=False)
            save(folder / "reservation.json", assignment)
            save(result, run_cell(assignment, tasks[family], folder))
        if load(folder / "reservation.json") != assignment:
            raise ValueError("Changed reservation")
        row = reconcile(assignment, load(result), seen)
        if not row["reconciled"] or row["accepted"] is None:
            raise RuntimeError("Incomplete assignment. No further dispatch.")
    return report(run, sha(run / "freeze.json"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("preflight").add_argument("--runtime", type=Path)
    for name in ("freeze", "collect", "report"):
        p = sub.add_parser(name)
        p.add_argument("run", type=Path)
        if name == "report":
            p.add_argument("--freeze-sha256", required=True)
            continue
        p.add_argument("--runtime", type=Path, required=name == "collect")
        p.add_argument("--checker", type=Path, required=True)
        p.add_argument("--roster", type=Path)
        p.add_argument("--source", type=Path)
        if name == "freeze":
            p.add_argument("--split", choices=LIMITS, required=True)
            p.add_argument("--prerequisite", type=Path)
            p.add_argument("--attempt", type=int, default=1)
        else:
            p.add_argument("--approval", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == "preflight":
            output = runtime.check(args.runtime) if args.runtime else preflight()
        elif args.action == "freeze":
            output = freeze(args.run.resolve(), args.split, args.checker, args.roster, args.source, args.attempt,
                            args.prerequisite, args.runtime)
        elif args.action == "collect":
            output = collect(args.run.resolve(), args.approval, args.checker, args.roster, args.source, args.runtime)
        else:
            output = report(args.run.resolve(), args.freeze_sha256)
    except (ValueError, OSError, RuntimeError, KeyError, subprocess.SubprocessError) as exc:
        parser.exit(2, f"Study stopped: {exc}\n")
    print(json.dumps(output, indent=2, allow_nan=False))
    return 0 if output.get("eligible", True) else 2


if __name__ == "__main__":
    sys.exit(main())
