"""Separately reconstruct historical comparisons from the sanitized source records."""

import gzip
import json
from collections import defaultdict
from decimal import Decimal

import pytest

from eval.luna85.evidence import OUT, verify


def test_clean_checkout_replays_evidence():
    result = verify()
    assert result["study_dispatches"] == 0
    assert not result["savings_established"]


def test_independent_arithmetic_and_consultation_overlap():
    records = defaultdict(dict)
    with gzip.open(OUT / "assignments.jsonl.gz", "rt", encoding="utf8") as stream:
        for line in stream:
            row = json.loads(line)
            assert row["arm"] not in records[row["case_key"]]
            records[row["case_key"]][row["arm"]] = row
    prices = json.loads((OUT / "pricing.json").read_bytes(), parse_float=Decimal)
    observed = json.loads((OUT / "archive22.json").read_bytes())
    assert len(records) == 40 and all(len(v) == 4 for v in records.values())

    def timely(row):
        return row["accepted"] is True and 0 <= row["wall_seconds"] <= 900

    costs = defaultdict(Decimal)
    used = both = wins = same = 0
    for arms in records.values():
        a, b = arms["luna_only"], arms["spot_advisor"]
        asked = any(x["kind"] == "advisor" for x in b["attempts"])
        used += asked
        both += asked and timely(a) and timely(b)
        wins += asked and timely(b) and not timely(a)
        if not all(timely(t) and t["attempts"] and not t["unresolved"] for t in arms.values()):
            continue
        same += 1
        for arm, row in arms.items():
            for request in row["attempts"]:
                assert request["model"] == request["requested_model"]
                unit = prices["models"][request["model"]]
                u = request["usage"]
                read, write = u["cached_input_tokens"], u["cache_write_input_tokens"]
                base = u["input_tokens"] - read - write
                assert base >= 0 and u["input_tokens"] <= prices["long_input_threshold"]
                costs[arm] += (unit["cache_read"] * read + unit["cache_write"] * write
                               + unit["input"] * base + unit["output"] * u["output_tokens"]) / Decimal(1_000_000)
    common = observed["jointly_timely_and_fully_metered"]
    assert common["intersection_case_count"] == same == 34
    assert used == both == 14 and wins == 0
    for arm, amount in costs.items():
        assert common["arms"][arm]["api_equivalent_metered_usd"] == pytest.approx(float(amount), abs=1e-10)
