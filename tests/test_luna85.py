import copy
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from eval.luna85.development import allowance
from eval.luna85.score import ARMS, STRATA, baseline, score


def cohort():
    families = {f"{s}-{i}": s for s in STRATA for i in range(12)}
    manifest = {"revision": "fixture", "confirmation_index": 1, "families": families}
    rows = [{"family": f, "arm": a, "revision": "fixture", "accepted": True,
             "wall_seconds": 901 if a == "luna_only" and i < 6 else 900,
             "total_tokens": 200 if a == "astra_only" else 100,
             "api_equivalent_usd": 0.02 if a == "astra_only" else 0.01}
            for i, f in enumerate(families) for a in ARMS]
    return manifest, rows


def test_archived_baseline():
    result = baseline()
    assert result["counts"]["spot_advisor"] == {"assigned": 48, "final": 39, "timely": 31}
    assert result["counts"]["astra_only"] == {"assigned": 48, "final": 39, "timely": 39}
    assert result["late_without_consultation"] == 3
    assert result["score"] == 60


def test_score_and_alpha_spending():
    manifest, rows = cohort()
    report = score(manifest, rows)
    assert report["candidate_score"] == 100
    assert report["eligible_for_independent_review"] and report["extra_value_p"] == 1 / 64
    assert not score({**manifest, "confirmation_index": 2}, rows)["extra_value"]
    for row in rows:
        row["wall_seconds"] = 900
    tied = score(manifest, rows)
    assert tied["candidate_score"] == 100 and not tied["eligible_for_independent_review"]


def test_thresholds_missing_usage_and_late_failure():
    manifest, rows = cohort()
    spot = [r for r in rows if r["arm"] == "spot_advisor"]
    for r in spot[:9]:
        r["wall_seconds"] = 1800
    assert score(manifest, rows)["points"]["timely"] == 15
    spot[9]["wall_seconds"] = 901
    spot[0]["wall_seconds"] = 1800.1
    rows[1]["api_equivalent_usd"] = None
    report = score(manifest, rows)
    assert report["totals"]["spot_advisor"]["final"] == 47
    assert report["points"]["timely"] == 5 and report["points"]["economics"] == 5
    assert report["points"]["quality"] == 15


def test_rejects_invalid_ledger():
    manifest, rows = cohort()
    for invalid in (rows[:-1], rows + [rows[0]], [rows[0], *rows[:-1]],
                    [{**rows[0], "total_tokens": -1}, *rows[1:]],
                    [{**rows[0], "revision": "other"}, *rows[1:]]):
        with pytest.raises(ValueError):
            score(manifest, invalid)
    bad = copy.deepcopy(manifest)
    bad["families"]["boundary-0"] = "unknown"
    with pytest.raises(ValueError):
        score(bad, rows)


def test_frozen_manifest_cli(tmp_path):
    manifest, rows = cohort()
    m = tmp_path / "manifest.json"
    m.write_text(json.dumps(manifest))
    observations = tmp_path / "reconciled.jsonl"
    observations.write_text("\n".join(map(json.dumps, rows)))
    command = [sys.executable, "-B", "-m", "eval.luna85.score", "score", str(m), str(observations),
               "--manifest-sha256", hashlib.sha256(m.read_bytes()).hexdigest()]
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(command, cwd=root, check=True, capture_output=True)
    assert json.loads(result.stdout)["eligible_for_independent_review"]
    m.write_text(m.read_text() + " ")
    assert subprocess.run(command, cwd=root, capture_output=True).returncode != 0


def test_quota_does_not_turn_credits_into_included_usage():
    d = {"primary": {"usedPercent": 100, "resetsAt": 150}, "credits": {"hasCredits": True}}
    assert not allowance({"rateLimits": d}, 100)["may_start"]
    assert not allowance({}, 100)["may_start"]
    d["primary"]["usedPercent"] = 10
    assert allowance({"rateLimits": d}, 100)["may_start"]
    assert not allowance({"rateLimits": d}, 151)["may_start"]
