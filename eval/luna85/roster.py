"""Offline, provisional curation for a sealed SWE-bench Pro task roster.

This module never dispatches a model. Its text heuristics are conservative triage,
not human task labels or evidence that an evaluation control is verified.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from pathlib import PurePosixPath

from eval.luna85.score import ARMS, ROOT, STRATA

SOURCE = ROOT / "eval/runs/swe-bench-pro-source"
SOURCE_REVISION = "66f92766bba642462d4bbe5479e83f91f9211862"
SOURCE_CHECKSUMS_SHA256 = "9d84f8507c89241d42d8b3ef911600a1ec75dbbb32687ce9b45b93318502c0bd"
DEV_PER_STRATUM = 3
FINAL_PER_STRATUM = 36
SCORECARD_PER_STRATUM = 12
ROSTER_VERSION = "luna85-roster-v1"

_WORD = re.compile(r"[a-z][a-z0-9_./+-]{1,}")
_ID = re.compile(r"instance_[A-Za-z0-9_.-]+__[A-Za-z0-9_.-]+")
_STOP = frozenset("""a an and are as at be been being by can could did do does for from had has have if in into is it its may more most not of on or our should than that the their them then there these this those to was were when where which while will with would""".split())
_HAZARDS = re.compile(
    r"\b(security|vulnerab(?:ility|le)|exploit|attack|attacker|malware|crypto(?:graphy)?|"
    r"authentication|authorization|permission|credential|secret|token theft|injection|"
    r"remote code|arbitrary code|privilege escalation|data exfiltration|delete all|"
    r"irreversible|production incident|payment|financial transaction)\b", re.I,
)
_STRATUM_TERMS = {
    "boundary": re.compile(r"\b(boundary|edge case|off.by.one|inclusive|exclusive|empty|null|none|zero|overflow|underflow|rounding|range|limit|invalid input|validation)\b", re.I),
    "state": re.compile(r"\b(state|persist|storage|cache|stale|replay|concurren|race|transaction|ordering|sequence|lifecycle|session|restore|resume|atomic|idempot)\w*\b", re.I),
    "compatibility": re.compile(r"\b(compatib|backward|backwards|legacy|migration|upgrade|deprecat|regression|api|schema|format|protocol|version|configur|parser)\w*\b", re.I),
}


class RosterError(ValueError):
    """A source, privacy, or curation precondition failed."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _canonical_file_sha256(path: Path) -> str:
    """Hash canonical LF text despite Windows autocrlf checkout conversion."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def verify_source(source: Path = SOURCE) -> dict:
    """Check the exact source revision and the checksums governing v2 data."""
    if not (source / ".git").exists():
        raise RosterError("source must be the pinned local Git checkout")
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=source, text=True).strip()
    dirty = subprocess.check_output(["git", "status", "--porcelain"], cwd=source, text=True).strip()
    if revision != SOURCE_REVISION or dirty:
        raise RosterError("source revision differs from the pinned clean checkout")
    checksums = source / "v2" / "SHA256SUMS"
    sums_digest = _canonical_file_sha256(checksums)
    if sums_digest != SOURCE_CHECKSUMS_SHA256:
        raise RosterError("source checksum index digest mismatch")
    entries = {}
    for line in checksums.read_text(encoding="utf-8").splitlines():
        fields = line.split("  ", 1)
        if len(fields) != 2 or not re.fullmatch(r"[0-9a-f]{64}", fields[0]):
            raise RosterError("malformed source checksum index")
        entries[fields[1]] = fields[0]
    task_root = source / "v2" / "tasks"
    task_dirs = sorted(p for p in task_root.iterdir() if p.is_dir())
    if len(task_dirs) != 642:
        raise RosterError("expected 642 v2 task directories")
    for task_dir in task_dirs:
        rel = f"tasks/{task_dir.name}/instruction.md"
        expected = entries.get(rel)
        if not expected or _canonical_file_sha256(task_dir / "instruction.md") != expected:
            raise RosterError("task instruction hash missing or mismatched")
    return {"revision": revision, "checksums_sha256": sums_digest,
            "task_count": len(task_dirs), "instruction_hashes_verified": len(task_dirs)}


def _tracked_paths(root: Path) -> list[Path]:
    raw = subprocess.check_output(["git", "ls-files", "-z", "eval"], cwd=root)
    return [root / item.decode("utf-8", "surrogateescape") for item in raw.split(b"\0") if item]


def exposed_ids(root: Path = ROOT) -> set[str]:
    """Collect public IDs from tracked eval artifacts, never untracked run output."""
    found: set[str] = set()
    for path in _tracked_paths(root):
        if path.suffix.lower() not in {".json", ".jsonl", ".tsv", ".csv", ".txt", ".md"}:
            continue
        try:
            content = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        found.update(_ID.findall(content))
        if path.name == "swe_tasks.json":
            try:
                rows = json.loads(content)
                found.update(str(row["id"]) for row in rows if isinstance(row, dict) and row.get("id"))
            except (ValueError, TypeError):
                pass
    return found


def _tokens(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in _STOP and len(w) > 2}


def _task_family(task_id: str, tokens: set[str]) -> str:
    """Stable semantic family proxy: repository plus the issue's informative terms."""
    repository = task_id.split("-", 1)[0]
    informative = sorted(tokens)
    return repository + ":" + " ".join(informative[:18])


