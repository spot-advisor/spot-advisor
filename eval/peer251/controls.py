"""Run official reference-patch and empty-patch controls outside participant containers."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from .meter import ROOT
from .serial import serial_evaluation
from .sources import CACHE, cases, verify


def source_controls():
    rows = []
    for case in cases():
        doc = json.loads((CACHE / (case["family"] + ".json")).read_bytes())
        for i, text in enumerate(doc["passages"]):
            pos = text.casefold().find(case["answer"].casefold())
            if pos >= 0 and len(text) >= 12:
                quote = text[max(0, pos - 75) : pos + len(case["answer"]) + 75]
                submission = {
                    "url": case["url"],
                    "passage": i,
                    "quote": quote,
                    "answer": case["answer"],
                }
                opened = {(case["url"], i): text}
                good = verify(case, submission, opened)
                bad = verify(
                    case, {**submission, "answer": "wrong control answer"}, opened
                )
                unread = verify(case, submission, {})
                rows.append(
                    {
                        "family": case["family"],
                        "reference": good,
                        "wrong_answer": bad,
                        "unopened": unread,
                    }
                )
                break
    if len(rows) != len(cases()) or any(
        not r["reference"] or r["wrong_answer"] or r["unopened"] for r in rows
    ):
        raise ValueError("Source grader controls failed")
    return rows


def repair_controls_pass(row):
    gold = row.get("reference_counts", {}).get("matched_tests", {})
    empty = row.get("empty_counts", {}).get("matched_tests", {})
    return (
        row.get("reference") is True
        and row.get("empty") is False
        and row.get("empty_counts", {}).get("upstream_results", 0) > 0
        and set(gold) == {"fail_to_pass", "pass_to_pass"}
        and set(empty) == set(gold)
        and all(v["assigned"] == v["passed"] for v in gold.values())
        and empty["pass_to_pass"]["passed"] == gold["pass_to_pass"]["assigned"]
        and empty["fail_to_pass"].get("failed", 0) > 0
        and 0 <= empty["fail_to_pass"]["passed"] < gold["fail_to_pass"]["assigned"]
        and all(empty[k]["assigned"] == gold[k]["assigned"] for k in gold)
    )


@serial_evaluation
def repair_controls(source, case_id, output):
    sys.path.insert(0, str(ROOT / "eval"))
    from run import ensure_image
    from .verifier import grade_repair
    from suites import load_swe_instances, SWE_REVISION

    (task,) = load_swe_instances(source, [case_id])
    ensure_image(task)
    gold = subprocess.check_output(
        [
            "git",
            "-C",
            str(source),
            "cat-file",
            "blob",
            f"{SWE_REVISION}:v2/tasks/{case_id}/solution/gold_patch.diff",
        ]
    )
    row = {
        "family": case_id,
        "gold_sha256": hashlib.sha256(gold).hexdigest(),
        "image": task.image,
    }
    for name, data in (("reference", gold), ("empty", b"")):
        target = output / name
        target.mkdir(parents=True, exist_ok=True)
        ok, verdict = grade_repair(task, target, data)
        row[name] = ok
        row[name + "_verdict"] = verdict
        log = target / "verifier.log"
        if log.exists():
            row[name + "_log_sha256"] = hashlib.sha256(log.read_bytes()).hexdigest()
        counts = target / "verifier-counts.json"
        if counts.exists():
            row[name + "_counts"] = json.loads(counts.read_bytes())
    return row


@serial_evaluation
def regrade(source, run, name=None, select=False):
    """Regrade the original pilot artifact without altering its first verdict or dispatch history."""
    from .episode import PILOT_REPAIR

    sys.path.insert(0, str(ROOT / "eval"))
    from .verifier import grade_repair
    from suites import load_swe_instances

    episode = json.loads((run / "episode.json").read_bytes())
    patch = (run / "model.patch").read_bytes()
    if (
        episode["family"] != PILOT_REPAIR
        or hashlib.sha256(patch).hexdigest() != episode["output_sha256"]
    ):
        raise ValueError("Expected the exact disjoint pilot repair artifact")
    (task,) = load_swe_instances(source, [PILOT_REPAIR])
    if name is not None and not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise ValueError(
            "Regrade name must use letters, digits, underscores or hyphens"
        )
    if select and not name:
        raise ValueError("Selecting a regrade requires a named attempt")
    selection_path = run / "regrade-selection.json"
    if select and selection_path.exists():
        raise ValueError("This pilot already has a selected regrade")
    dest = run / "regrades" / name if name else run / "regrade"
    dest.mkdir(parents=True, exist_ok=False)
    passed, verdict = grade_repair(task, dest, patch)
    result = {
        "family": task.id,
        "output_sha256": episode["output_sha256"],
        "success": passed,
        "verdict": verdict,
    }
    (dest / "grade.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )
    if select and verdict != "verifier_no_test_results":
        grade_path = dest / "grade.json"
        selection = {
            "path": grade_path.relative_to(run).as_posix(),
            "sha256": hashlib.sha256(grade_path.read_bytes()).hexdigest(),
        }
        temporary = dest / "selection.json"
        temporary.write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, selection_path)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path)
    p.add_argument("--repair")
    p.add_argument(
        "--regrade",
        action="store_true",
        help="Regrade the saved pilot episode in --output.",
    )
    p.add_argument("--regrade-name")
    p.add_argument("--select-regrade", action="store_true")
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    if a.regrade:
        print(regrade(a.source, a.output, a.regrade_name, a.select_regrade)["verdict"])
        return 0
    a.output.mkdir(parents=True, exist_ok=True)
    result = (
        repair_controls(a.source, a.repair, a.output) if a.repair else source_controls()
    )
    (a.output / "controls.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )
    if a.repair:
        print(a.repair, result["reference_verdict"], result["empty_verdict"])
        return int(not result["reference"] or result["empty"])
    print(len(result), "source controls passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
