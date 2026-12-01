"""Qualify a frozen registration, run a matched family and seal main scores before confirmation."""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from .clients import VENDOR
from .controls import repair_controls_pass
from .delivery import DELIVERY_POLICY, delivery_fields, delivery_summary, paired_delivery_gate
from .episode import PILOT_REPAIR, execute, write
from .meter import ASTRA, BUCKETS, LUNA, POLICY_MODELS, ROOT, SCALE, Ledger, charge
from .register import sha
from .score import CORE, contrast, qualified_grade
from .serial import serial_evaluation
from .subroute import LUNA_CAP, RAW_ID


def load(path):
    return json.loads(path.read_bytes())


def fingerprint(registration):
    return sha(registration.read_bytes())


def validate_inputs(lock):
    reg = load(lock / "registration.json")
    for rel, digest in reg["files"].items():
        if sha((ROOT / rel).read_bytes().replace(b"\r\n", b"\n")) != digest:
            raise ValueError(f"Registration input changed: {rel}")
    return reg


def pilot_forecast(episodes, allowances):
    """Project assigned episodes per bucket from matched, complete disjoint pilot cells."""
    costs = {}
    for row in episodes:
        domain, arm = row["domain"], row["arm"]
        amount = row["usd"]
        if (
            type(amount) not in (int, float)
            or amount < 0
            or not row["complete_receipts"]
        ):
            raise ValueError("Pilot has an unresolved generation")
        costs[domain, arm] = max(costs.get((domain, arm), 0), amount)
    groups = {
        "main": [(d, a, 24) for d in ("lookup", "repair") for a in CORE],
        "confirmation": [(d, a, 8) for d in ("lookup", "repair") for a in CORE],
        "secondary": [
            (d, a, 4)
            for d in ("lookup", "repair")
            for a in ("history", "pal", "spot-tiered", "oracle-tiered")
        ]
        + [("repair", "second-opinion", 4)],
    }
    rows = {}
    for bucket, cells in groups.items():
        missing = [f"{d}/{a}" for d, a, _ in cells if (d, a) not in costs]
        point = None if missing else sum(costs[d, a] * n for d, a, n in cells)
        rows[bucket] = {
            "missing_pilot_cells": missing,
            "projected_usd": point,
            "allowance_usd": allowances[bucket],
            "fits": None if missing else point <= allowances[bucket],
        }
    return rows


def validate_live_budgets(path):
    """Check the live ledger, including unresolved holds, against every frozen bucket."""
    if not path.is_file():
        raise ValueError("Study ledger is missing")
    ledger = Ledger(path)
    try:
        rows = ledger.rows()
    finally:
        ledger.db.close()
    totals = {bucket: 0 for bucket in BUCKETS}
    for row in rows:
        hold, paid = row["hold"], row["paid"]
        if (
            row["bucket"] not in totals
            or type(hold) is not int
            or hold < 0
            or (paid is not None and (type(paid) is not int or paid < 0 or paid > hold))
            or (paid is None) != (row["receipt"] is None)
        ):
            raise ValueError("Study ledger contains an invalid settlement or hold")
        totals[row["bucket"]] += hold if paid is None else paid
    if any(amount > BUCKETS[bucket] * SCALE for bucket, amount in totals.items()):
        raise ValueError("Live study reservations exceed a frozen budget bucket")
    return totals


