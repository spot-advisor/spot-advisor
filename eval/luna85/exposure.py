"""Private contamination check. Only aggregate verdicts and commitments leave this process."""

import argparse
import gzip
import hashlib
import io
import json
import os
import re
import subprocess
import tarfile
import zipfile
from collections import Counter
from itertools import combinations, product
from pathlib import Path

from eval.luna85 import roster
from eval.luna85.protocol import ROOT, load, save, schedule, sha

_DATA = {".json", ".jsonl", ".ndjson", ".csv", ".tsv"}
_EXCLUDE = {".git", ".tmp", ".venv", "__pycache__", "node_modules", "home", ".codex", ".claude",
            ".agents", "plugins", "codex-home", "vendor", "appdata", "bin"}
_PRIVATE = {"auth.json", "credentials.json", "secrets.json", "config.json", "settings.json"}
# Documented as a preliminary inventory in the 2.5.1 fresh confirmation plan.
# A different index or even one changed row is ordinary history until reviewed.
_TITLE_INDEX = "ff2e883259911c51d755f6cb0480f06519cd999434d4f7a4af00e2144b2d3724"
_MAX = 128 * 1024 * 1024
_ID = re.compile(rb"instance_[\w.-]+__[\w.-]+")
_BASE = re.compile(r"^(instance_.+?)-([a-f0-9]{40})(?:-|$)")


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _records(name, raw):
    """Read structured evidence in memory. No archive member is extracted to the filesystem."""
    def relevant(filename):
        return Path(filename).suffix.lower() in _DATA and Path(filename).name.lower() not in _PRIVATE

    if relevant(name):
        yield raw
    elif name.lower().endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            allowance = _MAX
            for member in archive.infolist():
                yield member.filename.encode("utf8")
                if not relevant(member.filename):
                    continue
                allowance -= member.file_size
                if allowance < 0:
                    raise ValueError("Archive too large")
                yield archive.read(member)
    elif name.lower().endswith((".tar.gz", ".tgz")):
        with gzip.open(io.BytesIO(raw)) as stream:
            data = stream.read(_MAX + 1)
        if len(data) > _MAX:
            raise ValueError("Archive too large")
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
            allowance = _MAX
            for member in archive:
                yield member.name.encode("utf8")
                if member.isfile() and relevant(member.name):
                    allowance -= member.size
                    if allowance < 0:
                        raise ValueError("Archive too large")
                    yield archive.extractfile(member).read()
    elif name.lower().endswith(".gz"):
        with gzip.open(io.BytesIO(raw)) as stream:
            data = stream.read(_MAX + 1)
        if len(data) > _MAX:
            raise ValueError("Compressed file too large")
        yield data


def run_roots():
    """Discover only ignored run directories in linked worktrees of this repository."""
    result = subprocess.check_output(["git", "-C", str(ROOT), "worktree", "list", "--porcelain", "-z"])
    roots = [Path(os.fsdecode(line[9:])) / "eval/runs"
             for line in result.split(b"\0") if line.startswith(b"worktree ")]
    return {root for root in roots if root.is_dir() or not root.parent.parent.is_dir()}


def _extended(path):
    # Historical Windows test sandboxes can exceed MAX_PATH.
    absolute = str(path.absolute())
    if os.name == "nt" and not absolute.startswith("\\\\"):
        return Path("\\\\?\\" + absolute)
    return path


def _redirected(path):
    return path.is_symlink() or getattr(os.path, "isjunction", lambda _: False)(path)


def _is_source_directory(here, files):
    """Distinguish an independently verified reference mirror from an assignment directory."""
    if (here.name != "v2" or "SHA256SUMS" not in files or "hard51_ids.txt" not in files
            or not (here.parent / ".git").exists()):
        return False
    try:
        # Git runs against the regular checkout path, not an extended Win32 path.
        root = here.parent.resolve()
        return (roster.verify_source(root)["task_count"] == 642 and len(roster._load_tasks(root)) == 642)
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def _directory_manifest(mirror):
    raw = subprocess.check_output(["git", "-C", str(mirror.resolve()), "ls-tree", "-r", "-d",
                                   "--name-only", "-z", roster.SOURCE_REVISION])
    return {mirror / os.fsdecode(rel) for rel in raw.split(b"\0") if rel}


