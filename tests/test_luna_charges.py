import json
from decimal import Decimal
from pathlib import Path

import pytest

from eval.luna85.charges import total


def receipt(attempt_id="a1", *, role="parent", model="gpt-6-luna", requested_model=None,
            usage=None, response_id="resp-a1"):
    return {
        "attempt_id": attempt_id,
        "response_id": response_id,
        "role": role,
        "model": model,
        "requested_model": requested_model if requested_model is not None else model,
        "usage": usage if usage is not None else {
            "input_tokens": 100,
            "output_tokens": 50,
            "cached_input_tokens": 20,
            "cache_write_input_tokens": 30,
            "reasoning_output_tokens": 10,
            "cache_write_30m_tokens": 10,
            "cache_write_12h_tokens": 20,
        },
    }


def test_request_charge_accounts_for_cache_and_counts_reasoning_once():
    row = receipt()
    result = total(["a1"], [row])
    expected = (50 * Decimal("0.10") + 20 * Decimal("0.01") +
                10 * Decimal("0.125") + 20 * Decimal("0.25") + 50 * Decimal("0.50")) / 1_000_000
    assert result == {
        "api_equivalent_usd": float(expected),
        "total_tokens": 150,
        "by_role_usd": {"parent": float(expected)},
        "missing": [],
    }


def test_missing_usage_and_missing_receipt_leave_totals_unknown():
    no_usage = receipt(usage=None)
    no_usage["usage"] = None
    result = total(["a1"], [no_usage])
    assert result["api_equivalent_usd"] is None and result["total_tokens"] is None
    assert result["by_role_usd"] == {"parent": None}
    incomplete = receipt(usage={})
    assert total(["a1"], [incomplete])["api_equivalent_usd"] is None
    result = total(["a1", "a2"], [receipt()])
    assert result["api_equivalent_usd"] is None and result["total_tokens"] is None
    assert result["by_role_usd"] == {} and result["missing"] == ["a2"]
    assert total([], []) == {"api_equivalent_usd": None, "total_tokens": None,
                             "by_role_usd": {}, "missing": []}


def test_model_mismatch_is_unpriceable():
    row = receipt(requested_model="gpt-6.3-astra")
    result = total(["a1"], [row])
    assert result["api_equivalent_usd"] is None and result["total_tokens"] is None
    assert result["by_role_usd"] == {"parent": None}


@pytest.mark.parametrize("receipts", [
    [receipt(), receipt(response_id="resp-other")],
    [receipt(), receipt(attempt_id="a2", response_id="resp-a1")],
])
def test_duplicate_attempt_or_response_billing_is_rejected(receipts):
    with pytest.raises(ValueError):
        total(["a1", "a2"], receipts)


def test_conflicting_and_malformed_ids_are_rejected():
    for assigned, rows in (
        (["a1", "a1"], []),
        (["a1"], [receipt(attempt_id="unexpected")]),
        (["a1"], [{**receipt(), "attempt_id": " "}]),
    ):
        with pytest.raises(ValueError):
            total(assigned, rows)


def test_positive_cache_writes_require_exact_ttl_split():
    row = receipt()
    del row["usage"]["cache_write_12h_tokens"]
    result = total(["a1"], [row])
    assert result["api_equivalent_usd"] is None
    row["usage"]["cache_write_12h_tokens"] = 19
    assert total(["a1"], [row])["api_equivalent_usd"] is None


def test_long_context_rate_applies_only_above_272k_to_full_request():
    base = {"input_tokens": 272_000, "output_tokens": 100, "cached_input_tokens": 0,
            "cache_write_input_tokens": 0, "reasoning_output_tokens": 40}
    short = receipt(model="gpt-6.2-sol", usage=base)
    long_usage = {**base, "input_tokens": 272_001}
    long = receipt(attempt_id="a2", model="gpt-6.2-sol", requested_model="gpt-6.2-sol",
                  usage=long_usage, response_id="resp-a2")
    results = total(["a1", "a2"], [short, long])
    assert results["api_equivalent_usd"] == pytest.approx(
        (272_000 * 2 + 100 * 10 + 272_001 * 4 + 100 * 15) / 1_000_000)


def test_all_roles_aggregate_and_unknown_model_does_not_zero_fill():
    roles = ("parent", "child", "advisor", "retry", "verification")
    rows = [receipt(f"a{i}", role=role, response_id=f"r{i}") for i, role in enumerate(roles)]
    result = total([r["attempt_id"] for r in rows], rows)
    assert set(result["by_role_usd"]) == set(roles)
    assert result["api_equivalent_usd"] == pytest.approx(sum(result["by_role_usd"].values()))

    rows[-1]["model"] = "unsupported"
    result = total([r["attempt_id"] for r in rows], rows)
    assert result["api_equivalent_usd"] is None
    assert result["by_role_usd"]["verification"] is None


def test_rate_card_is_versioned_and_limited_to_requested_models():
    path = Path(__file__).resolve().parents[1] / "eval/luna85/standard-usd.json"
    rates = json.loads(path.read_text(encoding="utf-8"))
    assert rates["version"] == "2026-12-12"
    assert set(rates["models"]) == {"gpt-6-luna", "gpt-6.3-astra", "gpt-6.2-sol"}


def test_reasoning_cannot_exceed_output_or_bool_pass_as_token_count():
    row = receipt()
    row["usage"]["reasoning_output_tokens"] = 51
    assert total(["a1"], [row])["api_equivalent_usd"] is None
    row = receipt()
    row["usage"]["input_tokens"] = True
    assert total(["a1"], [row])["api_equivalent_usd"] is None