def proof(lock, approval, split):
    reg = validate_inputs(lock)
    if (
        (reg.get("executor_model"), reg.get("advisor_model")) != (LUNA, ASTRA)
        or reg.get("policy_models") != POLICY_MODELS
        or reg.get("executor_output_ceiling") != LUNA_CAP
        or reg.get("delivery_policy") != DELIVERY_POLICY
    ):
        raise ValueError("Registration does not match the matched model routes")
    data = load(approval)
    if (
        data.get("registration_sha256") != fingerprint(lock / "registration.json")
        or data.get("verdict") != "ACCEPT"
    ):
        raise ValueError("Study authorization does not cover the frozen revision")
    receipt = data["advisor_receipt"]
    if (
        (receipt.get("model"), receipt.get("effort"), receipt.get("status"))
        != (ASTRA, "high", "completed")
        or not RAW_ID.fullmatch(receipt.get("provider_id", ""))
        or not charge(receipt["model"], receipt["usage"])
    ):
        raise ValueError("Missing critical Advisor receipt")
    from .report import replay

    evidence = approval.parent / data["evidence_dir"]
    for name in ("pilot.json", "controls.json"):
        if sha((evidence / name).read_bytes()) != data["controls"].get(name):
            raise ValueError("Changed control or pilot evidence")
    pilot = load(evidence / "pilot.json")
    if (pilot.get("forecast_advisor_model") != ASTRA
            or pilot.get("delivery_reporting_version") != 1
            or pilot.get("executor_output_ceiling") != LUNA_CAP):
        raise ValueError("Pilot forecast uses a different model, delivery schema or executor ceiling")
    controls = load(evidence / "controls.json")
    lookups = controls["controls-lookup"]
    repair = controls["controls-pilot"]
    lookup_pass = (
        len(lookups) == len(reg["source_sha256"])
        and {r["family"] for r in lookups} == set(reg["source_sha256"])
        and all(
            r["reference"] is True
            and r["wrong_answer"] is False
            and r["unopened"] is False
            for r in lookups
        )
    )
    if (
        not lookup_pass
        or repair["family"] != PILOT_REPAIR
        or not repair_controls_pass(repair)
    ):
        raise ValueError("Positive and negative controls do not discriminate")
    repeats = data.get("control_repeats", [])
    if (
        not isinstance(repeats, list)
        or len(repeats) < 2
        or not all(isinstance(name, str) and name for name in repeats)
        or len(set(repeats)) != len(repeats)
        or any(name not in controls for name in repeats)
        or any(
            controls[name].get("family") != repair["family"]
            or controls[name].get("gold_sha256") != repair["gold_sha256"]
            or controls[name].get("image") != repair["image"]
            or not repair_controls_pass(controls[name])
            for name in repeats
        )
    ):
        raise ValueError("Repeated serialized controls do not match the pilot")
    forecast = replay(evidence)["forecast"]
    if data["forecast"] != forecast or not all(
        b["fits"] is True for b in forecast.values()
    ):
        raise ValueError("Collection lacks passing controls or a complete forecast")
    validate_live_budgets(VENDOR / "ledger.db")
    if split == "confirmation":
        sealed = load(lock / "main-seal.json")
        if (
            sealed["registration_sha256"] != data["registration_sha256"]
            or sealed.get("paired_episodes") != 144
        ):
            raise ValueError(
                "Seal the complete main paired scores before unblinding confirmation"
            )
        for rel, digest in sealed["grades"].items():
            if sha((lock / rel).read_bytes()) != digest:
                raise ValueError("A sealed main score changed")
    part = lock / (split + ".json")
    if sha(part.read_bytes()) != reg["splits"][split]:
        raise ValueError("Family assignment commitment mismatch")
    return load(part)


def selected_grade(folder, episode, family):
    original = folder / "grade.json"
    if sha(original.read_bytes()) != episode["grade_sha256"]:
        raise ValueError("Grade changed")
    grade = load(original)
    if grade.get("verdict") != "verifier_no_test_results":
        return original, episode, qualified_grade(grade, episode, family)

    selection_path = folder / "regrade-selection.json"
    if not selection_path.is_file():
        raise ValueError("The blind verifier did not produce a qualified outcome")
    selection = load(selection_path)
    chosen = (folder / selection["path"]).resolve()
    if (
        folder / "regrades"
    ).resolve() not in chosen.parents or chosen.name != "grade.json":
        raise ValueError("Regrade must be inside the episode's regrade directory")
    if sha(chosen.read_bytes()) != selection["sha256"]:
        raise ValueError("Selected regrade changed")
    grade = load(chosen)
    adjusted = dict(episode)
    adjusted["verdict"] = grade["verdict"]
    adjusted["grade_sha256"] = selection["sha256"]
    adjusted["success"] = grade["success"] and episode["elapsed_seconds"] <= (
        300 if family["domain"] == "lookup" else 900
    )
    if "artifact_passed" in adjusted:
        adjusted["artifact_passed"] = grade["success"]
    if "patch_passed" in adjusted:
        adjusted["patch_passed"] = grade["success"] if family["domain"] == "repair" else None
    if "delivered_success" in adjusted:
        adjusted["delivered_success"] = bool(
            adjusted["success"] and adjusted.get("submitted") is True
            and adjusted.get("error") is None and adjusted.get("terminal_status") == "completed"
        )
    return chosen, adjusted, qualified_grade(grade, adjusted, family)


