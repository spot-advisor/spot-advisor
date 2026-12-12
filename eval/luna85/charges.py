"""Reconcile provider receipts and estimate request-level Standard API charges."""

import json
from collections import defaultdict
from decimal import Decimal
from pathlib import Path


_RATE_CARD = json.loads((Path(__file__).with_name("standard-usd.json")).read_text(encoding="utf-8"))
_ROLES = {"parent", "child", "advisor", "retry", "verification"}
_TOKEN_FIELDS = ("input_tokens", "output_tokens", "cached_input_tokens", "cache_write_input_tokens")
_ZERO = Decimal("0")
_MILLION = Decimal("1000000")


def _nonempty_id(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _usage_charge(model, usage):
    """Return (exact USD Decimal, total tokens), or None when usage is unpriceable."""
    if not isinstance(usage, dict):
        return None
    counts = {}
    for field in _TOKEN_FIELDS:
        value = usage.get(field)
        if type(value) is not int or value < 0:
            return None
        counts[field] = value

    input_tokens = counts["input_tokens"]
    output_tokens = counts["output_tokens"]
    cached = counts["cached_input_tokens"]
    writes = counts["cache_write_input_tokens"]
    reasoning = usage.get("reasoning_output_tokens", 0)
    if (type(reasoning) is not int or reasoning < 0 or input_tokens + output_tokens <= 0 or
            cached + writes > input_tokens or reasoning > output_tokens):
        return None

    short = usage.get("cache_write_30m_tokens", 0)
    long = usage.get("cache_write_12h_tokens", 0)
    if type(short) is not int or type(long) is not int or short < 0 or long < 0:
        return None
    if short + long != writes:
        return None
    # When writes are positive both TTL buckets must have been explicitly supplied.
    if writes and ("cache_write_30m_tokens" not in usage or "cache_write_12h_tokens" not in usage):
        return None

    rates = _RATE_CARD["models"].get(model)
    if rates is None:
        return None
    tier = "long" if input_tokens > _RATE_CARD["long_context_input_tokens_exclusive"] else "short"
    rate = rates[tier]
    total = (
        Decimal(input_tokens - cached - writes) * Decimal(rate["input"])
        + Decimal(cached) * Decimal(rate["cached_input"])
        + Decimal(short) * Decimal(rate["cache_write_30m"])
        + Decimal(long) * Decimal(rate["cache_write_12h"])
        + Decimal(output_tokens) * Decimal(rate["output"])
    ) / _MILLION
    # reasoning_output_tokens is a subset of output_tokens and is intentionally not added again.
    return total, input_tokens + output_tokens


def total(assigned_ids, receipts):
    """Reconcile assigned provider attempts with receipts and sum their USD estimates.

    ``assigned_ids`` is the canonical list of attempts that may have reached a provider.
    Receipts must match those IDs exactly; absent receipts are reported in ``missing`` and
    make overall totals unknown. A mismatched or unsupported model, or incomplete/ambiguous
    usage, also makes the affected totals unknown rather than zero.
    """
    if not isinstance(assigned_ids, list):
        raise ValueError("assigned_ids must be a list")
    expected = [_nonempty_id(value, "assigned attempt_id") for value in assigned_ids]
    if len(set(expected)) != len(expected):
        raise ValueError("duplicate assigned attempt_id")
    if not isinstance(receipts, list):
        raise ValueError("receipts must be a list")
    if not expected:
        if receipts:
            raise ValueError("receipt supplied without an assigned attempt")
        return {"api_equivalent_usd": None, "total_tokens": None, "by_role_usd": {}, "missing": []}

    assigned = set(expected)
    by_attempt = {}
    response_ids = set()
    for receipt in receipts:
        if not isinstance(receipt, dict):
            raise ValueError("each receipt must be an object")
        attempt_id = _nonempty_id(receipt.get("attempt_id"), "receipt attempt_id")
        if attempt_id not in assigned:
            raise ValueError(f"unexpected receipt attempt_id: {attempt_id}")
        if attempt_id in by_attempt:
            raise ValueError(f"duplicate receipt for attempt_id: {attempt_id}")
        response_id = receipt.get("response_id")
        if response_id is not None:
            response_id = _nonempty_id(response_id, "response_id")
            if response_id in response_ids:
                raise ValueError(f"duplicate response_id: {response_id}")
            response_ids.add(response_id)
        role = receipt.get("role")
        if not isinstance(role, str) or role not in _ROLES:
            raise ValueError(f"invalid role for attempt_id: {attempt_id}")
        by_attempt[attempt_id] = receipt

    missing = [attempt_id for attempt_id in expected if attempt_id not in by_attempt]
    role_totals = defaultdict(lambda: _ZERO)
    unknown_roles = set()
    overall = _ZERO
    token_total = 0
    all_priceable = not missing
    for attempt_id in expected:
        receipt = by_attempt.get(attempt_id)
        if receipt is None:
            all_priceable = False
            continue
        model = receipt.get("model")
        requested_model = receipt.get("requested_model")
        usage = (_usage_charge(model, receipt.get("usage"))
                 if isinstance(model, str) and model == requested_model else None)
        if usage is None:
            all_priceable = False
            unknown_roles.add(receipt["role"])
            continue
        charge, tokens = usage
        overall += charge
        token_total += tokens
        role_totals[receipt["role"]] += charge

    # Missing receipts have no trustworthy role assignment; avoid presenting role subtotals
    # as complete in that case. Known roles remain available when only a different role's
    # returned usage is unpriceable.
    if missing:
        by_role_usd = {}
    else:
        by_role_usd = {
            role: None if role in unknown_roles else float(charge)
            for role, charge in role_totals.items()
        }
        for role in unknown_roles:
            by_role_usd.setdefault(role, None)

    return {
        "api_equivalent_usd": float(overall) if all_priceable else None,
        "total_tokens": token_total if all_priceable else None,
        "by_role_usd": by_role_usd,
        "missing": missing,
    }
