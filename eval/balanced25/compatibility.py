"""Check the original CLI contract and the counterfactual blanket default against the same frozen tests."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from run import ADVISOR, BASE, ROOT


def check(force_profile):
    with tempfile.TemporaryDirectory(prefix="spot25-compat-") as folder:
        root = Path(folder)
        shutil.copytree(ROOT / "skills/advisor", root / "skills/advisor", ignore=shutil.ignore_patterns("__pycache__"))
        tests = root / "tests"
        tests.mkdir()
        (tests / "test_advisor.py").write_bytes(subprocess.check_output(["git", "show", BASE + ":tests/test_advisor.py"], cwd=ROOT))
        if force_profile:
            path = root / ADVISOR
            script = path.read_text(encoding="utf-8")
            line = '    profile = getattr(args, "review_profile", None)\n'
            assert script.count(line) == 1
            extra = ('    if profile is None and new_session and args.protocol == "v2" and args.session_file '
                     'and args.max_rounds is None:\n        profile = "deep"\n')
            path.write_text(script.replace(line, line + extra), encoding="utf-8")
        result = subprocess.run([sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", str(tests)],
                                cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=150)
        lines = result.stdout.splitlines()
        return {"exit": result.returncode, "passed": int(re.search(r"(\d+) passed", lines[-1])[1]),
                "failed_tests": [line.split(" - ")[0].removeprefix("FAILED ") for line in lines if line.startswith("FAILED ")]}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    output = p.parse_args().out
    output.mkdir(parents=True, exist_ok=False)
    findings = {policy: check(force) for policy, force in (("shipping_cli", False), ("blanket_deep", True))}
    (output / "cli-compatibility.json").write_text(json.dumps(findings, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(findings))