def require_episode_receipts(bucket, family, arm, episode, advisor_model):
    """Do not dispatch the next assigned arm while this episode has unknown costs."""
    attempts = episode.get("attempts")
    if not isinstance(attempts, list) or not attempts or len(set(attempts)) != len(attempts):
        raise ValueError("Episode is missing unique dispatch records")
    prefix = f"{family}/{arm}/"
    ledger = Ledger(VENDOR / "ledger.db")
    try:
        rows = [
            r for r in ledger.rows()
            if r["bucket"] == bucket and r["client"].startswith(prefix)
        ]
    finally:
        ledger.db.close()
    if {r["id"] for r in rows} != set(attempts):
        raise ValueError("Episode dispatches do not match its ledger")
    executors = advisors = 0
    for row in rows:
        if row["paid"] is None or not row["receipt"]:
            raise ValueError("Episode has an unsettled provider receipt")
        receipt = json.loads(row["receipt"])
        role = "executor" if row["model"] == LUNA else "advisor"
        if (
            (row["model"], row["effort"]) not in {(LUNA, "max"), (advisor_model, "high")}
            or row["client"] != prefix + role
            or receipt.get("model") != row["model"]
            or receipt.get("effort") != row["effort"]
            or receipt.get("provider_id") != row["provider_id"]
            or (role == "executor" and receipt.get("output_cap") != LUNA_CAP)
            or not RAW_ID.fullmatch(receipt.get("provider_id", ""))
            or receipt.get("status") not in {"completed", "incomplete", "failed"}
            or charge(receipt["model"], receipt["usage"]) != row["paid"]
        ):
            raise ValueError("Episode receipt differs from its assigned route or cost")
        if role == "executor":
            executors += 1
        else:
            advisors += 1
    opportunities = episode.get("opportunities")
    if (
        not executors
        or type(opportunities) is not int
        or not 0 <= opportunities <= 5
        or (arm == "solo" and (advisors or opportunities))
        or (advisors and not opportunities)
    ):
        raise ValueError("Episode has an invalid executor or advisor dispatch")


def require_episode_trace(folder, episode):
    trace = load(folder / "actions.json")
    if (
        trace == [] and episode.get("first_action") == "" and episode.get("opportunities") == 0
        and episode.get("error") and episode.get("terminal_status") in {"incomplete", "failed", "error"}
    ):
        return
    if (
        not isinstance(trace, list)
        or not trace
        or trace[0]["action"]["action"] != episode.get("first_action")
        or sum(x["action"]["action"] == "consult" for x in trace)
        != episode.get("opportunities")
    ):
        raise ValueError("Episode action trace is incomplete or inconsistent")


def run_family(lock, approval, split, family, source, secondary):
    by_id = {r["family"]: r for r in proof(lock, approval, split)}
    row = by_id[family]
    arms = row["secondary_arms"] if secondary else row["arms"]
    if secondary and (split != "main" or not arms):
        raise ValueError("Family was not assigned to the supplementary arm")
    bucket = "secondary" if secondary else split
    for arm in arms:
        folder = lock / "episodes" / family / arm
        if (folder / "episode.json").exists():
            episode = load(folder / "episode.json")
        else:
            # An incomplete directory is kept intact. A possibly dispatched episode must be reconciled before resuming.
            episode = execute(
                family,
                arm,
                folder,
                source=source,
                bucket=bucket,
                tier=row.get("tier_kind", "tool_choice"),
                authorization=(lock, approval, split),
            )
        if episode.get("closed") is not True or episode.get("arm") != arm:
            raise ValueError("Cannot continue from an incomplete assigned episode")
        if episode.get("error") and episode.get("terminal_status") not in {"incomplete", "failed", "error", "timeout"}:
            raise ValueError("Cannot continue from an uncertain terminal outcome")
        selected_grade(folder, episode, row)
        require_episode_trace(folder, episode)
        advisor_model = (
            POLICY_MODELS[row.get("tier_kind", "tool_choice")]
            if arm.endswith("-tiered") else ASTRA
        )
        require_episode_receipts(bucket, family, arm, episode, advisor_model)


