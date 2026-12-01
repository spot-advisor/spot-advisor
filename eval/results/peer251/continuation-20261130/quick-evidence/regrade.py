"""Independently rerun the recorded shared patch without a model call."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys

folder = Path(__file__).resolve().parent
root = next(p for p in folder.parents if (p / "eval/peer251/repair_canary.py").is_file())
sys.path.insert(0, str(root))
from eval.peer251 import repair_canary as canary

source = canary.git("show", canary.BASE + ":" + canary.FILE).decode()
snippet = canary.function_text(source)
arms = ("solo", "spot", "oracle", "pal", "history", "second-opinion")
common = None
for arm in arms:
    path = (folder / "solo-canary.json" if arm == "solo" else
            folder.parent / "calibration-astra/calibrations" / ("calibration-astra-" + arm) / "canary.json")
    record = json.loads(path.read_bytes())
    patch = record["patch"]
    if record["arm"] != arm or snippet.count(patch["old"]) != 1:
        raise ValueError("A saved edit does not apply exactly once")
    changed = source.replace(snippet, snippet.replace(patch["old"], patch["new"], 1), 1).encode()
    actual = hashlib.sha256(changed).hexdigest()
    if actual != record["output_sha256"] or (common is not None and actual != common):
        raise ValueError("A reproduced output does not match the shared hash")
    common = actual
result = canary.grade(changed)
print(json.dumps({"candidate_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip(),
                  "source_revision": canary.BASE, "test_revision": canary.REFERENCE, "image": canary.IMAGE,
                  "verified_arms": list(arms), "result": result, "model_calls": 0,
                  "scope": "Fresh-container regrade of the shared saved output; no new model run."}, sort_keys=True))
if not result["pass"] or result["tests"] != 12:
    raise SystemExit(1)