def _official_input(path, mirrors, raw):
    for mirror in mirrors:
        if path.is_relative_to(mirror):
            rel = path.relative_to(mirror).as_posix()
            blob = subprocess.run(["git", "-C", str(mirror.resolve()), "show",
                                   roster.SOURCE_REVISION + ":" + rel], capture_output=True)
            return blob.returncode == 0 and blob.stdout.replace(b"\r\n", b"\n") == raw.replace(b"\r\n", b"\n")
    return False


def _titles(raw, tasks):
    rows = json.loads(raw)
    if len(rows) != 508 or any(set(row) != {"id", "title", "repo"} or row["id"] not in tasks
                              or not row["title"].strip() or row["repo"] not in row["id"]
                              or row["title"] not in tasks[row["id"]]["instruction"] for row in rows):
        raise ValueError("Candidate inventory could not be verified")
    ids = {r["id"] for r in rows}
    if len(ids) != len(rows):
        raise ValueError("Duplicate inventory rows")
    return ids


def private_history(roots, known, *, tasks=None, inventories=None):
    matches, ledger, mirrors = set(), [], set()
    reference_dirs = set()
    issues = Counter()
    counts = Counter()

    def inspect(raw):
        matches.update(m.group().decode("ascii") for m in _ID.finditer(raw))

    def unreadable(_):
        issues["unreadable_directory"] += 1

    for root in sorted(set(roots)):
        if not root.is_dir() or _redirected(root):
            issues["missing_or_redirected_root"] += 1
            continue
        counts["roots"] += 1
        for here, dirs, files in os.walk(_extended(root), onerror=unreadable):
            here = Path(here)
            if "v2" in dirs and not _redirected(here / "v2"):
                meta = here / "v2"
                if _is_source_directory(meta, [f.name for f in meta.iterdir() if f.is_file()]):
                    mirrors.add(here)
                    reference_dirs.update(_directory_manifest(here))
                    counts["verified_source_mirrors"] += 1
            dirs[:] = [d for d in dirs if d.lower() not in _EXCLUDE]
            for d in dirs.copy():
                if _redirected(here / d):
                    dirs.remove(d)
                    issues["redirected_directory"] += 1
                elif here / d not in reference_dirs:
                    # Still descend through the versioned directories to catch untracked run records.
                    inspect(os.fsencode(d))
            for name in files:
                path = here / name
                if path.suffix.lower() not in _DATA | {".zip", ".gz", ".tgz"} or name.lower() in _PRIVATE:
                    continue
                inspect(os.fsencode(name))
                try:
                    if path.is_symlink() or path.stat().st_size > _MAX:
                        raise ValueError("Cannot safely read source")
                    raw = path.read_bytes()
                    digest = hashlib.sha256(raw).hexdigest()
                    ledger.append(digest)
                    counts["files"] += 1
                    if digest == _TITLE_INDEX and tasks is not None and inventories is not None:
                        inventories.update(_titles(raw, tasks))
                        counts["verified_inventory_files"] += 1
                    elif mirrors and _official_input(path, mirrors, raw):
                        counts["git_matched_reference_files"] += 1
                    else:
                        for data in _records(name, raw):
                            inspect(data)
                except (OSError, EOFError, tarfile.TarError, zipfile.BadZipFile, ValueError, RuntimeError):
                    issues["unreadable_file"] += 1
    found = matches & known
    if not found:
        issues["missing_task_history"] += 1
    return found, {"counts": dict(counts), "gaps": dict(issues), "corpus_sha256": _digest(sorted(ledger)),
                   "observed_ids_sha256": _digest(sorted(found)), "unique_task_count": len(found)}