@serial_evaluation
def regrade_formal(lock, approval, split, family, arm, source):
    """Rerun only the judge on an unqualified saved patch, preserving all dispatches."""
    row = next(
        item for item in proof(lock, approval, split) if item["family"] == family
    )
    if row["domain"] != "repair" or arm not in [*row["arms"], *row["secondary_arms"]]:
        raise ValueError("Regrade requires an assigned repair arm")
    folder = lock / "episodes" / family / arm
    episode = load(folder / "episode.json")
    original = folder / "grade.json"
    selection_path = folder / "regrade-selection.json"
    if (
        selection_path.exists()
        or sha(original.read_bytes()) != episode["grade_sha256"]
        or load(original).get("verdict") != "verifier_no_test_results"
    ):
        raise ValueError("Only an unchanged, unqualified grade may be regraded")
    patch = (folder / "model.patch").read_bytes()
    if sha(patch) != episode["output_sha256"]:
        raise ValueError("Saved patch changed")

    sys.path.insert(0, str(ROOT / "eval"))
    from run import ensure_image
    from suites import load_swe_instances
    from .verifier import grade_repair

    (task,) = load_swe_instances(Path(source), [family])
    task = replace(task, image=task.image.rsplit(":", 1)[0] + "@" + row["image_digest"])
    ensure_image(task)
    attempt = folder / "regrades" / uuid4().hex
    attempt.mkdir(parents=True)
    passed, verdict = grade_repair(task, attempt, patch)
    grade = {
        "family": family,
        "output_sha256": episode["output_sha256"],
        "success": passed,
        "verdict": verdict,
    }
    grade_path = attempt / "grade.json"
    write(grade_path, grade)
    if verdict == "verifier_no_test_results":
        raise ValueError(f"Regrade remains unqualified: {attempt}")
    adjusted = dict(episode)
    adjusted["success"] = passed and episode["elapsed_seconds"] <= 900
    success = qualified_grade(grade, adjusted, row)
    selection = {
        "path": grade_path.relative_to(folder).as_posix(),
        "sha256": sha(grade_path.read_bytes()),
    }
    temporary = attempt / "selection.json"
    write(temporary, selection)
    os.replace(temporary, selection_path)
    return success


def seal(lock, approval):
    main = proof(lock, approval, "main")
    grades, scored, spent = {}, [], set()
    ledger = {
        r["id"]: r for r in Ledger(VENDOR / "ledger.db").rows() if r["bucket"] == "main"
    }
    for row in main:
        for arm in CORE:
            folder = lock / "episodes" / row["family"] / arm
            episode = load(folder / "episode.json")
            if (
                episode.get("closed") is not True
                or episode.get("arm") != arm
                or not episode["attempts"]
            ):
                raise ValueError("Cannot seal an incomplete main episode")
            grade, scored_episode, success = selected_grade(folder, episode, row)
            grade_data = load(grade)
            digest = sha(grade.read_bytes())
            output = folder / (
                "model.patch" if row["domain"] == "repair" else "submission.json"
            )
            if sha(output.read_bytes()) != episode["output_sha256"]:
                raise ValueError("Submitted artifact differs from the blind grade")
            trace = load(folder / "actions.json")
            if (
                type(episode.get("opportunities")) is not int
                or not 0 <= episode["opportunities"] <= 5
                or sum(x["action"]["action"] == "consult" for x in trace)
                != episode["opportunities"]
            ):
                raise ValueError("Advisor opportunities differ from the action trace")
            grades[grade.relative_to(lock).as_posix()] = digest
            if grade != folder / "grade.json":
                for artifact in (
                    folder / "grade.json",
                    folder / "regrade-selection.json",
                ):
                    grades[artifact.relative_to(lock).as_posix()] = sha(
                        artifact.read_bytes()
                    )
            for artifact in (
                folder / "episode.json",
                folder / "actions.json",
                folder
                / ("model.patch" if row["domain"] == "repair" else "submission.json"),
            ):
                grades[artifact.relative_to(lock).as_posix()] = sha(
                    artifact.read_bytes()
                )
            total = frontier = tokens = 0
            executors = advisors = 0
            native_receipts = []
            for attempt in episode["attempts"]:
                r = ledger[attempt]
                if attempt in spent or r["paid"] is None:
                    raise ValueError("Missing or duplicate main receipt")
                receipt = json.loads(r["receipt"])
                native_receipts.append(receipt)
                role = "executor" if receipt["model"] == LUNA else "advisor"
                if (
                    (receipt["model"], receipt["effort"])
                    not in {(LUNA, "max"), (ASTRA, "high")}
                    or r["model"] != receipt["model"]
                    or r["effort"] != receipt["effort"]
                    or r["provider_id"] != receipt["provider_id"]
                    or r["client"] != f"{row['family']}/{arm}/{role}"
                    or (role == "executor" and receipt.get("output_cap") != LUNA_CAP)
                    or not RAW_ID.fullmatch(receipt["provider_id"])
                ):
                    raise ValueError("Main receipt differs from the assigned route")
                amount = charge(receipt["model"], receipt["usage"])
                if amount != r["paid"]:
                    raise ValueError("Main settlement cannot be replayed")
                spent.add(attempt)
                total += amount
                if role == "advisor":
                    advisors += 1
                    tokens += receipt["usage"]["total_tokens"]
                    frontier += amount
                else:
                    executors += 1
            if (
                not executors
                or (arm == "solo" and (advisors or episode["opportunities"]))
                or (advisors and not episode["opportunities"])
            ):
                raise ValueError(
                    "Invalid executor/advisor dispatch or opportunity count"
                )
            delivery = delivery_fields(
                {**scored_episode, "observed_grade": success, "artifact_passed": grade_data["success"],
                 "patch_passed": grade_data["success"] if row["domain"] == "repair" else None},
                native_receipts,
            )
            if scored_episode.get("terminal_provider_id") and scored_episode["terminal_provider_id"] not in {r["provider_id"] for r in native_receipts}:
                raise ValueError("Terminal provider ID is absent from the settled receipts")
            if "delivered_success" in scored_episode and (type(scored_episode["delivered_success"]) is not bool or scored_episode["delivered_success"] != delivery["delivered_success"]):
                raise ValueError("Delivered outcome differs from terminal, submission or grade evidence")
            scored.append(
                {
                    "family": row["family"],
                    "domain": row["domain"],
                    "arm": arm,
                    "success": success,
                    "total_usd": total / SCALE,
                    "advisor_usd": frontier / SCALE,
                    "advisor_tokens": tokens,
                    **delivery,
                }
            )
    if spent != set(ledger):
        raise ValueError("Unassigned main dispatches")
    assigned = sorted({row["family"] for row in scored})
    delivery = {"outcomes": delivery_summary(scored, CORE),
                "spot_vs_solo": paired_delivery_gate(scored, "spot", "solo", assigned),
                "spot_vs_oracle": paired_delivery_gate(scored, "spot", "oracle", assigned),
                "scope": "Matched observations only; tier selection needs its own registered comparison."}
    for name, value in (
        ("main-receipts.json", list(ledger.values())),
        ("main-score.json", contrast(scored, "main")),
        ("main-delivery.json", delivery),
    ):
        artifact = lock / name
        write(artifact, value)
        grades[name] = sha(artifact.read_bytes())
    dest = lock / "main-seal.json"
    with dest.open("x", encoding="utf-8") as f:
        json.dump(
            {
                "registration_sha256": fingerprint(lock / "registration.json"),
                "paired_episodes": len(scored),
                "grades": grades,
            },
            f,
            indent=2,
        )


