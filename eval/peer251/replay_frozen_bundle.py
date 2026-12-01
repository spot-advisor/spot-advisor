"""Reconstruct exact frozen bytes in a temporary root and run the R&D integrity checker."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tarfile
import tempfile


def safe_path(root: Path, name: str) -> Path:
    path = PurePosixPath(name)
    if (
        not path.parts
        or path.is_absolute()
        or ".." in path.parts
        or "\\" in name
        or any(":" in part for part in path.parts)
    ):
        raise ValueError("Unsafe bundle path")
    target = root.joinpath(*path.parts)
    if not target.resolve().is_relative_to(root.resolve()):
        raise ValueError("Bundle path is outside the temporary root")
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path, help="Path to frozen-inputs.json")
    parser.add_argument(
        "--checker",
        type=Path,
        required=True,
        help="Path to rd-workflow/scripts/study_integrity.py",
    )
    args = parser.parse_args()
    record = json.loads(args.record.read_bytes())
    bundle_name = record["bundle"]
    if not isinstance(bundle_name, str) or Path(bundle_name).name != bundle_name:
        raise ValueError("Expected a local bundle filename")
    bundle = args.record.parent / bundle_name
    if hashlib.sha256(bundle.read_bytes()).hexdigest() != record["bundle_sha256"]:
        raise ValueError("Frozen bundle checksum mismatch")
    checker = args.checker.resolve(strict=True)
    checks = []
    with tempfile.TemporaryDirectory(prefix="spot-frozen-replay-") as tmp:
        root = Path(tmp)
        seen = set()
        total = 0
        with tarfile.open(bundle, "r:gz") as tar:
            for member in tar:
                path = PurePosixPath(member.name)
                name = path.as_posix()
                if (
                    not member.isfile()
                    or not path.parts
                    or path.is_absolute()
                    or ".." in path.parts
                    or "\\" in member.name
                    or any(":" in part for part in path.parts)
                    or name in seen
                    or member.size > 10_000_000
                ):
                    raise ValueError("Unsafe or duplicate bundle member")
                seen.add(name)
                total += member.size
                if total > 100_000_000 or len(seen) > 2_000:
                    raise ValueError("Frozen bundle is too large")
                target = safe_path(root, member.name)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(tar.extractfile(member).read())
        if len(seen) != record["files"]:
            raise ValueError("Bundle member count differs from its record")
        for packet, expected in record["packets"].items():
            packet_file = safe_path(root, packet)
            approval = json.loads((packet_file.parent / "approval.json").read_bytes())
            approved = list(approval.get("packets_sha256", {}).values()) or [
                approval.get("packet_sha256")
            ]
            if approval.get("verdict") != "ACCEPT" or expected not in approved:
                raise ValueError("Packet does not have the recorded accepting verdict")
            command = [sys.executable, "-B", str(checker), str(root), packet, expected]
            run = record.get("runs", {}).get(packet)
            if run:
                command += [
                    "--run",
                    str(safe_path(root, run["run"])),
                    "--receipts",
                    str(safe_path(root, run["receipts"])),
                ]
            proc = subprocess.run(command, capture_output=True, encoding="utf-8")
            if proc.returncode:
                raise ValueError("R&D integrity check failed: " + proc.stderr.strip())
            checks.append(
                {"packet": packet, "packet_sha256": expected, **json.loads(proc.stdout)}
            )
    print(
        json.dumps(
            {
                "bundle_sha256": record["bundle_sha256"],
                "packets": len(checks),
                "checks": checks,
            }
        )
    )


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, tarfile.TarError) as exc:
        print(f"Cannot replay frozen bundle: {exc}", file=sys.stderr)
        raise SystemExit(1)
