from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from eval.luna85 import integrity
from eval.luna85.score import ARMS


def _project(tmp_path, monkeypatch):
    source_root = integrity.ROOT
    root = tmp_path / "project"
    run = root / "eval" / "runs" / "case-001"
    run.mkdir(parents=True)
    (root / "docs" / "plans").mkdir(parents=True)
    (root / integrity.PLAN).write_text("Approved offline plan.\n", encoding="utf-8")
    for rel in (*integrity.GRADE_FILES, *integrity.PRICING_FILES):
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source_root / rel, target)

    schedule = []
    for family_number in range(2):
        family = f"family-{family_number}"
        for arm in ARMS:
            schedule.append({
                "id": f"{family}-{arm}", "family": family, "split": "development", "arm": arm,
                "model": {"luna_only": "gpt-6-luna", "spot_advisor": "gpt-6-luna",
                          "astra_only": "gpt-6.3-astra"}[arm],
                "effort": "medium" if arm == "astra_only" else "high",
            })
    (run / "schedule.json").write_text(json.dumps(schedule), encoding="utf-8")
    manifest = {
        "revision": "candidate-revision-123",
        "split": "development",
        "scheduled_ids": [row["id"] for row in schedule],
        "timeout_seconds": 120,
    }
    (run / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (run / "controls.json").write_text(json.dumps({"passed": True, "records": {"positive": True, "negative": False}}),
                                        encoding="utf-8")
    monkeypatch.setattr(integrity, "ROOT", root)
    monkeypatch.setattr(integrity, "RUNS", root / "eval" / "runs")
    return root, run, schedule


def test_build_makes_three_pinned_packets_and_rosters(tmp_path, monkeypatch):
    root, run, schedule = _project(tmp_path, monkeypatch)
    packets = integrity.build(run)
    assert set(packets) == set(ARMS)
    for arm, record in packets.items():
        packet_path = root / record["packet"]
        assert packet_path.is_file()
        assert integrity._sha256(packet_path.read_bytes()) == record["sha256"]
        packet = json.loads(packet_path.read_bytes())
        assert packet["plan"] == integrity.PLAN
        assert packet["files"]["eval/runs/case-001/manifest.json"]
        assert packet["files"]["eval/runs/case-001/schedule.json"]
        assert packet["files"]["eval/runs/case-001/controls.json"]
        assert packet["files"][integrity.PRICING]
        assert all(packet["files"][path] for path in integrity.GRADE_FILES)
        assert packet["collection"]["effective_model"] == next(row["model"] for row in schedule if row["arm"] == arm)
        roster = json.loads((root / packet["collection"]["roster"]).read_bytes())
        assert len(roster) == 2 and {row["arm"] for row in roster} == {arm}
        assert "design" not in packet["collection"]  # the approved run is one split


def test_build_rejects_incomplete_or_mixed_family_triples_before_freezing(tmp_path, monkeypatch):
    _, run, schedule = _project(tmp_path, monkeypatch)
    (run / "schedule.json").write_text(json.dumps(schedule[:-1]), encoding="utf-8")
    manifest = json.loads((run / "manifest.json").read_bytes())
    manifest["scheduled_ids"] = [row["id"] for row in schedule[:-1]]
    (run / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="one assignment in each arm"):
        integrity.build(run)
    assert not (run / "integrity").exists()

    _, run, schedule = _project(tmp_path / "other", monkeypatch)
    schedule[-1]["split"] = "final"
    (run / "schedule.json").write_text(json.dumps(schedule), encoding="utf-8")
    manifest = json.loads((run / "manifest.json").read_bytes())
    manifest["split"] = ["development", "final"]
    (run / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="must stay within one split"):
        integrity.build(run)


def test_build_checks_controls_and_manifest_assignment_order(tmp_path, monkeypatch):
    _, run, schedule = _project(tmp_path, monkeypatch)
    (run / "controls.json").write_text(json.dumps({"passed": False, "records": {"bad": False}}),
                                        encoding="utf-8")
    with pytest.raises(ValueError, match="passed=true"):
        integrity.build(run)
    (run / "controls.json").write_text(json.dumps({"passed": True, "records": {"ok": True}}),
                                        encoding="utf-8")
    manifest = json.loads((run / "manifest.json").read_bytes())
    manifest["scheduled_ids"] = [row["id"] for row in reversed(schedule)]
    (run / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="scheduled_ids"):
        integrity.build(run)


def test_build_fails_closed_on_overwrite(tmp_path, monkeypatch):
    _, run, _ = _project(tmp_path, monkeypatch)
    integrity.build(run)
    with pytest.raises(FileExistsError):
        integrity.build(run)


def test_verify_uses_reviewed_digests_and_explicit_checker_path(tmp_path, monkeypatch):
    root, run, _ = _project(tmp_path, monkeypatch)
    packets = integrity.build(run)
    checker = tmp_path / "checker.py"
    checker.write_text(
        "import hashlib, json, pathlib, sys\n"
        "root, packet, expected = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3]\n"
        "data = (root / packet).read_bytes()\n"
        "if hashlib.sha256(data).hexdigest() != expected: raise SystemExit(3)\n"
        "print(json.dumps({'frozen_artifacts': len(json.loads(data)['files'])}))\n",
        encoding="utf-8",
    )
    results = integrity.verify(run, packets, checker)
    assert set(results) == set(ARMS)
    assert all(item["frozen_artifacts"] >= len(integrity.GRADE_FILES) for item in results.values())

    packet_path = root / packets["luna_only"]["packet"]
    packet_path.write_bytes(packet_path.read_bytes() + b" ")
    with pytest.raises(Exception):
        integrity.verify(run, packets, checker)
