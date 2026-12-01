"""Check that the quick comparison is reproducible and rejects changed evidence."""

import hashlib
import json
import shutil

import pytest

from eval.peer251 import quick_report
from eval.peer251.quick_report import DEFAULT, build


def test_recorded_calibration_replays_and_keeps_the_unfavorable_comparison():
    report = build(DEFAULT)
    rows = {row["arm"]: row for row in report["rows"]}
    assert set(rows) == {"solo", "spot", "oracle", "pal", "history", "second-opinion"}
    assert all(row["success"] and row["tests_passed"] == 12 for row in rows.values())
    assert rows["solo"]["total_usd"] == 0.0002552 and rows["solo"]["advisor_tokens"] == 0
    assert rows["spot"]["total_usd"] == 0.0086425 and rows["spot"]["advisor_tokens"] == 483
    assert report["spot_compared_with"]["oracle"]["advisor_tokens_saved_percent"] < 0
    assert report["general_winner_established"] is False and report["human_time_saved"] is None


def test_approved_rate_card_allows_checkout_line_endings_but_rejects_content_change(tmp_path, monkeypatch):
    original = quick_report.ROOT / "eval/tier25/rates.json"
    target = tmp_path / "eval/tier25/rates.json"
    target.parent.mkdir(parents=True)
    target.write_bytes(original.read_bytes().replace(b"\r\n", b"\n"))
    monkeypatch.setattr(quick_report, "ROOT", tmp_path)
    assert len(build(DEFAULT)["rows"]) == 6
    target.write_bytes(target.read_bytes().replace(b'"as_of"', b'"changed"'))
    with pytest.raises(ValueError, match="rate card differs"):
        build(DEFAULT)


def copy_evidence(tmp_path):
    source = DEFAULT.parent
    for name in ("calibration-astra", "calibration-astra-approval", "quick-evidence"):
        shutil.copytree(source / name, tmp_path / name)
    path = "supplementary-pilot-approval/human-workflow/recovery-pilot/collection/finding-mapping.json"
    target = tmp_path / path
    target.parent.mkdir(parents=True)
    shutil.copyfile(source / path, target)
    return tmp_path / "calibration-astra", target


def test_changed_advisor_output_fails_closed(tmp_path):
    archive, _ = copy_evidence(tmp_path)
    changed = archive / "calibrations/calibration-astra-spot/advisor-output.txt"
    changed.write_bytes(changed.read_bytes() + b" altered")
    with pytest.raises(ValueError, match="saved advisor response"):
        build(archive)


def test_mismatched_effective_effort_is_not_reported_as_matched(tmp_path):
    archive, mapping_path = copy_evidence(tmp_path)
    pilot_path = archive / "pilot.json"
    pilot = json.loads(pilot_path.read_bytes())
    record = next(r for r in pilot["advisor_calibrations"] if r["run"] == "calibration-astra-spot")
    attempt = next(r for r in pilot["attempts"] if r["id"] in record["attempts"]
                   and r["receipt"]["model"] == "gpt-6.2-astra")
    attempt["receipt"]["effort"] = "medium"
    pilot_path.write_text(json.dumps(pilot), encoding="utf-8")
    mapping = json.loads(mapping_path.read_bytes())
    mapping["calibration_sha256"] = hashlib.sha256(pilot_path.read_bytes()).hexdigest()
    mapping_path.write_text(json.dumps(mapping), encoding="utf-8")
    with pytest.raises(ValueError, match="matched completed model receipts"):
        build(archive)


def test_readme_comparison_counts_astra_executor_tokens_and_excludes_luna_only():
    rows = quick_report.readme_view(DEFAULT)["rows"]
    assert [row["arm"] for row in rows] == [*quick_report.ARMS, "astra-only"]
    assert (rows[-1]["total_usd"], rows[-1]["frontier_tokens"]) == (0.013256, 985)
    assert (rows[0]["total_usd"], rows[0]["frontier_tokens"]) == (0.0086425, 483)
    assert all(row["tests_passed"] == 12 and row["provider_ids"] for row in rows)


def test_changed_astra_only_receipt_fails_closed(tmp_path):
    archive, _ = copy_evidence(tmp_path)
    directory = archive.parent / "astra-only"
    shutil.copytree(DEFAULT.parent / directory.name, directory)
    path = directory / "native-receipts.json"
    native = json.loads(path.read_bytes())
    native[0]["effort"] = "medium"
    path.write_text(json.dumps(native), encoding="utf-8")
    with pytest.raises(ValueError, match="evidence changed"):
        quick_report.readme_view(archive)
