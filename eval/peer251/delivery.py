"""Separate verified artifact quality from a cleanly delivered agent result."""

from __future__ import annotations

import re

DELIVERY_POLICY = {
    "version": 1,
    "requires_clean_submission": True,
    "tier_promotion": "no_matched_delivery_loss",
    "missing": "unresolved",
}


def delivery_fields(episode, receipts):
    """Derive delivery from recorded facts; missing human or terminal data stays unknown."""
    statuses = [
        receipt.get("status") if isinstance(receipt, dict) else None
        for receipt in receipts
    ]
    explicit = episode.get("terminal_status")
    error = episode.get("error")
    if explicit == "incomplete" or "incomplete" in statuses:
        terminal = "incomplete"
    elif explicit == "failed" or "failed" in statuses:
        terminal = "failed"
    elif error or explicit == "error":
        terminal = "error"
    elif explicit == "timeout":
        terminal = "timeout"
    elif explicit == "unknown":
        terminal = "unknown"
    elif (
        explicit in (None, "completed")
        and statuses
        and all(status == "completed" for status in statuses)
        and "error" in episode
    ):
        terminal = "completed"
    else:
        terminal = "unknown"

    submitted = episode.get("submitted")
    submitted = submitted if type(submitted) is bool else None
    patch_passed = episode.get("patch_passed")
    patch_passed = patch_passed if type(patch_passed) is bool else None
    artifact_passed = episode.get("artifact_passed", patch_passed)
    artifact_passed = artifact_passed if type(artifact_passed) is bool else None
    timed_success = episode.get("observed_grade", episode.get("success"))
    timed_success = timed_success if type(timed_success) is bool else None
    handoff = episode.get("human_handoff")
    handoff = handoff if type(handoff) is bool else None
    reason = episode.get("terminal_reason")
    reason = (
        reason
        if isinstance(reason, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", reason)
        else None
    )
    provider_id = episode.get("terminal_provider_id")
    provider_id = (
        provider_id
        if isinstance(provider_id, str)
        and re.fullmatch(r"resp_[0-9a-f]{20,96}", provider_id)
        else None
    )
    if (
        timed_success is False
        or submitted is False
        or error
        or terminal in {"incomplete", "failed", "error", "timeout"}
    ):
        delivered = False
    elif (
        timed_success is True
        and submitted is True
        and terminal == "completed"
        and "error" in episode
    ):
        delivered = True
    else:
        delivered = None
    return {
        "artifact_passed": artifact_passed,
        "patch_passed": patch_passed,
        "terminal_status": terminal,
        "terminal_reason": reason,
        "terminal_provider_id": provider_id,
        "submitted": submitted,
        "delivered_success": delivered,
        "human_handoff": handoff,
    }


def paired_delivery_gate(rows, candidate, baseline, families):
    """A matched gate stays unresolved when any assigned outcome or baseline is missing."""
    if not families or len(families) != len(set(families)) or candidate == baseline:
        raise ValueError(
            "Provide distinct arms and a nonempty unique family assignment"
        )
    cells = {}
    for row in rows:
        key = (row.get("family"), row.get("arm"))
        if key in cells:
            raise ValueError("Duplicate matched delivery outcome")
        cells[key] = row.get("delivered_success")
    missing = [
        f"{family}/{arm}"
        for family in families
        for arm in (candidate, baseline)
        if type(cells.get((family, arm))) is not bool
    ]
    if missing:
        return {"pass": None, "reason": "missing_outcomes", "missing": missing}
    wins = sum(
        cells[family, candidate] and not cells[family, baseline] for family in families
    )
    losses = sum(
        cells[family, baseline] and not cells[family, candidate] for family in families
    )
    baseline_successes = sum(cells[family, baseline] for family in families)
    result = {
        "families": len(families),
        "wins": wins,
        "losses": losses,
        "ties": len(families) - wins - losses,
        "baseline_delivered": baseline_successes,
    }
    if not baseline_successes:
        return {**result, "pass": None, "reason": "no_delivered_baseline"}
    return {**result, "pass": losses == 0, "reason": "matched_observations_only"}


def delivery_summary(rows, arms):
    """Report delivery and observed handoffs without treating missing information as zero."""
    result = {}
    for arm in arms:
        group = [row for row in rows if row.get("arm") == arm]
        result[arm] = {
            "assigned": len(group),
            "delivered": sum(row.get("delivered_success") is True for row in group),
            "not_delivered": sum(
                row.get("delivered_success") is False for row in group
            ),
            "delivery_unknown": sum(
                type(row.get("delivered_success")) is not bool for row in group
            ),
            "delivered_handoff_free_recorded": sum(
                row.get("delivered_success") is True
                and row.get("human_handoff") is False
                for row in group
            ),
            "handoff_unknown": sum(
                type(row.get("human_handoff")) is not bool for row in group
            ),
        }
    return result
