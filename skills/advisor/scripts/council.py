#!/usr/bin/env python3
"""Aggregate independent advisor opinions offline.

This script performs no model calls and sends no network traffic. It reads
opinion files produced elsewhere, preserves disagreement and unresolved holds,
and reports acceptance and release-gate authority without granting it.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SCHEMA = "spot-advisor/council/v1"
DECISIONS = ("ADVISE", "ACCEPT", "REWORK", "NEEDS_EVIDENCE", "HOLD")
AUTHORITIES = ("none", "acceptance", "release")
BLOCKING_DECISIONS = ("REWORK", "NEEDS_EVIDENCE", "HOLD")
GATED_DECISION_KINDS = ("release", "high_impact_irreversible", "study_authorization")


class OpinionError(ValueError):
    """Raised when an opinion file does not match the council schema."""


def load_opinion(path: Path) -> dict:
    """Read and validate one opinion file."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise OpinionError(f"{path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise OpinionError(f"{path}: opinion must be a JSON object")
    reviewer = payload.get("reviewer")
    if not isinstance(reviewer, str) or not reviewer.strip():
        raise OpinionError(f"{path}: 'reviewer' must be a non-empty string")
    decision = payload.get("decision")
    if decision not in DECISIONS:
        raise OpinionError(f"{path}: 'decision' must be one of {list(DECISIONS)}")
    authority = payload.get("authority", "none")
    if authority not in AUTHORITIES:
        raise OpinionError(f"{path}: 'authority' must be one of {list(AUTHORITIES)}")
    revision = payload.get("revision")
    if revision is not None and not isinstance(revision, str):
        raise OpinionError(f"{path}: 'revision' must be a string when present")
    holds = payload.get("holds", [])
    if not isinstance(holds, list):
        raise OpinionError(f"{path}: 'holds' must be a list")
    normalized_holds = []
    for hold in holds:
        if isinstance(hold, str):
            normalized_holds.append({"reason": hold, "resolved": False})
            continue
        if not isinstance(hold, dict):
            raise OpinionError(f"{path}: each hold must be a string or an object")
        reason = hold.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            raise OpinionError(f"{path}: each hold needs a non-empty 'reason'")
        resolved = hold.get("resolved", False)
        if not isinstance(resolved, bool):
            raise OpinionError(f"{path}: hold 'resolved' must be a boolean")
        normalized_holds.append({"reason": reason.strip(), "resolved": resolved})
    summary = payload.get("summary", "")
    position = payload.get("position", "")
    for name, value in (("summary", summary), ("position", position)):
        if not isinstance(value, str):
            raise OpinionError(f"{path}: '{name}' must be a string")
    return {
        "reviewer": reviewer.strip(),
        "decision": decision,
        "authority": authority,
        "revision": revision,
        "summary": summary.strip(),
        "position": position.strip(),
        "holds": normalized_holds,
        "source": path.name,
    }


def collect_opinions(paths: list[Path]) -> list[dict]:
    """Expand files and directories into validated opinions."""
    files: list[Path] = []
    for path in paths:
        if path.is_dir():
            files.extend(sorted(p for p in path.glob("*.json") if p.is_file()))
        elif path.is_file():
            files.append(path)
        else:
            raise OpinionError(f"{path}: not a file or directory")
    if not files:
        raise OpinionError("no opinion files found")
    return [load_opinion(path) for path in files]


def _consensus(opinions: list[dict]) -> tuple[str | None, list[str]]:
    """Return the shared decision and the dissenting reviewers."""
    decisions = {opinion["decision"] for opinion in opinions}
    if len(decisions) == 1:
        return decisions.pop(), []
    reference = sorted(decisions)[0]
    return None, [o["reviewer"] for o in opinions if o["decision"] != reference]


def aggregate(opinions: list[dict], decision_kind: str = "ordinary") -> dict:
    """Combine independent opinions without resolving their disagreement."""
    counts = {decision: 0 for decision in DECISIONS}
    for opinion in opinions:
        counts[opinion["decision"]] += 1
    shared, dissent = _consensus(opinions)

    unresolved = [
        {"reviewer": opinion["reviewer"], "reason": hold["reason"]}
        for opinion in opinions
        for hold in opinion["holds"]
        if not hold["resolved"]
    ]
    resolved = [
        {"reviewer": opinion["reviewer"], "reason": hold["reason"]}
        for opinion in opinions
        for hold in opinion["holds"]
        if hold["resolved"]
    ]

    revisions = {opinion["revision"] for opinion in opinions if opinion["revision"]}
    revision_value = sorted(revisions)[0] if len(revisions) == 1 else None
    revision_unanimous = len(revisions) <= 1

    blocking = sorted({o["decision"] for o in opinions if o["decision"] in BLOCKING_DECISIONS})
    if unresolved:
        decision = "HOLD"
    elif blocking:
        decision = blocking[0]
    elif shared:
        decision = shared
    else:
        decision = "HOLD"

    grouped: dict[str, dict] = {}
    for opinion in opinions:
        if opinion["decision"] == shared:
            continue
        entry = grouped.setdefault(
            opinion["decision"], {"decision": opinion["decision"], "reviewers": [], "positions": []}
        )
        entry["reviewers"].append(opinion["reviewer"])
        entry["positions"].append({"reviewer": opinion["reviewer"], "position": opinion["position"]})
    disagreements = [grouped[key] for key in sorted(grouped)]

    # An `authority` string inside an opinion file is a claim by that reviewer.
    # Offline opinions are advisory only: they never authorize a gate.
    claimed_authority = [
        {"reviewer": o["reviewer"], "authority": o["authority"], "decision": o["decision"]}
        for o in opinions
        if o["authority"] != "none"
    ]
    accepting_reviewers = [o["reviewer"] for o in opinions if o["decision"] == "ACCEPT"]

    acceptance_granted = False
    acceptance_reason = "offline opinions are advisory only and cannot authorize a gate"
    if unresolved:
        acceptance_reason = "unresolved holds remain; offline opinions are advisory only"
    elif blocking:
        acceptance_reason = f"a reviewer returned {blocking[0]}; offline opinions are advisory only"

    gate_required = decision_kind in GATED_DECISION_KINDS
    release_granted = False
    if not gate_required:
        gate_reason = "decision kind does not require a release gate"
    else:
        gate_reason = "offline opinions cannot authorize the release gate; the trusted gate keeps exclusive authority"

    return {
        "schema": SCHEMA,
        "decision_kind": decision_kind,
        "decision": decision,
        "reviewer_count": len(opinions),
        "counts": counts,
        "reviewers": [
            {
                "reviewer": opinion["reviewer"],
                "decision": opinion["decision"],
                "authority": opinion["authority"],
                "revision": opinion["revision"],
                "summary": opinion["summary"],
                "position": opinion["position"],
                "source": opinion["source"],
            }
            for opinion in opinions
        ],
        "agreement": {
            "shared_decision": shared,
            "unanimous": shared is not None,
            "dissent": dissent,
        },
        "disagreement": disagreements,
        "holds": {"unresolved": unresolved, "resolved": resolved},
        "blocking_decisions": blocking,
        "revision": {"value": revision_value, "unanimous": revision_unanimous},
        "acceptance": {
            "granted": acceptance_granted,
            "advisory_consensus": shared == "ACCEPT",
            "accepting_reviewers": accepting_reviewers,
            "claimed_authority": claimed_authority,
            "reason": acceptance_reason,
        },
        "release_gate": {
            "required": gate_required,
            "authorized": False,
            "release_granted": release_granted,
            "reason": gate_reason,
        },
        "notes": [
            "Offline aggregation only: no model call was made and no permission was granted.",
            "A disagreement is preserved, not averaged away.",
            "Offline opinions are advisory only: they never open the acceptance or release gate, and the trusted gate keeps exclusive authority.",
        ],
    }


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--opinions", nargs="+", required=True, type=Path,
                        help="opinion JSON files or directories of opinion files")
    parser.add_argument("--decision-kind", default="ordinary",
                        help="decision kind of the question under review")
    parser.add_argument("--out", type=Path, default=None, help="write the report to this file")
    parser.add_argument("--fail-on-hold", action="store_true",
                        help="exit 1 when the council decision is HOLD or a reviewer blocked")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv if argv is not None else sys.argv[1:])
    try:
        opinions = collect_opinions(args.opinions)
    except OpinionError as exc:
        print(json.dumps({"status": "invalid_opinion", "error": str(exc)}, ensure_ascii=False))
        return 2
    report = aggregate(opinions, args.decision_kind)
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    if args.fail_on_hold and (report["decision"] == "HOLD" or report["blocking_decisions"]):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
