"""Regression controls for the matched-study budget, blinding and release rules."""

import math
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from eval.peer251 import meter
from eval.peer251.controls import repair_controls_pass
from eval.peer251.register import assign
from eval.peer251.score import binomial_lower, mcnemar, paired_lower, ratio, score
from eval.peer251.sources import verify
from eval.peer251.study import pilot_forecast
from eval.peer251.subroute import provider_id


def test_repair_control_requires_named_regression_results_on_both_runs():
    matched = {
        "fail_to_pass": {"assigned": 1, "passed": 1},
        "pass_to_pass": {"assigned": 2, "passed": 2},
    }
    reference = {"upstream_results": 3, "matched_tests": matched}
    empty = {
        "upstream_results": 3,
        "matched_tests": {
            **matched,
            "fail_to_pass": {"assigned": 1, "passed": 0, "failed": 1},
        },
    }
    row = {
        "reference": True,
        "empty": False,
        "reference_counts": reference,
        "empty_counts": empty,
    }
    assert repair_controls_pass(row)
    assert not repair_controls_pass(
        {**row, "empty_counts": {**empty, "upstream_results": 0}}
    )
    assert not repair_controls_pass({**row, "empty_counts": reference})


def usage(inputs=100, outputs=50):
    return {
        "input_tokens": inputs,
        "output_tokens": outputs,
        "total_tokens": inputs + outputs,
        "input_tokens_details": {
            "cached_tokens": 20,
            "cache_write_tokens": 10,
            "cache_write_tokens_details": {"ttl_30m_tokens": 6, "ttl_12h_tokens": 4},
        },
        "output_tokens_details": {"reasoning_tokens": 25},
    }


def receipt(tag="a"):
    return {
        "model": meter.ASTRA,
        "provider_id": "resp_" + tag * 40,
        "effort": "high",
        "status": "completed",
        "usage": usage(),
        "output_cap": 8192,
    }


def test_pricing_counts_cache_durations_and_reasoning_once():
    assert meter.charge(meter.ASTRA, usage()) == 2_708_000
    u = usage()
    u["input_tokens_details"].pop("cache_write_tokens_details")
    with pytest.raises(ValueError):
        meter.charge(meter.ASTRA, u)
    u = usage()
    u["output_tokens_details"]["reasoning_tokens"] = 51
    with pytest.raises(ValueError):
        meter.charge(meter.ASTRA, u)


def test_reservation_keeps_unknown_attempts_and_rejects_wrong_effort(tmp_path):
    ledger = meter.Ledger(tmp_path / "ledger.db")
    key = ledger.reserve("pilot", "test", meter.ASTRA, "high", 1000, 8192)
    with pytest.raises(ValueError):
        ledger.settle(key, {**receipt(), "effort": "medium"})
    with pytest.raises(ValueError):
        ledger.settle(key, {**receipt(), "output_cap": None})
    assert ledger.rows()[0]["paid"] is None
    ledger.settle(key, receipt())
    ledger.settle(key, receipt())
    with pytest.raises(ValueError):
        ledger.settle(key, receipt("b"))
    assert ledger.rows()[0]["paid"] == 2_708_000
    assert meter.Ledger(tmp_path / "ledger.db").rows()[0]["paid"] == 2_708_000


def test_simultaneous_reservations_cannot_overrun_bucket(tmp_path, monkeypatch):
    path = tmp_path / "l.db"
    meter.Ledger(path).db.close()
    monkeypatch.setitem(meter.BUCKETS, "pilot", 1)
    start = threading.Barrier(2)

    def reserve(_):
        ledger = meter.Ledger(path)
        start.wait()
        try:
            ledger.reserve("pilot", "parallel", meter.ASTRA, "high", 10000, 15000)
            return True
        except ValueError:
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(reserve, range(2))) == [False, True]


def test_paired_statistics_include_failed_attempt_cost_and_bounded_zero():
    assert mcnemar(5, 0) == 0.03125 and mcnemar(0, 0) == 1
    assert binomial_lower(0, 48, 0.025) == 0
    assert -0.10 < paired_lower(0, 0, 48) < -0.05
    cells = [
        ({"success": True, "usd": 1}, {"success": True, "usd": 2}),
        ({"success": False, "usd": 3}, {"success": True, "usd": 2}),
    ]
    assert ratio(cells, "usd") == 2
    assert math.isinf(ratio([(cells[1][0], cells[0][1])], "usd"))
    assert math.isinf(
        ratio([({"success": True, "usd": 0}, {"success": True, "usd": 0})], "usd")
    )


def test_roster_arms_seal_and_missing_episodes_fail_closed(tmp_path):
    banks = [
        [{"family": f"{domain}-{i}", "routine": i < 8} for i in range(32)]
        for domain in ("lookup", "repair")
    ]
    roster = assign(*banks)
    assert sum(len(r["secondary_arms"]) for r in roster) == 36
    assert len([r for r in roster if r["split"] == "confirmation"]) == 16
    assert roster == assign(*banks)
    with pytest.raises(ValueError, match="Missing assignments"):
        score(roster, [], [], tmp_path)
    with pytest.raises(ValueError, match="Roster"):
        score([*roster, roster[0]], [], [], tmp_path)


def test_source_grade_requires_the_opened_passage_and_exact_answer():
    case = {"url": "https://example.org/official", "answer": "tomllib.load"}
    passage = "Read from an open binary file using tomllib.load."
    reference = {
        "url": case["url"],
        "passage": 1,
        "answer": case["answer"],
        "quote": passage,
    }
    assert verify(case, reference, {(case["url"], 1): passage})
    assert not verify(case, reference, {})
    assert not verify(
        case, {**reference, "answer": "tomllib.loads"}, {(case["url"], 1): passage}
    )
    assert not verify(
        case,
        {**reference, "url": "https://example.org/unofficial"},
        {(case["url"], 1): passage},
    )


def test_forecast_missing_and_zero_are_distinct():
    costs = pilot_forecast(
        [{"domain": "lookup", "arm": "spot", "usd": 0, "complete_receipts": True}],
        meter.BUCKETS,
    )
    assert (
        costs["main"]["fits"] is None
        and "lookup/spot" not in costs["main"]["missing_pilot_cells"]
    )
    with pytest.raises(ValueError):
        pilot_forecast(
            [{"domain": "repair", "arm": "spot", "usd": 0, "complete_receipts": False}],
            meter.BUCKETS,
        )
    with pytest.raises(ValueError):
        provider_id("resp_gateway_only")
