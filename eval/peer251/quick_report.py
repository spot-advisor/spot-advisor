"""Replay a small, explicitly bounded peer comparison from saved pilot receipts."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import tarfile

from .meter import ASTRA, CARD, LUNA, ROOT, SCALE, charge
from .report import matched_receipt, replay
from .subroute import RAW_ID

FAMILY = "more-itertools-all-unique-falsey-key"
ARMS = ("spot", "oracle", "pal", "history", "second-opinion")
DEFAULT = ROOT / "eval/results/peer251/continuation-20261130/calibration-astra"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def need(condition, message):
    if not condition:
        raise ValueError(message)


def differences(value, baseline):
    if baseline == 0:
        return None
    return round((1 - value / baseline) * 100, 2)


def build(archive):
    archive = Path(archive)
    parent = archive.parent
    approval_dir = parent / "calibration-astra-approval"
    approval = load(approval_dir / "approval.json")
    packet_path = approval_dir / "astra-packet.json"
    packet = load(packet_path)
    roster_path = approval_dir / "astra-roster.json"
    run = load(archive / "astra-run.json")
    need(approval.get("verdict") == "ACCEPT" and
         digest(packet_path) == approval["packets_sha256"]["astra"],
         "The Astra calibration packet does not match its approval")
    review_receipt = approval["receipt"]
    need((review_receipt.get("model"), review_receipt.get("effort"), review_receipt.get("status"))
         == (ASTRA, "high", "completed") and bool(RAW_ID.fullmatch(review_receipt.get("provider_id", "")))
         and charge(ASTRA, review_receipt["usage"]) / SCALE == approval["usd"],
         "The calibration approval lacks a completed, priceable Astra receipt")
    collection = packet["collection"]
    need(packet["files"][collection["roster"]] == digest(roster_path) == run["schedule_sha256"] and
         collection["settings"] == run["settings"] and
         (run["settings"].get("model"), run["settings"].get("effort"),
          run["settings"].get("executor"), run["settings"].get("executor_effort"))
         == (ASTRA, "high", LUNA, "max"), "The frozen roster or requested model routes do not match")
    bundle = approval_dir / "frozen-inputs.tar.gz"
    manifest = load(approval_dir / "frozen-inputs.json")
    need(digest(bundle) == manifest["bundle_sha256"], "The frozen calibration bundle changed")
    with tarfile.open(bundle, mode="r:gz") as frozen:
        member = frozen.getmember("eval/tier25/rates.json")
        need(member.isfile() and member.size <= 100_000, "The frozen rate card is invalid")
        saved_rate = frozen.extractfile(member).read()
    current_rate = (ROOT / "eval/tier25/rates.json").read_bytes()
    need(hashlib.sha256(saved_rate).hexdigest() == packet["files"]["eval/tier25/rates.json"]
         and saved_rate.replace(b"\r\n", b"\n") == current_rate.replace(b"\r\n", b"\n"),
         "The current rate card differs from the approved calibration")
    raw = load(archive / "pilot.json")
    mapping = load(parent / "supplementary-pilot-approval/human-workflow/recovery-pilot/collection/finding-mapping.json")
    need(mapping["calibration_sha256"] == digest(archive / "pilot.json"),
         "The calibration record differs from the saved evidence mapping")
    result = replay(archive)
    rows = {r["id"]: r for r in raw["attempts"]}
    baseline = [r for r in raw["repair_canaries"] if r["arm"] == "solo"]
    need(len(baseline) == 1, "Expected one earlier Luna-only canary")
    baseline = baseline[0]
    evidence = parent / "quick-evidence"
    need(load(evidence / "solo-canary.json") == baseline, "The saved solo canary differs from the pilot")
    baseline_rows = [rows[k] for k in baseline["attempts"]]
    need(bool(baseline_rows) and all(matched_receipt(r, ASTRA) and r["receipt"]["model"] == LUNA
                                    for r in baseline_rows), "The solo baseline lacks completed Luna Max receipts")
    saved_roster = load(roster_path)
    need({r["id"] for r in saved_roster} == {"calibration-astra-" + a for a in ARMS}
         and len(saved_roster) == len(ARMS), "The approved calibration roster differs from the five peers")
    with (archive / "astra-receipts.jsonl").open(encoding="utf-8") as stream:
        terminal = [json.loads(line) for line in stream if line.strip()]
    need(len(terminal) == len(ARMS) and {r["id"] for r in terminal} == {r["id"] for r in saved_roster}
         and all(r.get("done") is True and r.get("model") == ASTRA and isinstance(r.get("text"), str)
                 for r in terminal), "The five advisor terminals are missing or mismatched")
    terminal = {r["id"]: r for r in terminal}
    records = [r for r in raw["advisor_calibrations"] if r["run"] in terminal]
    scored = {r["run"]: r for r in result["advisor_calibrations"] if r["run"] in terminal}
    need(len(records) == len(scored) == len(ARMS), "A recorded peer calibration is missing")
    regrade = load(evidence / "fresh-container-regrade.json")
    regrade_result = regrade["result"]
    need(regrade.get("model_calls") == 0 and set(regrade.get("verified_arms", [])) == {"solo", *ARMS}
         and len(regrade["verified_arms"]) == 6 and regrade_result.get("pass") is True
         and regrade_result.get("tests") == 12 and regrade_result.get("exit") == 0,
         "The independent fresh-container regrade is missing or failed")
    common_hash = regrade_result["code_sha256"]
    need(baseline["family"] == FAMILY and baseline["success"] is True and baseline["tests"] == 12
         and baseline["output_sha256"] == common_hash, "The solo output does not match the regraded repair")
    for row in records:
        name = row["run"]
        run_dir = archive / "calibrations" / name
        native = [rows[k] for k in row["attempts"]]
        advisor_ids = {r["receipt"]["provider_id"] for r in native if r["receipt"]["model"] == ASTRA}
        need(row["family"] == FAMILY and row["success"] is True and row["tests"] == 12
             and row["output_sha256"] == common_hash and scored[name]["qualified"] is True
             and {r["receipt"]["model"] for r in native} == {LUNA, ASTRA}
             and all(matched_receipt(r, ASTRA) for r in native),
             "A peer lacks the same passing repair or matched completed model receipts")
        need(load(run_dir / "canary.json") == {k: v for k, v in row.items() if k != "run"}
             and digest(run_dir / "advisor-output.txt") == row["advisor_output_sha256"]
             and hashlib.sha256(terminal[name]["text"].encode("utf-8")).hexdigest() == row["advisor_output_sha256"]
             and len(terminal[name]["provider_ids"]) == len(advisor_ids)
             and set(terminal[name]["provider_ids"]) == advisor_ids,
             "A saved advisor response or native provider receipt does not match")
    base_score = next(r for r in result["repair_canaries"] if r["arm"] == "solo")
    ordered = [base_score] + [scored["calibration-astra-" + arm] for arm in ARMS]
    metrics = [{"arm": r["arm"], "success": r["success"], "tests_passed": r["tests"],
                "total_usd": r["known_usd"], "advisor_tokens": r["known_advisor_tokens"],
                "advisor_usd": r["known_advisor_usd"], "executor_tokens": r["known_executor_tokens"],
                "native_receipts": r["known_receipts"]} for r in ordered]
    spot = next(r for r in metrics if r["arm"] == "spot")
    comparisons = {r["arm"]: {"total_usd_saved_percent": differences(spot["total_usd"], r["total_usd"]),
                              "advisor_tokens_saved_percent": differences(spot["advisor_tokens"], r["advisor_tokens"])}
                   for r in metrics if r["arm"] != "spot"}
    return {"scope": "One repair family; one observation per arm; advisor calls compulsory; solo earlier.",
            "second_opinion_scope": "Review counterpart only, not the reconciled full workflow.",
            "executor": {"model": LUNA, "effort": "max"}, "advisor": {"model": ASTRA, "effort": "high"},
            "rate_card": {"date": CARD["as_of"], "basis": CARD["basis"], "subscription_invoice": False},
            "independent_regrade": {"tests_passed": 12, "code_sha256": common_hash, "model_calls": 0},
            "rows": metrics, "spot_compared_with": comparisons,
            "formal_scored_at_archive": raw["formal_scored"], "general_winner_established": False,
            "human_time_saved": None}


def readme_view(archive):
    """Count all Astra usage, including its work as a standalone executor."""
    historical = build(archive)
    pilot = load(archive / "pilot.json")
    attempts = {r["id"]: r["receipt"] for r in pilot["attempts"] if r["receipt"]}
    canaries = {r["arm"]: r for r in pilot["advisor_calibrations"]
                if r["run"] == "calibration-astra-" + r["arm"]}
    rows = []
    for metric in historical["rows"]:
        arm = metric["arm"]
        if arm == "solo":
            continue
        record = canaries[arm]
        rows.append({"arm": arm, "success": metric["success"], "tests_passed": metric["tests_passed"],
                     "total_usd": metric["total_usd"], "frontier_tokens": metric["advisor_tokens"],
                     "provider_ids": [attempts[k]["provider_id"] for k in record["attempts"]],
                     "regrade": "../quick-evidence/fresh-container-regrade.json"})

    directory = archive.parent / "astra-only"
    for name, expected in load(directory / "evidence.json").items():
        need(digest(directory / name) == expected, f"The Astra-only evidence changed: {name}")
    approval = load(directory / "approval.json")
    packet = load(directory / "packet.json")
    run = load(directory / "run.json")
    need(approval["packet_sha256"] == digest(directory / "packet.json")
         and approval["advice"].startswith("Verdict: ACCEPT")
         and RAW_ID.fullmatch(approval["request_id"]), "Missing Astra-only dispatch approval")
    collection = packet["collection"]
    need(collection["settings"] == run["settings"] and
         run["schedule_sha256"] == digest(directory / "roster.json") == packet["files"][collection["roster"]],
         "The Astra-only assignment differs from registration")
    record = load(directory / "canary.json")
    native = load(directory / "native-receipts.json")
    terminal = load(directory / "terminal.jsonl")
    regrade = load(directory / "regrade.json")
    need(record["arm"] == "astra-only" and record["family"] == FAMILY
         and record["advisor_opportunities"] == 0 and record["advisor_model"] is None
         and record["output_sha256"] == regrade["code_sha256"]
         and terminal["model"] == ASTRA and terminal["done"] is True
         and json.loads(terminal["text"]) == record["patch"], "Astra-only outcome mismatch")
    ids = [r["provider_id"] for r in native]
    need(len(set(ids)) == len(native) == len(record["attempts"]) == 2
         and set(ids).isdisjoint(i for row in rows for i in row["provider_ids"])
         and ids == terminal["provider_ids"] and all(RAW_ID.fullmatch(i) for i in ids)
         and {r["attempt"] for r in native} == set(record["attempts"])
         and all((r["model"], r["effort"], r["status"], r["output_cap"])
                 == (ASTRA, "high", "completed", 32768) for r in native),
         "Expected two distinct, settled Astra High executor requests")
    rows.append({"arm": "astra-only", "success": record["success"] and regrade["pass"],
                 "tests_passed": regrade["tests"] if regrade["pass"] else None,
                 "total_usd": sum(charge(ASTRA, r["usage"]) for r in native) / SCALE,
                 "frontier_tokens": sum(r["usage"]["total_tokens"] for r in native),
                 "provider_ids": ids, "regrade": "../astra-only/regrade.json"})
    return {"scope": "One repair. Five historical compulsory-advice runs and one new Astra-only run.",
            "second_opinion_scope": historical["second_opinion_scope"], "rate_card": historical["rate_card"],
            "rows": rows, "general_winner_established": False, "human_time_saved": None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT)
    parser.add_argument("--view", choices=("archive", "readme"), default="archive")
    args = parser.parse_args()
    try:
        result = readme_view(args.archive) if args.view == "readme" else build(args.archive)
    except (ValueError, OSError, KeyError, TypeError, StopIteration) as error:
        parser.exit(1, json.dumps({"status": "blocked", "error": str(error)}) + "\n")
    print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
