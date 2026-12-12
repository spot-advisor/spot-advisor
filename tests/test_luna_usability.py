import hashlib
import json
from pathlib import Path

from eval.luna85.usability import historical_usability


def test_historical_usability_reconciles_calls_grades_and_rework():
    report = historical_usability()

    pilot = report["findings"]["consultation_and_discovery"]
    assert pilot["observations"] == 4
    assert pilot["required_consultation"] == {"cases": 2, "calls": 2, "passed": 2}
    assert pilot["free_choice_continuation"] == {"cases": 2, "calls": 0, "passed": 2}
    assert pilot["voluntary_consultations_observed"] == 0
    assert pilot["transfer_prerequisites_met"] is False
    assert pilot["transfer_collected"] is False

    rework = report["findings"]["regression_and_rework"]
    assert rework["independent_original_grade_passed"] is True
    assert rework["supplemental_checks"]["high"] == {"passed": 0, "total": 3}
    assert rework["supplemental_checks"]["repaired"] == {"passed": 3, "total": 3}
    assert rework["supplemental_checks"]["solo"] == {"passed": 3, "total": 3}
    assert rework["supplemental_checks"]["working"] == {"passed": 3, "total": 3}
    assert rework["targeted_repair_cycles"] == 1
    assert rework["repair_calls"] == {
        "shared_plan_calls": 1,
        "additional_repair_calls": 2,
        "invalid_repair_answers": 1,
        "usable_repair_answers": 1,
    }

    assert report["audit_activity"] == {"new_provider_calls": 0, "new_usd_spend": 0}
    assert "unknown" in report["findings"]["accounting_limit"]
    assert "do not measure" in report["findings"]["discovery_limit"]
    assert "No causal" in report["findings"]["attribution_limit"]
    json.dumps(report, allow_nan=False)


def test_sources_are_relative_and_hashed_without_private_run_identifiers():
    report = historical_usability()
    repo = Path(__file__).resolve().parents[1]

    assert len(report["sources"]) == 10
    for source in report["sources"]:
        path = Path(source["file"])
        assert not path.is_absolute()
        resolved = repo / path
        assert resolved.exists()
        assert source["sha256"] == hashlib.sha256(resolved.read_bytes()).hexdigest()
        assert "thread" not in source["file"]
        assert "request" not in source["file"]

    encoded = json.dumps(report)
    assert "resp_" not in encoded
    assert "/root/" not in encoded
