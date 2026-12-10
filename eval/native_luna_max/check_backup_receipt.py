"""Post-hoc caller check for JSON receipts when an existing registration is backed up."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def check(checkout):
    installer = checkout.resolve() / "integrations" / "codex" / "install.py"
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        home = root / "relative-home"
        home.mkdir()
        advisor = root / "advisor.py"
        advisor.write_text("# Installer dependency fixture\n", encoding="utf-8")
        previous = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "previous"}]}]}}
        (home / "hooks.json").write_text(json.dumps(previous), encoding="utf-8")
        result = subprocess.run(
            [sys.executable, "-B", str(installer), "--codex-home", home.name, "--advisor",
             str(advisor), "--advisor-only", "--json"],
            cwd=root, capture_output=True, text=True, check=True, timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        receipt = json.loads(result.stdout)
        assert receipt["status"] == "installed"
        assert Path(receipt["hooks_path"]) == home / "hooks.json"
        backups = list((home / "hooks" / "spot_advisor" / "backups").glob("*/hooks.json"))
        assert any(json.loads(path.read_bytes()) == previous for path in backups)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    check(parser.parse_args().checkout)
    print("Backup preserved and exactly one valid installation receipt returned.")