def _base(task_id):
    match = _BASE.match(task_id)
    if not match:
        raise ValueError("Unrecognized family key")
    return match.groups()


def compare(selected, previous, tasks):
    """Join IDs and independently compare repository/base collisions, family and text overlap."""
    counts = Counter()
    for key, pairs in (("prior", product(selected, previous)), ("within", combinations(selected, 2))):
        for left, right in pairs:
            a, b = tasks[left], tasks[right]
            if left == right:
                counts[key + "_exact"] += 1
            elif _base(left) == _base(right):
                counts[key + "_same_base"] += 1
            elif a["family"] == b["family"]:
                counts[key + "_same_family"] += 1
            elif roster._similarity(a["tokens"], b["tokens"]) >= 0.72:
                counts[key + "_similar"] += 1
    return dict(sorted(counts.items()))


def rules_digest():
    return _digest([sha(Path(__file__)), sha(Path(roster.__file__))])


def audit(source, sealed, commitment, roots):
    public = load(commitment)
    if sha(sealed) != public["private_roster_sha256"]:
        raise ValueError("Sealed roster digest differs")
    private = load(sealed)
    source_info = roster.verify_source(source)
    if private["source"] != source_info or public["source_revision"] != source_info["revision"]:
        raise ValueError("Source differs")
    for split in ("development", "final"):
        schedule(split, private)
    tasks = {t["id"]: t for t in roster._load_tasks(source)}
    previous = roster.exposed_ids() & tasks.keys()
    titles = set()
    history, inventory = private_history(roots, tasks.keys(), tasks=tasks, inventories=titles)
    if not titles:
        inventory["gaps"]["known_candidate_inventory_missing"] = 1
    selected = []
    for row in private["assignments"]:
        task = tasks[row["task_id"]]
        if row["family_fingerprint"] != task["family"] or row["repository"] != task["repository"]:
            raise ValueError("Family identity mismatch")
        if row["stratum"] == "cross-module":
            valid = task["module_count"] >= 2
        else:
            valid = task["lexical_stratum"] == row["stratum"]
        if not valid or roster._HAZARDS.search(task["instruction"]):
            raise ValueError("Provisional eligibility changed")
        selected.append(row["task_id"])
    if len(selected) != 156 or len(set(selected)) != len(selected):
        raise ValueError("Unexpected family count")
    flags = compare(selected, previous | history, tasks)
    status = "overlap" if flags else ("inconclusive" if inventory["gaps"] or not previous
                                      else "no_overlap_in_observed_history")
    matches = {split: sum(row["task_id"] in titles for row in private["assignments"] if row["split"] == split)
               for split in ("development", "final")}
    if not flags and titles.intersection(selected):
        status = "inconclusive"
    return {"status": status, "source_revision": source_info["revision"], "private_roster_sha256": sha(sealed),
            "source_checksums_sha256": source_info["checksums_sha256"],
            "rules_sha256": rules_digest(),
            "public_count": len(previous), "public_ids_sha256": _digest(sorted(previous)),
            "private_history": inventory, "additional_observed": len(history - previous),
            "checked_families": len(selected), "workload_collisions": flags,
            "title_inventory": {"sha256": _TITLE_INDEX if titles else None, "rows": len(titles),
                                "matches_by_split": matches, "possible_exposure_unresolved": any(matches.values())},
            "scope": "Observed structured history only. No inference about deleted, unmounted or unobserved work.",
            "semantic_review_pending": True, "study_authorized": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--roster", type=Path, required=True)
    parser.add_argument("--commitment", type=Path, required=True)
    parser.add_argument("--history", type=Path, action="append", default=[])
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        result = audit(args.source, args.roster, args.commitment, run_roots() | set(args.history))
        if args.output:
            save(args.output, result)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError):
        parser.exit(2, "Inconclusive. Check the sealed inputs and source privately.\n")
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "no_overlap_in_observed_history" else 2


if __name__ == "__main__":
    raise SystemExit(main())
