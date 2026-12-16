"""Install the bundled skill into a specific host location, retaining the previous copy."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile


IGNORED_NAMES = ("__pycache__", "*.pyc")
CHUNK_SIZE = 65536
REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


def _is_reparse_point(path):
    attributes = getattr(path.lstat(), "st_file_attributes", 0)
    return bool(attributes & REPARSE_POINT)


def _scan_tree(root, ignore_generated=False):
    """Map every relative path under root to its kind, refusing unsafe entries."""
    matcher = shutil.ignore_patterns(*IGNORED_NAMES) if ignore_generated else None
    entries = {}
    pending = [root]
    while pending:
        current = pending.pop()
        names = sorted(os.listdir(current))
        skipped = matcher(str(current), names) if matcher else set()
        for name in names:
            if name in skipped:
                continue
            path = current / name
            if path.is_symlink() or _is_reparse_point(path):
                raise OSError(f"unsafe entry: {path}")
            relative = path.relative_to(root).as_posix()
            if path.is_dir():
                entries[relative] = "dir"
                pending.append(path)
            elif path.is_file():
                entries[relative] = "file"
            else:
                raise OSError(f"unsupported entry: {path}")
    return entries


def _same_bytes(left, right):
    if left.stat().st_size != right.stat().st_size:
        return False
    with left.open("rb") as first, right.open("rb") as second:
        while True:
            head = first.read(CHUNK_SIZE)
            tail = second.read(CHUNK_SIZE)
            if head != tail:
                return False
            if not head:
                return True


def _already_installed(source, destination):
    """True when the destination already holds exactly the tree copytree copies."""
    try:
        # copytree's ignore rules apply to the source only; anything extra in the
        # destination is a difference that a reinstall would remove.
        intended = _scan_tree(source, ignore_generated=True)
        present = _scan_tree(destination)
        if intended.keys() != present.keys():
            return False
        for relative, kind in intended.items():
            if present[relative] != kind:
                return False
        for relative, kind in intended.items():
            if kind == "file" and not _same_bytes(
                source / relative, destination / relative
            ):
                return False
    except (OSError, ValueError):
        return False
    return True


def install(destination, source):
    if destination.name != "advisor" or destination.is_symlink():
        raise ValueError(
            "Choose an advisor skill directory, for example .agents/skills/advisor."
        )
    source = source.resolve(strict=True)
    if not all(
        (source / name).is_file() for name in ("SKILL.md", "scripts/ask_expert.py")
    ):
        raise ValueError("The selected source is missing the advisor skill or caller.")
    destination = destination.resolve()
    if (
        source == destination
        or source.is_relative_to(destination)
        or destination.is_relative_to(source)
    ):
        raise ValueError("Source and installation must be separate directories.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and _already_installed(source, destination):
        return {"installed": str(destination), "previous": None}
    backup = None
    with tempfile.TemporaryDirectory(
        dir=destination.parent, prefix=".install-advisor-"
    ) as staging:
        staged = Path(staging) / "advisor"
        shutil.copytree(source, staged, ignore=shutil.ignore_patterns(*IGNORED_NAMES))
        if destination.exists():
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            # Backups live outside the host's skill discovery directory.
            backups = destination.parent.parent / "advisor-backups"
            backups.mkdir(exist_ok=True)
            backup = backups / stamp
            destination.rename(backup)
        try:
            staged.rename(destination)
        except OSError:
            if backup and not destination.exists():
                backup.rename(destination)
            raise
    return {"installed": str(destination), "previous": str(backup) if backup else None}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument(
        "--restore-from", type=Path, help="Reinstall a previously saved copy."
    )
    args = parser.parse_args()
    source = args.restore_from or Path(__file__).resolve().parents[1] / "skills/advisor"
    print(json.dumps(install(args.destination, source)))
