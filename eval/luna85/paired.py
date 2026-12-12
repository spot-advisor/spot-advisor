"""Offline paired analysis for the Luna three-arm confirmation cohort."""

import math
import random
from collections import Counter

from eval.luna85.score import ARMS, STRATA, score
from eval.peer251.score import binomial_lower, mcnemar


FAMILIES_PER_STRATUM = 36
ROWS_PER_FAMILY = len(ARMS)
BOOTSTRAP_DRAWS = 10_000
BOOTSTRAP_SEED = 20261212
ALPHA = 0.05


def _number(value, name, *, allow_none=False, integer=False):
    if value is None and allow_none:
        return
    if integer:
        valid_type = type(value) is int
    else:
        valid_type = type(value) in (int, float)
    try:
        valid_amount = valid_type and math.isfinite(value) and value >= 0
    except OverflowError:
        valid_amount = False
    if not valid_amount:
        raise ValueError(f"Invalid {name}")


def _passed(row, deadline):
    return (row["accepted"] is True and row["rescued"] is False
            and row["wall_seconds"] is not None
            and row["wall_seconds"] <= deadline)


def _quantile_upper(values, probability=0.95):
    """Deterministic nearest-rank one-sided bootstrap upper bound."""
    if not values or not all(math.isfinite(x) for x in values):
        return None
    ordered = sorted(values)
    index = math.ceil(probability * len(ordered)) - 1
    return ordered[max(0, min(index, len(ordered) - 1))]


def _all_attempt_cost(cells, families, arm):
    values = [cells[family, arm]["api_equivalent_usd"] for family in families]
    if any(value is None or value <= 0 for value in values):
        return None
    return sum(values)


def _paired_lower(wins, losses, n, alpha):
    """Conservative paired lower bound with alpha split across discordance tails."""
    tail_alpha = alpha / 2
    return (binomial_lower(wins, n, tail_alpha)
            - (1 - binomial_lower(n - losses, n, tail_alpha)))


def _bootstrap_cost_ratio(cells, strata_families, upper_probability):
    """Return B/C cost-per-timely-success ratio and its adjusted one-sided upper bound."""
    if any(row["api_equivalent_usd"] is None or row["api_equivalent_usd"] <= 0
           for row in cells.values()):
        return {"ratio": None, "upper_bound": None, "defined_draws": 0,
                "draws": BOOTSTRAP_DRAWS}

    all_families = [family for group in strata_families.values() for family in group]
    b_cost = _all_attempt_cost(cells, all_families, "spot_advisor")
    c_cost = _all_attempt_cost(cells, all_families, "astra_only")
    b_success = sum(_passed(cells[family, "spot_advisor"], 900) for family in all_families)
    c_success = sum(_passed(cells[family, "astra_only"], 900) for family in all_families)
    point = None
    if b_success and c_success and b_cost is not None and c_cost is not None and c_cost > 0:
        point = (b_cost * c_success) / (c_cost * b_success)

    rng = random.Random(BOOTSTRAP_SEED)
    ratios = []
    undefined = 0
    for _ in range(BOOTSTRAP_DRAWS):
        sample = []
        for group in strata_families.values():
            sample.extend(rng.choice(group) for _ in range(len(group)))
        total_b = sum(cells[family, "spot_advisor"]["api_equivalent_usd"] for family in sample)
        total_c = sum(cells[family, "astra_only"]["api_equivalent_usd"] for family in sample)
        timely_b = sum(_passed(cells[family, "spot_advisor"], 900) for family in sample)
        timely_c = sum(_passed(cells[family, "astra_only"], 900) for family in sample)
        if timely_b == 0 or timely_c == 0 or total_c <= 0:
            undefined += 1
            ratios.append(math.inf)
        else:
            ratios.append((total_b * timely_c) / (total_c * timely_b))

    # An undefined resample is evidence against a claim, never silently dropped.
    upper = None if undefined else _quantile_upper(ratios, upper_probability)
    return {"ratio": point, "upper_bound": upper,
            "defined_draws": BOOTSTRAP_DRAWS - undefined,
            "draws": BOOTSTRAP_DRAWS}