def _stratum(text: str) -> str:
    """Return the strongest lexical label, or empty when none matches."""
    matches = [(len(regex.findall(text)), stratum) for stratum, regex in _STRATUM_TERMS.items()]
    count, selected = max(matches)
    return selected if count else ""


def _production_modules(patch: str) -> set[str]:
    """Read module identities from gold-patch file headers, excluding tests/docs."""
    modules = set()
    ignored = {"test", "tests", "testing", "spec", "specs", "docs", "doc", "documentation"}
    roots = {"src", "lib", "app", "pkg", "packages"}
    for line in patch.splitlines():
        if not line.startswith("diff --git a/"):
            continue
        rel = line[len("diff --git a/"):].split(" b/", 1)[0]
        path = PurePosixPath(rel)
        parts = list(path.parts)
        if not parts or ignored.intersection(part.lower() for part in parts):
            continue
        if path.suffix.lower() in {".md", ".rst", ".txt", ".adoc"}:
            continue
        while len(parts) > 1 and parts[0].lower() in roots:
            parts.pop(0)
        stem = Path(parts[-1]).stem
        module_parts = parts[:-1] or [stem]
        if module_parts:
            modules.add("/".join(module_parts).casefold())
    return modules


def _similarity(left: set[str], right: set[str]) -> float:
    union = left | right
    return len(left & right) / len(union) if union else 1.0


