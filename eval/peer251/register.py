"""Deterministic family assignment, source/verifier pinning and judge-only confirmation seal."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import subprocess
from pathlib import Path

from .delivery import DELIVERY_POLICY
from .meter import ASTRA, LUNA, POLICY_MODELS, ROOT
from .score import CORE
from .sources import BANK, cases
from .subroute import LUNA_CAP

SEED = 251
REVISION = "66f92766bba642462d4bbe5479e83f91f9211862"


def canonical(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def assign(lookups, repairs):
    rng = random.Random(SEED)
    assigned = []
    for domain, rows in (("lookup", lookups), ("repair", repairs)):
        if len(rows) != 32 or len({r["family"] for r in rows}) != 32:
            raise ValueError("Expected 32 independent families per domain")
        main = []
        for routine, n in ((True, 6), (False, 18)):
            group = [r for r in rows if r["routine"] == routine]
            if len(group) != (8 if routine else 24):
                raise ValueError("Unexpected routine allocation")
            rng.shuffle(group)
            for i, row in enumerate(group):
                r = {
                    **row,
                    "split": "main" if i < n else "confirmation",
                    "domain": domain,
                    "arms": rng.sample(CORE, 3),
                    "secondary_arms": [],
                }
                assigned.append(r)
                if r["split"] == "main":
                    main.append(r)
        subset = [
            rng.choice([r for r in main if r["routine"]]),
            *rng.sample([r for r in main if not r["routine"]], 3),
        ]
        for r, kind in zip(
            subset,
            [
                "single_check",
                "query_rewrite" if domain == "lookup" else "single_check",
                "source_conflict",
                "tool_choice",
            ],
        ):
            r["tier_kind"] = kind
            extra = ["history", "pal", "spot-tiered", "oracle-tiered"]
            if domain == "repair":
                extra.append("second-opinion")
            r["secondary_arms"] = rng.sample(extra, len(extra))
    rng.shuffle(assigned)
    return assigned


def materialize(source, sources, images, output):
    if (
        subprocess.check_output(
            ["git", "-C", str(source), "rev-parse", "HEAD"], text=True
        ).strip()
        != REVISION
    ):
        raise ValueError("SWE-bench Pro source revision mismatch")
    snapshots = {r["family"]: r for r in json.loads(sources.read_bytes())}
    manifests = {r["family"]: r for r in json.loads(images.read_bytes())}
    lookups = [
        {
            "family": r["family"],
            "routine": r["routine"] == "1",
            "snapshot_sha256": snapshots[r["family"]]["sha256"],
        }
        for r in cases()
        if not r["family"].startswith("pilot-")
    ]
    repairs = []
    for r in json.loads((BANK / "repairs.json").read_bytes()):
        family = r["family"]
        files = subprocess.check_output(
            ["git", "-C", str(source), "ls-tree", REVISION + ":v2/tasks/" + family]
        )
        repairs.append(
            {
                "family": family,
                "routine": r["routine"],
                "image_digest": manifests[family]["digest"],
                "upstream_tree_sha256": sha(files),
            }
        )
    rows = assign(lookups, repairs)
    output.mkdir(parents=True, exist_ok=True)
    by_split = {
        s: [r for r in rows if r["split"] == s] for s in ("main", "confirmation")
    }
    for s, part in by_split.items():
        (output / (s + ".json")).write_bytes(canonical(part) + b"\n")
    commitments = {s: sha(canonical(part) + b"\n") for s, part in by_split.items()}
    files = [
        *sorted(BANK.glob("*.py")),
        BANK / "lookup.tsv",
        BANK / "repairs.json",
        ROOT / "eval/tier25/rates.json",
        ROOT / "docs/plans/spot-advisor-2.5.1-benchmark.md",
        ROOT / "docs/plans/spot-advisor-2.5.1-collection-recovery.md",
        ROOT / "docs/plans/spot-advisor-2.5.1-astra-parity-amendment.md",
        ROOT / "docs/plans/spot-advisor-2.5.1-human-workflow-amendment.md",
        ROOT / "docs/plans/spot-advisor-2.5.1-incomplete-recovery.md",
        ROOT / "skills/advisor/scripts/ask_expert.py",
        ROOT / "skills/advisor/SKILL.md",
        ROOT / "eval/run.py",
        ROOT / "eval/sandbox.py",
        ROOT / "eval/suites.py",
    ]
    registration = {
        "seed": SEED,
        "executor_model": LUNA,
        "advisor_model": ASTRA,
        "policy_models": POLICY_MODELS,
        "executor_output_ceiling": LUNA_CAP,
        "delivery_policy": DELIVERY_POLICY,
        "families": 64,
        "primary_episodes": 192,
        "secondary_episodes": 36,
        "splits": commitments,
        "swe_source": REVISION,
        "source_sha256": {k: v["sha256"] for k, v in snapshots.items()},
        "files": {
            p.relative_to(ROOT).as_posix(): sha(p.read_bytes().replace(b"\r\n", b"\n"))
            for p in files
        },
    }
    (output / "registration.json").write_bytes(
        json.dumps(registration, indent=2).encode() + b"\n"
    )
    return registration


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("swe-source", "sources", "images", "output"):
        p.add_argument("--" + name, type=Path, required=True)
    a = p.parse_args()
    print(materialize(a.swe_source, a.sources, a.images, a.output)["splits"])


if __name__ == "__main__":
    main()