def analyze(manifest, rows):
    """Validate and analyze one frozen 144-family, three-arm cohort.

    Arms A/B/C are luna_only/spot_advisor/astra_only. Rescued, missing-grade,
    and late attempts remain in all-attempt denominators and count as failures.
    """
    if not isinstance(manifest, dict):
        raise ValueError("Manifest must be an object")
    revision = manifest.get("revision")
    if not isinstance(revision, str) or not revision.strip():
        raise ValueError("Invalid revision")
    attempt = manifest.get("confirmation_index")
    if type(attempt) is not int or attempt < 1:
        raise ValueError("Invalid confirmation index")
    families = manifest.get("families")
    if not isinstance(families, dict) or any(
            not isinstance(family, str) or not family.strip() for family in families):
        raise ValueError("Invalid families mapping")
    if len(families) != FAMILIES_PER_STRATUM * len(STRATA):
        raise ValueError("Expected 36 distinct families in each of four strata")
    if Counter(families.values()) != {stratum: FAMILIES_PER_STRATUM for stratum in STRATA}:
        raise ValueError("Expected 36 distinct families in each of four strata")
    scorecard_families = manifest.get("scorecard_families")
    if (not isinstance(scorecard_families, list) or len(scorecard_families) != 48
            or any(not isinstance(family, str) for family in scorecard_families)
            or len(set(scorecard_families)) != 48
            or any(family not in families for family in scorecard_families)
            or Counter(families[family] for family in scorecard_families)
            != {stratum: 12 for stratum in STRATA}):
        raise ValueError("Expected the predeclared 48 scorecard families, 12 per stratum")
    if not isinstance(rows, list) or len(rows) != len(families) * ROWS_PER_FAMILY:
        raise ValueError("Expected exactly three observations per registered family")

    cells = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Every observation must be an object")
        family, arm = row.get("family"), row.get("arm")
        if not isinstance(family, str) or not isinstance(arm, str):
            raise ValueError("Unknown family or arm")
        if family not in families or arm not in ARMS:
            raise ValueError("Unknown family or arm")
        key = (family, arm)
        if key in cells:
            raise ValueError("Duplicate family/arm observation")
        if row.get("revision") != revision:
            raise ValueError("Mixed or invalid candidate revisions")
        if row.get("accepted") is not None and type(row["accepted"]) is not bool:
            raise ValueError("accepted must be true, false, or null")
        _number(row.get("wall_seconds"), "wall_seconds", allow_none=True)
        if row.get("accepted") is True and row.get("wall_seconds") is None:
            raise ValueError("A passing grade requires a numeric wall_seconds")
        if type(row.get("rescued")) is not bool:
            raise ValueError("rescued must be boolean")
        _number(row.get("total_tokens"), "total_tokens", allow_none=True, integer=True)
        _number(row.get("api_equivalent_usd"), "api_equivalent_usd", allow_none=True)
        cells[key] = row
    if set(cells) != {(family, arm) for family in families for arm in ARMS}:
        raise ValueError("Missing family/arm observation")

    ordered_families = sorted(families)
    strata_families = {stratum: [f for f in ordered_families if families[f] == stratum]
                       for stratum in STRATA}

    def result_rows(selected):
        # The legacy score API requires a grade and elapsed number. Map every
        # ungraded/rescued/missing-time attempt to an explicit failure for that API.
        prepared = []
        for family in selected:
            for arm in ARMS:
                row = dict(cells[family, arm])
                passed_final = _passed(row, 1800)
                row["accepted"] = bool(passed_final)
                row["wall_seconds"] = (row["wall_seconds"] if row["wall_seconds"] is not None
                                       else 1801)
                prepared.append(row)
        return prepared

    legacy_manifest = {"revision": revision, "confirmation_index": attempt,
                       "families": {family: families[family] for family in scorecard_families}}
    legacy = score(legacy_manifest, result_rows(scorecard_families))

    totals = {}
    for arm in ARMS:
        arm_rows = [cells[family, arm] for family in ordered_families]
        timely = sum(_passed(row, 900) for row in arm_rows)
        final = sum(_passed(row, 1800) for row in arm_rows)
        totals[arm] = {
            "assigned": len(arm_rows), "timely": timely, "final": final,
            "rescued": sum(row["rescued"] for row in arm_rows),
            "missing_grade": sum(row["accepted"] is None for row in arm_rows),
            "api_equivalent_usd": (None if any(row["api_equivalent_usd"] is None for row in arm_rows)
                                   else sum(row["api_equivalent_usd"] for row in arm_rows)),
            "total_tokens": (None if any(row["total_tokens"] is None for row in arm_rows)
                             else sum(row["total_tokens"] for row in arm_rows)),
        }
        cost = totals[arm]["api_equivalent_usd"]
        totals[arm]["usd_per_timely_success"] = cost / timely if cost is not None and timely else None

    def pair(control, deadline):
        wins = losses = overlap = 0
        for family in ordered_families:
            b = _passed(cells[family, "spot_advisor"], deadline)
            c = _passed(cells[family, control], deadline)
            overlap += b and c
            wins += b and not c
            losses += c and not b
        return {"overlap": int(overlap), "wins": int(wins), "losses": int(losses),
                "difference": (wins - losses) / len(ordered_families)}

    b_c_15 = pair("astra_only", 900)
    b_c_30 = pair("astra_only", 1800)
    b_a_15 = pair("luna_only", 900)
    c_passes = totals["astra_only"]["timely"]
    overlap = b_c_15["overlap"]
    alpha = math.ldexp(ALPHA, -attempt)
    overlap_lower = binomial_lower(overlap, c_passes, alpha) if c_passes else 0.0
    uplift_p = mcnemar(b_a_15["wins"], b_a_15["losses"])
    quality_lower = _paired_lower(b_c_30["wins"], b_c_30["losses"],
                                  len(ordered_families), alpha)

    bootstrap = _bootstrap_cost_ratio(cells, strata_families, 1 - alpha)
    b_cost = totals["spot_advisor"]["api_equivalent_usd"]
    c_cost = totals["astra_only"]["api_equivalent_usd"]
    joint = b_c_15["overlap"]
    all_prices_positive = all(
        row["api_equivalent_usd"] is not None and row["api_equivalent_usd"] > 0
        for row in rows
    )
    usd_per_joint_spot = (b_cost / joint if all_prices_positive and b_cost is not None and joint
                          else None)
    usd_per_joint_astra = (c_cost / joint if all_prices_positive and c_cost is not None and joint
                           else None)
    a_cost = totals["luna_only"]["api_equivalent_usd"]
    cost_difference = ((c_cost - b_cost)
                       if all_prices_positive and b_cost is not None and c_cost is not None
                       else None)
    spot_minus_luna = ((b_cost - a_cost)
                       if all_prices_positive and b_cost is not None and a_cost is not None
                       else None)

    for arm in ARMS:
        cohort = [r for r in rows if r["arm"] == arm]
        totals[arm]["non_timely_usd"] = (math.fsum(r["api_equivalent_usd"] for r in cohort if not _passed(r, 900))
                                         if all_prices_positive else None)
    legacy_totals = legacy["totals"]
    legacy_complete = all(
        legacy_totals[arm][field] is not None
        for arm in ARMS for field in ("api_equivalent_usd", "total_tokens")
    )
    legacy_spot = legacy_totals["spot_advisor"]
    legacy_astra = legacy_totals["astra_only"]
    legacy_unit_price_lower = bool(
        legacy_complete and legacy_spot["timely"] and legacy_astra["timely"]
        and legacy_spot["api_equivalent_usd"] * legacy_astra["timely"]
        < legacy_astra["api_equivalent_usd"] * legacy_spot["timely"]
    )

    gates = {
        "complete_grades_times_tokens_and_no_rescue": all(
            row["accepted"] is not None and row["wall_seconds"] is not None and row["total_tokens"]
            and not row["rescued"] for row in rows),
        "scorecard_eligible_for_independent_review": legacy["eligible_for_independent_review"],
        "scorecard_score_at_least_85": legacy["candidate_score"] >= 85,
        "scorecard_extra_value": legacy["extra_value"],
        "scorecard_spot_at_least_39_of_48_timely": legacy_spot["timely"] >= 39,
        "scorecard_quality_lower_above_minus_10pp": legacy["quality_lower"] > -0.10,
        "scorecard_complete_cost_and_token_records": legacy_complete,
        "scorecard_lower_unit_price_than_astra": legacy_unit_price_lower,
        "timely_uplift_at_least_5pp": b_a_15["difference"] >= 0.05,
        "mcnemar_adjusted": uplift_p <= alpha,
        "spot_given_astra_overlap_lower_at_least_90pct": overlap_lower >= 0.90,
        "all_arm_prices_complete_and_positive": all_prices_positive,
        "cost_ratio_upper_at_most_20pct": (bootstrap["upper_bound"] is not None
                                            and all_prices_positive
                                            and bootstrap["upper_bound"] <= 0.20),
        "quality_lower_above_minus_10pp": quality_lower > -0.10,
    }
    return {
        "revision": revision,
        "confirmation_index": attempt,
        "families": len(ordered_families),
        "strata": {name: len(members) for name, members in strata_families.items()},
        "legacy_scorecard": legacy,
        "totals": totals,
        "comparisons": {
            "spot_vs_luna_timely": {**b_a_15, "p_one_sided": uplift_p, "alpha": alpha},
            "spot_vs_astra_timely": b_c_15,
            "spot_vs_astra_final": b_c_30,
        },
        "overlap": {"joint_timely_successes": joint, "spot_timely_successes": totals["spot_advisor"]["timely"],
                    "astra_timely_successes": c_passes,
                    "conditioning_arm": "astra_only",
                    "conditional_lower_at_1_minus_alpha": overlap_lower},
        "quality_lower_at_1_minus_alpha": quality_lower,
        "one_sided_alpha": alpha,
        "cost": {
            "spot_usd_per_timely_success": totals["spot_advisor"]["usd_per_timely_success"],
            "astra_usd_per_timely_success": totals["astra_only"]["usd_per_timely_success"],
            "luna_usd_per_timely_success": totals["luna_only"]["usd_per_timely_success"],
            "astra_minus_spot_total_usd": cost_difference,
            "unit_cost_reduction_fraction": (1 - bootstrap["ratio"] if bootstrap["ratio"] is not None else None),
            "final_quality_pp_per_total_usd_saved": (100 * b_c_30["difference"] / cost_difference
                                                     if cost_difference and cost_difference > 0 else None),
            "incremental_usd_per_net_extra_timely_vs_luna": (
                spot_minus_luna / (b_a_15["wins"] - b_a_15["losses"])
                if spot_minus_luna is not None and b_a_15["wins"] > b_a_15["losses"] else None),
            "spot_minus_luna_total_usd": spot_minus_luna,
            "spot_usd_per_joint_timely_success": usd_per_joint_spot,
            "astra_usd_per_joint_timely_success": usd_per_joint_astra,
            "spot_over_astra_cost_per_success_ratio": bootstrap["ratio"],
            "spot_over_astra_cost_per_success_ratio_upper_at_1_minus_alpha": bootstrap["upper_bound"],
            "ratio_upper_confidence": 1 - alpha,
            "spot_over_luna_cost_per_success_ratio": (
                totals["spot_advisor"]["usd_per_timely_success"]
                / totals["luna_only"]["usd_per_timely_success"]
                if totals["spot_advisor"]["usd_per_timely_success"] is not None
                and totals["luna_only"]["usd_per_timely_success"] not in (None, 0)
                and all_prices_positive else None),
            "bootstrap_draws": bootstrap["draws"],
            "bootstrap_defined_draws": bootstrap["defined_draws"],
        },
        "gates": gates,
        "passes": all(gates.values()),
    }