def _load_tasks(source: Path) -> list[dict]:
    checksum_entries = {}
    for line in (source / "v2" / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        digest, rel = line.split("  ", 1)
        checksum_entries[rel] = digest
    result = []
    for directory in sorted((source / "v2" / "tasks").iterdir()):
        if not directory.is_dir():
            continue
        text = (directory / "instruction.md").read_text(encoding="utf-8")
        patch_path = directory / "solution" / "gold_patch.diff"
        patch_rel = f"tasks/{directory.name}/solution/gold_patch.diff"
        if _canonical_file_sha256(patch_path) != checksum_entries.get(patch_rel):
            raise RosterError("gold patch hash missing or mismatched")
        modules = _production_modules(patch_path.read_text(encoding="utf-8", errors="replace"))
        tokens = _tokens(text)
        result.append({"id": directory.name, "repository": directory.name.split("-", 1)[0],
                       "instruction": text, "tokens": tokens,
                       "family": _task_family(directory.name, tokens),
                       "module_count": len(modules), "lexical_stratum": _stratum(text)})
    return result


def _salt_bytes(salt_file: Path, participant_dirs: list[Path]) -> bytes:
    resolved = salt_file.resolve(strict=True)
    for folder in participant_dirs:
        target = folder.resolve()
        if target == resolved.parent or target in resolved.parents:
            raise RosterError("salt must be stored outside participant directories")
    if resolved.stat().st_size < 32:
        raise RosterError("salt file must contain at least 32 bytes")
    return resolved.read_bytes()


def _eligible_tasks(tasks: list[dict], prior_ids: set[str]) -> tuple[list[dict], Counter]:
    excluded = Counter()
    eligible = []
    seen_text: list[set[str]] = []
    known_families: set[str] = set()
    source_by_id = {task["id"]: task for task in tasks}
    prior_signatures = [source_by_id[task_id] for task_id in sorted(prior_ids) if task_id in source_by_id]
    for task in tasks:
        if task["id"] in prior_ids:
            excluded["previously_exposed"] += 1
            continue
        if any(task["family"] == old["family"] for old in prior_signatures):
            excluded["prior_task_family_overlap"] += 1
            continue
        if _HAZARDS.search(task["instruction"]):
            excluded["hazard_or_security"] += 1
            continue
        if not task["tokens"]:
            excluded["empty_text"] += 1
            continue
        if task["family"] in known_families:
            excluded["task_family_overlap"] += 1
            continue
        if any(_similarity(task["tokens"], old["tokens"]) >= 0.72 for old in prior_signatures):
            excluded["prior_near_duplicate"] += 1
            continue
        if any(_similarity(task["tokens"], other) >= 0.72 for other in seen_text):
            excluded["near_duplicate"] += 1
            continue
        known_families.add(task["family"])
        seen_text.append(task["tokens"])
        eligible.append(task)
    return eligible, excluded


def _select(tasks: list[dict], salt: bytes, prior_ids: set[str]) -> tuple[list[dict], dict]:
    eligible, excluded = _eligible_tasks(tasks, prior_ids)

    # HMAC-derived ordering prevents a public fixed seed from revealing the holdout.
    keyed = {}
    for task in eligible:
        keyed[task["id"]] = hmac.new(salt, task["id"].encode(), hashlib.sha256).digest()
    selected: list[dict] = []
    counts = Counter()
    need = DEV_PER_STRATUM + FINAL_PER_STRATUM
    reserved: set[str] = set()
    lexical = STRATA[:-1]
    for stratum in lexical:
        cohort = sorted((t for t in eligible if t.get("lexical_stratum", t.get("stratum")) == stratum),
                        key=lambda t: keyed[t["id"]])
        counts[stratum] = len(cohort)
        if len(cohort) > need:
            chosen = cohort[:need]
            selected.extend({**task, "selected_stratum": stratum} for task in chosen)
            reserved.update(task["id"] for task in chosen)
    cross = sorted((t for t in eligible if t["id"] not in reserved and
                    (t.get("module_count", 0) >= 2 or t.get("stratum") == "cross-module")),
                   key=lambda t: keyed[t["id"]])
    counts["cross-module"] = len(cross)
    if len(cross) > need:
        selected.extend({**task, "selected_stratum": "cross-module"} for task in cross[:need])
    short = {s: max(0, need + 1 - counts[s]) for s in STRATA}
    return selected, {"eligible_by_stratum": dict(counts), "shortfall_by_stratum": short,
                      "excluded": dict(excluded), "eligible_count": len(eligible),
                      "selection_possible": not any(short.values())}


def _permutations(salt: bytes) -> list[tuple[str, ...]]:
    """Return all arm orders in a deterministic, salt-keyed schedule."""
    from itertools import permutations

    choices = list(permutations(ARMS))
    return sorted(choices, key=lambda order: hmac.new(salt, ("order:" + ":".join(order)).encode(), hashlib.sha256).digest())


def build_roster(source: Path, root: Path, salt_file: Path, private_dir: Path,
                 public_commitment: Path) -> tuple[dict, dict]:
    """Write provisional private mapping and a public, identity-free commitment."""
    if private_dir.exists() or public_commitment.exists():
        raise RosterError("refusing to overwrite existing roster output")
    if private_dir.resolve() == public_commitment.resolve() or private_dir.resolve() in public_commitment.resolve().parents:
        raise RosterError("public commitment must not be inside the private roster directory")
    salt = _salt_bytes(salt_file, [private_dir, public_commitment.parent])
    source_info = verify_source(source)
    tasks = _load_tasks(source)
    selected, report = _select(tasks, salt, exposed_ids(root))
    private_dir.mkdir(parents=True, exist_ok=True)
    public_commitment.parent.mkdir(parents=True, exist_ok=True)
    if not report["selection_possible"]:
        summary = {"status": "INSUFFICIENT_ELIGIBLE_POOL", **report,
                   "source": source_info, "review_required": True}
        (private_dir / "provisional-roster.json").write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
        public_commitment.write_text(json.dumps({"status": summary["status"],
            "eligible_by_stratum": report["eligible_by_stratum"],
            "shortfall_by_stratum": report["shortfall_by_stratum"],
            "source_revision": source_info["revision"]}, indent=2, sort_keys=True), encoding="utf-8")
        return summary, {"status": summary["status"]}

    by_stratum = {s: sorted((t for t in selected if t["selected_stratum"] == s),
                            key=lambda t: hmac.new(salt, t["id"].encode(), hashlib.sha256).digest()) for s in STRATA}
    development, final = [], []
    for stratum in STRATA:
        cohort = by_stratum[stratum]
        development.extend((stratum, task) for task in cohort[:DEV_PER_STRATUM])
        final.extend((stratum, task) for task in cohort[DEV_PER_STRATUM:])

    schedule = _permutations(salt)

    def make_row(split: str, stratum: str, task: dict, index: int) -> dict:
        pseudonym = hmac.new(salt, f"family:{task['id']}".encode(), hashlib.sha256).hexdigest()
        row = {"blind_family": pseudonym, "split": split, "stratum": stratum,
               "arms": list(schedule[index % len(schedule)])}
        if split == "final":
            row["scorecard_subset"] = index < SCORECARD_PER_STRATUM
        return {**row, "task_id": task["id"], "repository": task["repository"],
                "family_fingerprint": task["family"]}

    rows = []
    for index, (stratum, task) in enumerate(development):
        rows.append(make_row("development", stratum, task, index))
    final_index = Counter()
    for stratum, task in final:
        rows.append(make_row("final", stratum, task, final_index[stratum]))
        final_index[stratum] += 1
    roster = {"version": ROSTER_VERSION, "status": "PROVISIONAL_REQUIRES_PRIVATE_REVIEW",
              "source": source_info, "selection": report, "review_required": [
                  "private task labels", "eligibility and autonomous repair scope",
                  "task-family and near-duplicate decisions", "controls and collection readiness"],
              "development_per_stratum": DEV_PER_STRATUM,
              "final_per_stratum": FINAL_PER_STRATUM,
              "scorecard_subset_per_stratum": SCORECARD_PER_STRATUM,
              "arms": list(ARMS), "assignments": rows}
    private_path = private_dir / "provisional-roster.json"
    private_path.write_text(json.dumps(roster, indent=2, sort_keys=True), encoding="utf-8")
    try:
        os.chmod(private_path, 0o600)
    except OSError:
        pass
    commitment = {"version": ROSTER_VERSION, "status": roster["status"],
                  "private_roster_sha256": _sha256(private_path),
                  "source_revision": source_info["revision"],
                  "counts": {"development": len(development), "final": len(final),
                             "scorecard_subset": len(STRATA) * SCORECARD_PER_STRATUM,
                             "per_stratum": {"development": DEV_PER_STRATUM,
                                             "final": FINAL_PER_STRATUM,
                                             "scorecard_subset": SCORECARD_PER_STRATUM}},
                  "arms": list(ARMS), "review_required": True}
    public_commitment.write_text(json.dumps(commitment, indent=2, sort_keys=True), encoding="utf-8")
    return roster, commitment


def inventory(source: Path, root: Path) -> dict:
    """Return aggregate counts only. Task and repository identities are omitted."""
    source_info = verify_source(source)
    tasks = _load_tasks(source)
    eligible, excluded = _eligible_tasks(tasks, exposed_ids(root))
    need = DEV_PER_STRATUM + FINAL_PER_STRATUM
    lexical = {stratum: sum(task.get("lexical_stratum", task.get("stratum")) == stratum for task in eligible)
               for stratum in STRATA[:-1]}
    cross_candidates = sum(task.get("module_count", 0) >= 2 or task.get("stratum") == "cross-module" for task in eligible)
    cross_lower_bound = max(0, cross_candidates - need * len(STRATA[:-1]))
    strict_shortfall = {stratum: max(0, need + 1 - count) for stratum, count in lexical.items()}
    strict_shortfall["cross-module"] = max(0, need + 1 - cross_lower_bound)
    return {"source": source_info, "candidate_count": len(tasks), "provisional_eligible_count": len(eligible),
            "eligible_by_stratum": {**lexical, "cross-module_candidates_before_lexical_draw": cross_candidates},
            "cross_module_minimum_after_lexical_reservations": cross_lower_bound,
            "shortfall_by_stratum": strict_shortfall,
            "excluded_counts": dict(excluded),
            "selection_possible": not any(strict_shortfall.values()),
            "selection_method": "conservative aggregate bound; no salted draw performed",
            "identity_output": False, "review_required": True}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    inv = sub.add_parser("inventory", help="count-only private-source inventory")
    inv.add_argument("--source", type=Path, default=SOURCE)
    inv.add_argument("--root", type=Path, default=ROOT)
    create = sub.add_parser("create", help="write provisional private roster and blinded commitment")
    create.add_argument("--source", type=Path, default=SOURCE)
    create.add_argument("--root", type=Path, default=ROOT)
    create.add_argument("--salt-file", type=Path, required=True)
    create.add_argument("--private-dir", type=Path, required=True)
    create.add_argument("--public-commitment", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        result = inventory(args.source, args.root) if args.command == "inventory" else build_roster(
            args.source, args.root, args.salt_file, args.private_dir, args.public_commitment)[1]
    except (RosterError, OSError, subprocess.CalledProcessError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
    return 0 if result.get("selection_possible", result.get("status") != "INSUFFICIENT_ELIGIBLE_POOL") else 3


if __name__ == "__main__":
    raise SystemExit(main())
