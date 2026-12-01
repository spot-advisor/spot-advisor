"""Reproduce the public-set inference without reading any confirmation file."""

import csv
import hashlib
import json
from pathlib import Path

folder = Path(__file__).resolve().parent
root = next(p for p in folder.parents if (p / "eval/peer251/lookup.tsv").is_file())
proof_bytes = (folder / "proof.json").read_bytes()
proof = json.loads(proof_bytes)
review = json.loads((folder / "advisor-review.json").read_bytes())
assert review["proof_sha256"] == hashlib.sha256(proof_bytes).hexdigest()
assert review["candidate_commit"] == proof["candidate_commit"]
assert review["decision"] == "REWORK"
assert review["receipt"]["status"] == "completed"
assert review["receipt"]["provider_id"].startswith("resp_")
for name, expected in proof["source_sha256_lf"].items():
    data = (root / name).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(data).hexdigest() == expected
with (root / "eval/peer251/lookup.tsv").open(encoding="utf-8", newline="") as f:
    lookup = {r["family"] for r in csv.DictReader(f, delimiter="\t")
              if not r["family"].startswith("pilot-")}
repairs = {r["family"] for r in json.loads((root / "eval/peer251/repairs.json").read_bytes())}
main = {r["family"] for r in json.loads((root / "eval/results/peer251/main-assignment.json").read_bytes())}
registration = json.loads((root / "eval/results/peer251/registration.json").read_bytes())
assert len(lookup) == len(repairs) == 32 and not lookup.intersection(repairs)
universe = lookup | repairs
assert len(universe) == proof["public_universe_families"] == registration["families"] == 64
assert len(main) == proof["published_main_families"] == 48 and main <= universe
assert len(universe) - len(main) == proof["identifiable_remainder_count"] == 16
assert proof["confirmation_file_read"] is False
print(json.dumps({"public_candidates": len(universe), "main_families": len(main),
                  "inferable_remainder": len(universe) - len(main),
                  "confirmation_file_read": False, "advisor_verdict": review["decision"]}))
