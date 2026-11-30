"""Run a completed study's registered source after the working candidate advances."""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


def archived_command(archive_dir, bank, operation):
    report = json.loads((archive_dir / "report.json").read_bytes())
    evidence = archive_dir / "evidence.zip"
    if hashlib.sha256(evidence.read_bytes()).hexdigest() != report["archive_sha256"]:
        raise ValueError("Study evidence checksum mismatch.")
    registration = json.loads((bank / "registration.json").read_bytes())
    sources = registration["source_sha256_lf"]
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(evidence) as archive:
        root = Path(tmp).resolve()
        name = "eval/tier25/registration.json"
        if json.loads(archive.read("_registered/" + name)) != registration:
            raise ValueError("Archived study registration differs from the local registration.")
        files = list(sources) + [name]
        files.extend("eval/tier25/screens/" + key + ".png" for key in registration["stimuli_sha256"]
                     if "_registered/eval/tier25/screens/" + key + ".png" in archive.namelist())
        for relative in files:
            target = (root / relative).resolve()
            if not target.is_relative_to(root):
                raise ValueError("Invalid path in study registration.")
            raw = archive.read("_registered/" + relative)
            if relative in sources and hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest() != sources[relative]:
                raise ValueError(f"Registered source checksum mismatch for {relative}.")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        dest = root / "eval/results" / registration["study"]
        dest.mkdir(parents=True)
        for path in (evidence, archive_dir / "report.json"):
            shutil.copyfile(path, dest / path.name)
        return subprocess.run([sys.executable, "-B", str(root / "eval/tier25/run.py"), operation], cwd=root).returncode
