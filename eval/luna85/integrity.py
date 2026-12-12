"""Freeze and verify split-specific study-integrity packets without collection."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

from eval.luna85.score import ARMS


ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / "eval" / "runs"
PLAN = "docs/plans/subagent-cost.md"
PRICING = "eval/luna85/standard-usd.json"
GRADE_FILES = (
    "eval/luna85/child_cases.py",
    "eval/luna85/adaptive_cases.py",
    "eval/diagnostic_cases.py",
    "eval/luna85/development.py",
    "eval/luna85/episode.py",
    "eval/luna85/native.py",
    "eval/luna85/protocol.py",
    "eval/luna85/study.py",
    "eval/luna85/integrity.py",
    "eval/run.py",
    "eval/luna85/score.py",
    "eval/luna85/paired.py",
)
PRICING_FILES = ("eval/luna85/charges.py", PRICING)
SPLITS = {"pilot", "development", "final"}
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json_bytes(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def _relative(path: str) -> Path:
    candidate = (ROOT / path).resolve(strict=True)
    if not candidate.is_relative_to(ROOT) or not candidate.is_file():
        raise ValueError(f"Required project artifact is missing or outside the project: {path}")
    return candidate


def _run_directory(run: Path) -> Path:
    run_dir = Path(run).resolve(strict=True)
    if not run_dir.is_dir() or run_dir.parent != RUNS.resolve():
        raise ValueError("Run must be an existing direct child of eval/runs")
    return run_dir


def _validate_split(manifest_split, observed: set[str]) -> None:
    if isinstance(manifest_split, str):
        declared = {manifest_split}
    elif isinstance(manifest_split, list) and all(isinstance(value, str) for value in manifest_split):
        declared = set(manifest_split)
        if len(declared) != len(manifest_split):
            raise ValueError("Manifest split list must not contain duplicates")
    else:
        raise ValueError("Manifest split must be a split name or a list of split names")
    if not declared or declared != observed or not declared <= SPLITS:
        raise ValueError("Manifest split must match the scheduled pilot/development/final splits")


def _validate_inputs(run_dir: Path):
    required_run_files = ("manifest.json", "schedule.json", "controls.json")
    raw = {}
    for name in required_run_files:
        path = (run_dir / name).resolve(strict=True)
        if not path.is_relative_to(ROOT.resolve()) or not path.is_file():
            raise ValueError(f"Run artifact is missing or outside the project: {name}")
        raw[name] = path.read_bytes()
    manifest, schedule, controls = (json.loads(raw[name]) for name in required_run_files)
    if not isinstance(manifest, dict):
        raise ValueError("manifest.json must contain an object")
    revision = manifest.get("revision")
    if not isinstance(revision, str) or not revision.strip():
        raise ValueError("Manifest revision must be a non-empty string")
    if not isinstance(schedule, list) or not schedule:
        raise ValueError("schedule.json must contain assignments")
    if not isinstance(controls, dict) or controls.get("passed") is not True:
        raise ValueError("controls.json must have passed=true")
    if not isinstance(controls.get("records"), (dict, list)) or not controls["records"]:
        raise ValueError("controls.json must contain non-empty records")
    manifest_settings = manifest.get("settings", {})
    if not isinstance(manifest_settings, dict):
        raise ValueError("Manifest settings must be an object when present")

    ids = []
    by_family: dict[str, list[dict]] = defaultdict(list)
    models: dict[str, set[str]] = defaultdict(set)
    efforts: dict[str, set[str]] = defaultdict(set)
    for row in schedule:
        if not isinstance(row, dict):
            raise ValueError("Every assignment must be an object")
        for field in ("id", "family", "split", "arm", "model", "effort"):
            value = row.get(field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"Every assignment needs a non-empty {field}")
        if row["split"] not in SPLITS:
            raise ValueError(f"Unknown assignment split: {row['split']}")
        if row["arm"] not in ARMS:
            raise ValueError(f"Unknown assignment arm: {row['arm']}")
        ids.append(row["id"])
        by_family[row["family"]].append(row)
        models[row["arm"]].add(row["model"])
        efforts[row["arm"]].add(row["effort"])
    if len(ids) != len(set(ids)):
        raise ValueError("Assignment IDs must be unique")
    if manifest.get("scheduled_ids") != ids:
        raise ValueError("Manifest scheduled_ids must exactly match schedule order")
    observed_splits = {row["split"] for row in schedule}
    _validate_split(manifest.get("split"), observed_splits)
    for family, rows in by_family.items():
        if len(rows) != len(ARMS) or {row["arm"] for row in rows} != set(ARMS):
            raise ValueError(f"Family {family} must have one assignment in each arm")
        if len({row["split"] for row in rows}) != 1:
            raise ValueError(f"Family {family} must stay within one split")
    if set(models) != set(ARMS) or any(len(values) != 1 for values in models.values()):
        raise ValueError("Each arm must have exactly one effective model")
    if set(efforts) != set(ARMS) or any(len(values) != 1 for values in efforts.values()):
        raise ValueError("Each arm must have exactly one reasoning effort")
    price_card = json.loads(_relative(PRICING).read_bytes())
    priced_models = price_card.get("models") if isinstance(price_card, dict) else None
    if not isinstance(priced_models, dict) or not set().union(*models.values()) <= set(priced_models):
        raise ValueError("Every effective worker model must have a rate in the pinned price card")

    artifacts = [*required_run_files, PLAN, *GRADE_FILES, *PRICING_FILES]
    file_bytes = {name: (run_dir / name).read_bytes() if name in raw else _relative(name).read_bytes()
                  for name in artifacts}
    roster_rows = {
        arm: [row for row in schedule if row["arm"] == arm]
        for arm in ARMS
    }
    return manifest, schedule, controls, file_bytes, roster_rows, models, efforts


def _write_new(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def build(run: Path) -> dict:
    """Freeze one per-arm roster and checker packet for the validated run."""
    run_dir = _run_directory(run)
    manifest, schedule, controls, file_bytes, rosters, models, efforts = _validate_inputs(run_dir)
    output = run_dir / "integrity"
    output.mkdir(exist_ok=False)

    files: dict[str, str] = {}
    for name, content in file_bytes.items():
        relative = (Path("eval/runs") / run_dir.name / name).as_posix() if name in {
            "manifest.json", "schedule.json", "controls.json"
        } else name
        files[relative] = _sha256(content)

    result = {}
    # Count unique families by split, independent of the order of arm assignments.
    family_splits = {rows[0]["family"]: rows[0]["split"] for rows in
                     ([row for row in schedule if row["family"] == family]
                      for family in {row["family"] for row in schedule})}
    split_counts = Counter(family_splits.values())
    for arm in ARMS:
        arm_dir = output / arm
        arm_dir.mkdir(exist_ok=False)
        roster_path = (Path("eval/runs") / run_dir.name / "integrity" / arm / "roster.json").as_posix()
        packet_path = (Path("eval/runs") / run_dir.name / "integrity" / arm / "packet.json").as_posix()
        roster_bytes = _json_bytes(rosters[arm])
        _write_new(ROOT / roster_path, roster_bytes)
        packet_files = dict(files)
        packet_files[roster_path] = _sha256(roster_bytes)
        collection = {
            "roster": roster_path,
            "settings": {
                **manifest.get("settings", {}),
                "model": next(iter(models[arm])),
                "effort": next(iter(efforts[arm])),
            },
            "effective_model": next(iter(models[arm])),
        }
        # study_integrity's confirmatory design gate requires at least two splits.
        # A single-split packet still receives the explicit combined-triple checks above.
        if len(split_counts) > 1:
            collection["design"] = {
                "family_counts": dict(sorted(split_counts.items())),
                "levels": {"arm": [arm]},
                "control_evidence": [
                    (Path("eval/runs") / run_dir.name / "controls.json").as_posix()
                ],
            }
        packet = {
            "version": 1,
            "plan": PLAN,
            "files": packet_files,
            "collection": collection,
        }
        packet_bytes = _json_bytes(packet)
        _write_new(ROOT / packet_path, packet_bytes)
        result[arm] = {"packet": packet_path, "sha256": _sha256(packet_bytes)}
    return result


def verify(run: Path, packets: dict, checker: Path) -> dict:
    """Run the caller-supplied study_integrity.py with approved packet digests."""
    run_dir = _run_directory(run)
    checker_path = Path(checker).resolve(strict=True)
    if not checker_path.is_file():
        raise ValueError("Checker must be an existing file")
    if not isinstance(packets, dict) or set(packets) != set(ARMS):
        raise ValueError("Reviewed packet mapping must contain exactly the study arms")
    results = {}
    for arm in ARMS:
        record = packets[arm]
        if not isinstance(record, dict):
            raise ValueError(f"Reviewed {arm} packet record must be an object")
        packet = record.get("packet")
        digest = record.get("sha256")
        if (not isinstance(packet, str) or not packet.startswith("eval/runs/")
                or not isinstance(digest, str) or not _SHA256.fullmatch(digest)):
            raise ValueError(f"Reviewed {arm} packet path or digest is invalid")
        packet_path = (ROOT / packet).resolve(strict=True)
        if not packet_path.is_relative_to(run_dir / "integrity" / arm):
            raise ValueError(f"Reviewed {arm} packet is outside its frozen arm directory")
        completed = subprocess.run(
            [sys.executable, str(checker_path), str(ROOT), packet, digest],
            cwd=ROOT, text=True, capture_output=True, check=True,
        )
        try:
            result = json.loads(completed.stdout)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Checker returned invalid JSON for {arm}") from exc
        if not isinstance(result, dict) or type(result.get("frozen_artifacts")) is not int:
            raise ValueError(f"Checker returned an invalid result for {arm}")
        results[arm] = result
    return results
