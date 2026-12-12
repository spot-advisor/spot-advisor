import json
import subprocess
import sys
from collections import Counter

import pytest

import eval.luna85.roster as roster_module
from eval.luna85.roster import (
    DEV_PER_STRATUM,
    FINAL_PER_STRATUM,
    RosterError,
    _permutations,
    _production_modules,
    _select,
    _salt_bytes,
    exposed_ids,
)
from eval.luna85.score import ARMS, STRATA


def candidates(per_stratum=40):
    rows = []
    for stratum in STRATA:
        for index in range(per_stratum):
            task_id = f"instance_project__task-{stratum}-{index}"
            tokens = {"task", stratum, f"unique{index}", "repair"}
            rows.append({"id": task_id, "repository": "project", "instruction": "repair",
                         "tokens": tokens, "family": f"{stratum}:{index}", "stratum": stratum})
    return rows


def test_selection_is_deterministic_blinded_by_salt_and_needs_extra_pool():
    rows = candidates()
    selected, report = _select(rows, b"salt" * 8, set())
    selected_again, _ = _select(rows, b"salt" * 8, set())
    assert [row["id"] for row in selected] == [row["id"] for row in selected_again]
    assert len(selected) == len(STRATA) * (DEV_PER_STRATUM + FINAL_PER_STRATUM)
    assert report["selection_possible"]
    just_enough, short = _select(candidates(DEV_PER_STRATUM + FINAL_PER_STRATUM), b"salt" * 8, set())
    assert not just_enough and not short["selection_possible"]
    assert all(short["shortfall_by_stratum"][s] == 1 for s in STRATA)


def test_prior_exposure_family_and_near_duplicate_are_excluded():
    rows = candidates(41)
    rows[1]["family"] = rows[0]["family"]
    rows[2]["tokens"] = rows[0]["tokens"]
    selected, report = _select(rows, b"x" * 32, {rows[3]["id"]})
    assert rows[1] not in selected
    assert rows[2] not in selected
    assert rows[3] not in selected
    assert report["excluded"] == {"task_family_overlap": 1, "near_duplicate": 1, "previously_exposed": 1}


def test_arm_schedule_has_exactly_balanced_positions():
    schedule = _permutations(b"secret salt" * 4)
    assert len(schedule) == 6 and len(set(schedule)) == 6
    orders = [schedule[i % len(schedule)] for i in range(FINAL_PER_STRATUM)]
    for position in range(len(ARMS)):
        assert Counter(order[position] for order in orders) == {arm: FINAL_PER_STRATUM // len(ARMS) for arm in ARMS}


def test_cross_module_signal_uses_production_package_paths_only():
    patch = """diff --git a/src/pkg/cache/store.py b/src/pkg/cache/store.py
diff --git a/src/pkg/cache/keys.py b/src/pkg/cache/keys.py
diff --git a/src/pkg/model/state.py b/src/pkg/model/state.py
diff --git a/tests/test_cache.py b/tests/test_cache.py
diff --git a/docs/guide.md b/docs/guide.md
"""
    assert _production_modules(patch) == {"cache", "model"}


def test_private_roster_and_blinded_commitment_contract(tmp_path, monkeypatch):
    tasks = candidates()
    for row in tasks:
        if row["stratum"] == "cross-module":
            row["module_count"] = 2
        else:
            row["lexical_stratum"] = row["stratum"]
            row["module_count"] = 1
    monkeypatch.setattr(roster_module, "verify_source", lambda _: {"revision": "fixture"})
    monkeypatch.setattr(roster_module, "_load_tasks", lambda _: tasks)
    monkeypatch.setattr(roster_module, "exposed_ids", lambda _: set())
    salt = tmp_path / "secret-salt"
    salt.write_bytes(b"s" * 32)
    private_dir = tmp_path / "private"
    commitment_path = tmp_path / "public" / "commitment.json"
    roster, commitment = roster_module.build_roster(
        tmp_path / "source", roster_module.ROOT, salt, private_dir, commitment_path)
    assert roster["status"] == "PROVISIONAL_REQUIRES_PRIVATE_REVIEW"
    assert len(roster["assignments"]) == 156
    assert len([row for row in roster["assignments"] if row["split"] == "development"]) == 12
    assert len([row for row in roster["assignments"] if row["split"] == "final"]) == 144
    assert sum(row["scorecard_subset"] for row in roster["assignments"] if row["split"] == "final") == 48
    assert "instance_project" not in commitment_path.read_text(encoding="utf-8")
    assert commitment["private_roster_sha256"]
    with pytest.raises(RosterError, match="overwrite"):
        roster_module.build_roster(tmp_path / "source", roster_module.ROOT, salt, private_dir, commitment_path)


def test_salt_must_be_external_and_at_least_32_bytes(tmp_path):
    participant_dir = tmp_path / "participant"
    participant_dir.mkdir()
    nested = participant_dir / "salt"
    nested.write_bytes(b"s" * 32)
    with pytest.raises(RosterError):
        _salt_bytes(nested, [participant_dir])
    short = tmp_path / "short-salt"
    short.write_bytes(b"short")
    with pytest.raises(RosterError):
        _salt_bytes(short, [participant_dir])


def test_exposed_id_scan_uses_tracked_eval_files_only(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    tracked = tmp_path / "eval" / "swe_tasks.json"
    tracked.parent.mkdir()
    tracked.write_text(json.dumps([{"id": "instance_public__used-123"}]), encoding="utf-8")
    subprocess.run(["git", "add", "eval/swe_tasks.json"], cwd=tmp_path, check=True)
    ignored = tmp_path / "eval" / "untracked.json"
    ignored.write_text(json.dumps([{"id": "instance_private__unused-999"}]), encoding="utf-8")
    assert exposed_ids(tmp_path) == {"instance_public__used-123"}
