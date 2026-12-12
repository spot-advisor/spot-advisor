import copy
import math

import pytest

from eval.luna85.paired import analyze
from eval.luna85.score import ARMS, STRATA


def cohort():
    families = {f"{stratum}-{i}": stratum for stratum in STRATA for i in range(36)}
    scorecard_families = [f"{stratum}-{i}" for stratum in STRATA for i in range(12)]
    manifest = {"revision": "fixture-revision", "confirmation_index": 1,
                "families": families, "scorecard_families": scorecard_families}
    rows = []
    for index, family in enumerate(families):
        for arm in ARMS:
            accepted = not (arm == "luna_only" and index < 8)
            rows.append({"family": family, "arm": arm, "revision": "fixture-revision",
                         "accepted": accepted,
                         "wall_seconds": 901 if not accepted else 900,
                         "total_tokens": {"luna_only": 100, "spot_advisor": 100,
                                          "astra_only": 200}[arm],
                         "api_equivalent_usd": {"luna_only": 0.01, "spot_advisor": 0.01,
                                                "astra_only": 0.10}[arm],
                         "rescued": False})
    return manifest, rows


def cell(rows, family, arm):
    return next(row for row in rows if row["family"] == family and row["arm"] == arm)


def test_analyze_reproduces_legacy_score_and_full_paired_arithmetic():
    manifest, rows = cohort()
    result = analyze(manifest, rows)

    assert result["families"] == 144
    assert result["strata"] == {stratum: 36 for stratum in STRATA}
    assert result["legacy_scorecard"]["candidate_score"] == 100
    assert result["legacy_scorecard"]["eligible_for_independent_review"] is True
    assert result["gates"]["scorecard_spot_at_least_39_of_48_timely"] is True
    assert result["gates"]["scorecard_quality_lower_above_minus_10pp"] is True
    assert result["gates"]["scorecard_lower_unit_price_than_astra"] is True
    assert result["totals"]["spot_advisor"]["timely"] == 144
    assert result["totals"]["luna_only"]["timely"] == 136
    assert result["comparisons"]["spot_vs_luna_timely"]["wins"] == 8
    assert result["comparisons"]["spot_vs_luna_timely"]["losses"] == 0
    assert result["comparisons"]["spot_vs_luna_timely"]["difference"] == pytest.approx(8 / 144)
    assert result["comparisons"]["spot_vs_luna_timely"]["p_one_sided"] == 1 / 256
    assert result["overlap"]["joint_timely_successes"] == 144
    assert result["overlap"]["conditional_lower_at_1_minus_alpha"] >= 0.90
    assert -0.10 < result["quality_lower_at_1_minus_alpha"] < 0
    assert result["cost"]["spot_usd_per_timely_success"] == pytest.approx(0.01)
    assert result["cost"]["astra_usd_per_timely_success"] == pytest.approx(0.10)
    assert result["cost"]["astra_minus_spot_total_usd"] == pytest.approx(12.96)
    assert result["cost"]["spot_over_astra_cost_per_success_ratio"] == pytest.approx(0.1)
    assert result["cost"]["spot_over_astra_cost_per_success_ratio_upper_at_1_minus_alpha"] == pytest.approx(0.1)
    assert result["cost"]["ratio_upper_confidence"] == pytest.approx(0.975)
    assert result["cost"]["spot_over_luna_cost_per_success_ratio"] == pytest.approx(0.9444444444444445)
    assert result["cost"]["spot_usd_per_joint_timely_success"] == pytest.approx(0.01)
    assert result["cost"]["astra_usd_per_joint_timely_success"] == pytest.approx(0.10)
    assert result["cost"]["bootstrap_draws"] == 10_000
    assert result["cost"]["bootstrap_defined_draws"] == 10_000
    assert result["passes"] is True


def test_missing_price_and_zero_price_never_enable_cost_gate():
    for arm in ARMS:
        manifest, rows = cohort()
        cell(rows, "boundary-0", arm)["api_equivalent_usd"] = None
        result = analyze(manifest, rows)
        if arm in ("spot_advisor", "astra_only"):
            assert result["cost"]["spot_over_astra_cost_per_success_ratio_upper_at_1_minus_alpha"] is None
        assert result["gates"]["all_arm_prices_complete_and_positive"] is False
        assert result["gates"]["cost_ratio_upper_at_most_20pct"] is False
        assert result["cost"]["astra_minus_spot_total_usd"] is None
        assert result["passes"] is False

        manifest, rows = cohort()
        cell(rows, "boundary-0", arm)["api_equivalent_usd"] = 0
        result = analyze(manifest, rows)
        assert result["cost"]["spot_over_astra_cost_per_success_ratio_upper_at_1_minus_alpha"] is None
        assert result["gates"]["all_arm_prices_complete_and_positive"] is False
        assert result["gates"]["cost_ratio_upper_at_most_20pct"] is False
        assert result["passes"] is False


def test_rescues_missing_grades_and_deadlines_count_as_failures():
    manifest, rows = cohort()
    rescued = cell(rows, "cross-module-20", "spot_advisor")
    rescued["rescued"] = True
    missing_grade = cell(rows, "cross-module-21", "spot_advisor")
    missing_grade["accepted"] = None
    missing_grade["wall_seconds"] = None
    late = cell(rows, "cross-module-22", "spot_advisor")
    late["wall_seconds"] = 900.01
    final_late = cell(rows, "cross-module-23", "spot_advisor")
    final_late["wall_seconds"] = 1800.01

    result = analyze(manifest, rows)
    spot = result["totals"]["spot_advisor"]
    assert spot["rescued"] == 1
    assert spot["missing_grade"] == 1
    assert spot["timely"] == 140
    assert spot["final"] == 141
    assert result["passes"] is False


def test_deadline_boundaries_are_inclusive_and_rescue_overrides_grade():
    manifest, rows = cohort()
    at_15 = cell(rows, "boundary-0", "spot_advisor")
    at_15["wall_seconds"] = 900
    at_30 = cell(rows, "boundary-1", "spot_advisor")
    at_30["wall_seconds"] = 1800
    rescued = cell(rows, "boundary-2", "spot_advisor")
    rescued["rescued"] = True

    result = analyze(manifest, rows)
    assert result["totals"]["spot_advisor"]["timely"] == 142
    assert result["totals"]["spot_advisor"]["final"] == 143


@pytest.mark.parametrize("mutate", [
    lambda manifest, rows: rows.pop(),
    lambda manifest, rows: rows.append(copy.deepcopy(rows[0])),
    lambda manifest, rows: rows.__setitem__(0, {**rows[0], "revision": "other"}),
    lambda manifest, rows: rows.__setitem__(0, {**rows[0], "api_equivalent_usd": -0.01}),
    lambda manifest, rows: rows.__setitem__(0, {**rows[0], "total_tokens": True}),
    lambda manifest, rows: rows.__setitem__(0, {**rows[0], "wall_seconds": math.inf}),
    lambda manifest, rows: manifest.update(confirmation_index=True),
    lambda manifest, rows: manifest.update(revision="  "),
    lambda manifest, rows: manifest.update(scorecard_families=manifest["scorecard_families"][:-1]),
    lambda manifest, rows: manifest["families"].update({"extra": "boundary"}),
])
def test_rejects_incomplete_duplicate_or_invalid_ledger(mutate):
    manifest, rows = cohort()
    manifest, rows = copy.deepcopy(manifest), copy.deepcopy(rows)
    mutate(manifest, rows)
    with pytest.raises(ValueError):
        analyze(manifest, rows)
