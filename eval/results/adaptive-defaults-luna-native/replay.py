"""Regrade the native workers' saved deliverables with the original fixture contract."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from eval.luna85.adaptive_cases import CASES, OUTPUT, check


def main():
    data = json.loads(Path(__file__).with_name("manifest.json").read_bytes())
    for row in data["assignments"]:
        case = row["case"]
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            files = {**CASES[case].inputs, **row["changed_inputs"]}
            for name, source in files.items():
                (workspace / name).write_bytes(source.encode())
            result = subprocess.run(
                [sys.executable, "-B", "-m", "eval.luna85.adaptive_cases", "grade", case, str(workspace)],
                cwd=ROOT, capture_output=True, text=True, check=False,
            )
            verdict = json.loads(result.stdout)
            if result.returncode != (0 if verdict["passed"] else 1) or verdict != row["frozen_grade"]:
                raise RuntimeError(f"Frozen grade did not reproduce for {row['arm']} / {case}")
            diagnostic = check(case, files[OUTPUT[case]])
            if diagnostic != row["deliverable_only"]:
                raise RuntimeError(f"Deliverable-only diagnostic did not reproduce for {row['arm']} / {case}")
            print(row["arm"], case, verdict["verdict"], diagnostic["verdict"])


if __name__ == "__main__":
    main()