def score_primary(lock, approval):
    from .score import score

    roster = [*proof(lock, approval, "main"), *proof(lock, approval, "confirmation")]
    episodes, receipts = [], []
    for row in roster:
        for arm in CORE:
            folder = lock / "episodes" / row["family"] / arm
            e = load(folder / "episode.json")
            grade, e, _ = selected_grade(folder, e, row)
            e["blind_grade"] = grade.relative_to(lock).as_posix()
            e["output_artifact"] = (
                (
                    folder
                    / (
                        "model.patch"
                        if row["domain"] == "repair"
                        else "submission.json"
                    )
                )
                .relative_to(lock)
                .as_posix()
            )
            trace = load(folder / "actions.json")
            if (
                sum(v["action"]["action"] == "consult" for v in trace)
                != e["opportunities"]
            ):
                raise ValueError("Advisor opportunities differ from the action trace")
            episodes.append(e)
    for r in Ledger(VENDOR / "ledger.db").rows():
        if r["bucket"] not in {"main", "confirmation"}:
            continue
        family, arm, role = r["client"].split("/")
        if role != ("executor" if r["model"] == "gpt-6-luna" else "advisor"):
            raise ValueError("Dispatch role does not match the metered model")
        receipts.append(
            {
                "id": r["id"],
                "family": family,
                "arm": arm,
                "receipt": json.loads(r["receipt"]) if r["receipt"] else None,
            }
        )
    result = score(roster, episodes, receipts, lock)
    write(lock / "primary-report.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command", choices=["run-family", "regrade", "seal-main", "score-primary"]
    )
    parser.add_argument("--lock", type=Path, required=True)
    parser.add_argument("--approval", type=Path, required=True)
    parser.add_argument("--swe-source", type=Path)
    parser.add_argument("--family")
    parser.add_argument(
        "--arm",
        choices=[
            *CORE,
            "history",
            "pal",
            "second-opinion",
            "spot-tiered",
            "oracle-tiered",
        ],
    )
    parser.add_argument("--split", choices=["main", "confirmation"], default="main")
    parser.add_argument("--secondary", action="store_true")
    a = parser.parse_args()
    if a.command == "seal-main":
        seal(a.lock, a.approval)
    elif a.command == "score-primary":
        print(score_primary(a.lock, a.approval)["passed_primary_gates"])
    elif a.command == "regrade":
        print(
            regrade_formal(a.lock, a.approval, a.split, a.family, a.arm, a.swe_source)
        )
    else:
        run_family(a.lock, a.approval, a.split, a.family, a.swe_source, a.secondary)


if __name__ == "__main__":
    main()
