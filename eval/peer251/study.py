"""Qualify a frozen registration, run a matched family and seal main scores before confirmation."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .clients import VENDOR
from .controls import repair_controls_pass
from .episode import PILOT_REPAIR, execute, write
from .meter import ROOT, SCALE, Ledger, charge
from .register import sha
from .score import CORE, contrast
from .subroute import RAW_ID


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


def proof(lock, approval, split):
    reg = validate_inputs(lock)
    data = load(approval)
    if (
        data.get("registration_sha256") != fingerprint(lock / "registration.json")
        or data.get("verdict") != "ACCEPT"
    ):
        raise ValueError("Study authorization does not cover the frozen revision")
    receipt = data["advisor_receipt"]
    if (
        (receipt.get("model"), receipt.get("effort"), receipt.get("status"))
        != ("gpt-6.2-astra", "high", "completed")
        or not RAW_ID.fullmatch(receipt.get("provider_id", ""))
        or not charge(receipt["model"], receipt["usage"])
    ):
        raise ValueError("Missing critical Advisor receipt")
    from .report import replay

    evidence = approval.parent / data["evidence_dir"]
    for name in ("pilot.json", "controls.json"):
        if sha((evidence / name).read_bytes()) != data["controls"].get(name):
            raise ValueError("Changed control or pilot evidence")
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
    forecast = replay(evidence)["forecast"]
    if data["forecast"] != forecast or not all(
        b["fits"] is True for b in forecast.values()
    ):
        raise ValueError("Collection lacks passing controls or a complete forecast")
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
            continue
        # An incomplete directory is kept intact. A possibly dispatched episode must be reconciled before resuming.
        execute(
            family,
            arm,
            folder,
            source=source,
            bucket=bucket,
            tier=row.get("tier_kind", "tool_choice"),
            authorization=(lock, approval, split),
        )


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
            if episode.get("closed") is not True or not episode["attempts"]:
                raise ValueError("Cannot seal an incomplete main episode")
            grade = folder / "grade.json"
            digest = sha(grade.read_bytes())
            if digest != episode["grade_sha256"]:
                raise ValueError("Grade changed")
            grades[grade.relative_to(lock).as_posix()] = digest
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
            for attempt in episode["attempts"]:
                r = ledger[attempt]
                if attempt in spent or r["paid"] is None:
                    raise ValueError("Missing or duplicate main receipt")
                receipt = json.loads(r["receipt"])
                amount = charge(receipt["model"], receipt["usage"])
                if amount != r["paid"]:
                    raise ValueError("Main settlement cannot be replayed")
                spent.add(attempt)
                total += amount
                if receipt["model"] != "gpt-6-luna":
                    tokens += receipt["usage"]["total_tokens"]
                    frontier += amount
            scored.append(
                {
                    "family": row["family"],
                    "domain": row["domain"],
                    "arm": arm,
                    "success": episode["success"],
                    "total_usd": total / SCALE,
                    "advisor_usd": frontier / SCALE,
                    "advisor_tokens": tokens,
                }
            )
    if spent != set(ledger):
        raise ValueError("Unassigned main dispatches")
    for name, value in (
        ("main-receipts.json", list(ledger.values())),
        ("main-score.json", contrast(scored, "main")),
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
            e["blind_grade"] = (folder / "grade.json").relative_to(lock).as_posix()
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
    parser.add_argument("command", choices=["run-family", "seal-main", "score-primary"])
    parser.add_argument("--lock", type=Path, required=True)
    parser.add_argument("--approval", type=Path, required=True)
    parser.add_argument("--swe-source", type=Path)
    parser.add_argument("--family")
    parser.add_argument("--split", choices=["main", "confirmation"], default="main")
    parser.add_argument("--secondary", action="store_true")
    a = parser.parse_args()
    if a.command == "seal-main":
        seal(a.lock, a.approval)
    elif a.command == "score-primary":
        print(score_primary(a.lock, a.approval)["passed_primary_gates"])
    else:
        run_family(a.lock, a.approval, a.split, a.family, a.swe_source, a.secondary)


if __name__ == "__main__":
    main()
