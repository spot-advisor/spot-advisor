"""Export redacted pilot evidence and replay USD and raw advisor token totals from provider receipts."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from .clients import VENDOR
from .controls import repair_controls_pass
from .delivery import delivery_fields
from .meter import ADVISOR_MODELS, ASTRA, CARD, LUNA, POLICY_MODELS, ROOT, SCALE, TERRA, Ledger, charge
from .register import sha
from .study import pilot_forecast
from .meter import BUCKETS
from .subroute import LUNA_CAP, RAW_ID

ARCHIVE = ROOT / "eval/results/peer251"


def qualified_repair(verdict, counts):
    if verdict == "patch_rejected":
        return True
    if verdict not in {"passed", "verifier_failed"} or not counts:
        return False
    groups = counts.get("matched_tests", {})
    if (
        set(groups) != {"fail_to_pass", "pass_to_pass"}
        or not groups["fail_to_pass"]["assigned"]
    ):
        return False
    for group in groups.values():
        passed = group["passed"]
        failed = group.get("failed", 0 if passed == group["assigned"] else None)
        if failed is None or passed + failed != group["assigned"]:
            return False
    failures = sum(group.get("failed", 0) for group in groups.values())
    if verdict == "passed":
        return (
            failures == 0 and counts["exit"] == 0 and counts["reward"] in {"1", "1.0"}
        )
    return failures > 0 and counts["exit"] != 0 and counts["reward"] in {"0", "0.0"}


def write(file, obj):
    file.write_bytes(
        (json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()
    )


def totals(attempts):
    paid = advisor_paid = advisor_tokens = executor_tokens = held = 0
    known = 0
    for row in attempts:
        receipt = row["receipt"]
        if not receipt:
            held += row["reserved_nano_usd"]
            continue
        amount = charge(receipt["model"], receipt["usage"])
        if amount != row["settled_nano_usd"]:
            raise ValueError(
                "Stored settlement does not reproduce from the frozen rate card"
            )
        paid += amount
        known += 1
        raw = receipt["usage"]["total_tokens"]
        if receipt["model"] == "gpt-6-luna":
            executor_tokens += raw
        else:
            advisor_tokens += raw
            advisor_paid += amount
    return {
        "dispatches": len(attempts),
        "known_receipts": known,
        "unknown_receipts": len(attempts) - known,
        "known_usd": paid / SCALE,
        "open_reservations_usd": held / SCALE,
        "known_executor_tokens": executor_tokens,
        "known_advisor_tokens": advisor_tokens,
        "known_advisor_usd": advisor_paid / SCALE,
    }


def matched_receipt(row, advisor_model):
    """Only completed native receipts on the registered model and effort can forecast spend."""
    receipt = row.get("receipt") or {}
    model = receipt.get("model")
    if model not in {LUNA, advisor_model}:
        return False
    effort = "max" if model == LUNA else "high"
    cap = receipt.get("output_cap")
    return (
        row.get("requested_model") == model
        and row.get("requested_effort") == effort
        and receipt.get("effort") == effort
        and receipt.get("status") == "completed"
        and isinstance(receipt.get("provider_id"), str)
        and bool(RAW_ID.fullmatch(receipt["provider_id"]))
        and type(cap) is int
        and cap > 0
        and receipt["usage"]["output_tokens"] <= cap
    )


def expected_advisor(record, forecast_model):
    if record["arm"].endswith("-tiered") and record.get("tier_kind") is not None:
        return POLICY_MODELS.get(record["tier_kind"])
    return forecast_model


def executor_headroom_usd(rows, ceiling):
    """Allowance for more output on the observed executor call count, not a hard forecast cap."""
    if type(ceiling) is not int or ceiling <= 0:
        raise ValueError("Missing or invalid executor output ceiling")
    rate = CARD["models"][LUNA]["output"]
    nano = sum(
        int(max(0, ceiling - row["receipt"]["usage"]["output_tokens"]) * rate * (SCALE // 1_000_000))
        for row in rows if row.get("receipt") and row["receipt"].get("model") == LUNA
    )
    return nano / SCALE


def replay(archive):
    data = json.loads((archive / "pilot.json").read_bytes())
    if data.get("delivery_reporting_version") not in (None, 1):
        raise ValueError("Unknown delivery-reporting version")
    all_rows = data["attempts"]
    ids = [r["id"] for r in all_rows]
    provider = [r["receipt"]["provider_id"] for r in all_rows if r["receipt"]]
    if len(ids) != len(set(ids)) or len(provider) != len(set(provider)):
        raise ValueError("Duplicate dispatch or provider receipt")
    by_id = {r["id"]: r for r in all_rows}
    forecast_model = data.get("forecast_advisor_model")
    summary = []
    cells = []
    seen = set()
    for e in data["episodes"]:
        if seen.intersection(e["attempts"]):
            raise ValueError("Dispatch reused across episodes")
        seen.update(e["attempts"])
        rows = [by_id[tag] for tag in e["attempts"]]
        if {r["client"].split("/")[0] for r in rows} != {e["run"]}:
            raise ValueError("Episode ledger incomplete or belongs to a different run")
        expected = {r["id"] for r in all_rows if r["client"].split("/")[0] == e["run"]}
        if set(e["attempts"]) != expected:
            raise ValueError("Episode omitted a dispatch")
        amount = totals(rows)
        expected_model = expected_advisor(e, forecast_model)
        summary.append(
            {
                k: e[k]
                for k in (
                    "run",
                    "family",
                    "domain",
                    "arm",
                    "observed_grade",
                    "grade_qualified",
                    "opportunities",
                    "first_action",
                    "elapsed_seconds",
                )
            }
            | amount
        )
        if data.get("delivery_reporting_version") == 1:
            summary[-1].update(delivery_fields(e, [r.get("receipt") for r in rows]))
            summary[-1]["projected_additional_executor_headroom_usd"] = executor_headroom_usd(
                rows, data.get("executor_output_ceiling")
            )
        if (
            e["run"].startswith("native-")
            and e["grade_qualified"]
            and amount["unknown_receipts"] == 0
            and (
                forecast_model is None
                or (
                    e.get("closed") is True
                    and not e.get("error")
                    and expected_model in ADVISOR_MODELS
                    and e.get("advisor_model") in (None, expected_model)
                    and all(
                        matched_receipt(r, expected_model)
                        and r["client"].endswith(
                            "/executor" if r["receipt"]["model"] == LUNA else "/advisor"
                        )
                        for r in rows
                    )
                    and (
                        e["opportunities"] > 0
                        or all(r["receipt"]["model"] == LUNA for r in rows)
                    )
                )
            )
        ):
            cells.append(
                {
                    "domain": e["domain"],
                    "arm": e["arm"],
                    "usd": amount["known_usd"] + (
                        executor_headroom_usd(rows, data.get("executor_output_ceiling"))
                        if data.get("delivery_reporting_version") == 1 else 0
                    ),
                    "observed_advisor_usd": amount["known_advisor_usd"],
                    "complete_receipts": True,
                }
            )
    canaries = []
    for c in data.get("repair_canaries", []):
        rows = [by_id[t] for t in c["attempts"]]
        if not rows or any(
            r["client"].split("/")[0] != "active-canary-" + c["arm"] for r in rows
        ):
            raise ValueError("Canary dispatch mismatch")
        if {
            r["id"]
            for r in all_rows
            if r["client"].split("/")[0] == "active-canary-" + c["arm"]
        } != set(c["attempts"]):
            raise ValueError("Canary omitted a dispatch")
        canaries.append(
            {k: c[k] for k in ("family", "arm", "success", "tests", "elapsed_seconds")}
            | totals(rows)
        )
    calibrations = []
    for c in data.get("advisor_calibrations", []):
        rows = [by_id[t] for t in c["attempts"]]
        run = c["run"]
        if (
            not rows
            or not re.fullmatch(
                r"calibration-(?:terra|sol|astra)-" + re.escape(c["arm"]) + r"(?:-retry\d+)?",
                run,
            )
            or any(r["client"].split("/")[0] != run for r in rows)
            or {r["id"] for r in all_rows if r["client"].split("/")[0] == run}
            != set(c["attempts"])
        ):
            raise ValueError("Calibration omitted or crossed a dispatch")
        amount = totals(rows)
        expected_model = expected_advisor(c, forecast_model)
        qualified = (
            c["advisor_opportunities"] == 1
            and c.get("advisor_returned") is True
            and (
                forecast_model != ASTRA
                or bool(re.fullmatch(r"[0-9a-f]{64}", c.get("advisor_output_sha256") or ""))
            )
            and expected_model in ADVISOR_MODELS
            and c.get("advisor_model") in (None, expected_model)
            and (
                forecast_model != ASTRA
                or not c["arm"].endswith("-tiered")
                or expected_model == POLICY_MODELS["tool_choice"]
            )
            and amount["unknown_receipts"] == 0
            and amount["known_advisor_tokens"] > 0
            and amount["known_advisor_usd"] > 0
            and all(
                matched_receipt(r, expected_model)
                and r["client"].endswith(
                    "/executor" if r["receipt"]["model"] == LUNA else "/advisor"
                )
                for r in rows
            )
        )
        calibrations.append(
            {
                k: c[k]
                for k in ("run", "family", "arm", "success", "tests", "elapsed_seconds")
            }
            | {"qualified": qualified}
            | amount
        )
    if forecast_model is not None:
        advisor_costs = {}
        for c in calibrations:
            if c["qualified"]:
                advisor_costs[c["arm"]] = max(
                    advisor_costs.get(c["arm"], 0), c["known_advisor_usd"]
                )
        cells = [
            {
                **cell,
                "usd": cell["usd"]
                + (
                    5 * max(advisor_costs[cell["arm"]], cell["observed_advisor_usd"])
                    if cell["arm"] != "solo"
                    else 0
                ),
            }
            for cell in cells
            if cell["arm"] == "solo" or cell["arm"] in advisor_costs
        ]
    result = {
        "all_pilot_instrumentation": totals(all_rows),
        "episodes": summary,
        "repair_canaries": canaries,
        "forecast": pilot_forecast(cells, BUCKETS),
        "formal_assigned": data["formal_assigned"],
        "formal_scored": data["formal_scored"],
    }
    if forecast_model is not None:
        result["advisor_calibrations"] = calibrations
        result["forecast_advisor_model"] = forecast_model
    return result


def export(run, archive, forecast_model=ASTRA):
    archive.mkdir(parents=True, exist_ok=True)
    rows = []
    for r in Ledger(run / "ledger.db").rows():
        receipt = json.loads(r["receipt"]) if r["receipt"] else None
        if receipt:
            u = receipt["usage"]
            receipt["usage"] = {
                k: u[k]
                for k in (
                    "input_tokens",
                    "input_tokens_details",
                    "output_tokens",
                    "output_tokens_details",
                    "total_tokens",
                )
            }
        rows.append(
            {
                "id": r["id"],
                "bucket": r["bucket"],
                "client": r["client"],
                "requested_model": r["model"],
                "requested_effort": r["effort"],
                "reserved_nano_usd": r["hold"],
                "settled_nano_usd": r["paid"],
                "receipt": receipt,
            }
        )
    controls = {}
    for path in sorted(run.glob("controls-*/controls.json")):
        controls[path.parent.name] = json.loads(path.read_bytes())
    sources = controls.get("controls-lookup", [])
    good_source = bool(sources) and all(
        x["reference"] and not x["wrong_answer"] and not x["unopened"] for x in sources
    )
    repairs = controls.get("controls-pilot", {})
    good_repair = repair_controls_pass(repairs)
    episodes = []
    for f in sorted(run.glob("*/episode.json")):
        e = json.loads(f.read_bytes())
        e["observed_grade"] = e.pop("success")
        e["grade_qualified"] = good_source if e["domain"] == "lookup" else good_repair
        e["run"] = f.parent.name
        grade = json.loads((f.parent / "grade.json").read_bytes())
        e["artifact_passed"] = grade.get("success")
        e["patch_passed"] = grade.get("success") if e["domain"] == "repair" else None
        if (
            e["output_sha256"] != grade["output_sha256"]
            or sha((f.parent / "grade.json").read_bytes()) != e["grade_sha256"]
        ):
            raise ValueError("Saved pilot grade does not match its hash")
        if e["domain"] == "repair":
            graded = f.parent
            selection = f.parent / "regrade-selection.json"
            if selection.exists():
                record = json.loads(selection.read_bytes())
                selected = (f.parent / record["path"]).resolve()
                if (
                    f.parent / "regrades"
                ).resolve() not in selected.parents or selected.name != "grade.json":
                    raise ValueError("Selected pilot regrade is outside the run")
                if sha(selected.read_bytes()) != record["sha256"]:
                    raise ValueError("Selected pilot regrade changed")
                graded = selected.parent
            elif (f.parent / "regrade/grade.json").exists():
                graded = f.parent / "regrade"
            if graded != f.parent:
                revised = json.loads((graded / "grade.json").read_bytes())
                if (
                    revised["family"] != e["family"]
                    or revised["output_sha256"] != e["output_sha256"]
                ):
                    raise ValueError("Regrade covers a different pilot artifact")
                e["original_verdict"] = e["verdict"]
                e["artifact_passed"] = revised.get("success")
                e["patch_passed"] = revised.get("success")
                e["regrade_sha256"] = sha((graded / "grade.json").read_bytes())
                e["observed_grade"] = revised["success"] and e["elapsed_seconds"] <= 900
                e["verdict"] = revised["verdict"]
            counts = graded / "verifier-counts.json"
            if counts.exists():
                e["verifier_counts"] = json.loads(counts.read_bytes())
            diagnostic = graded / "verifier-diagnostic.log"
            if diagnostic.exists():
                raw = diagnostic.read_bytes()
                timeout = re.search(rb'"timeout":\s*(\d+)', raw)
                if b'"ERR_MOCHA_TIMEOUT"' in raw and timeout and b"before all" in raw:
                    e["grader_diagnostic"] = {
                        "stage": "before all",
                        "code": "ERR_MOCHA_TIMEOUT",
                        "timeout_ms": int(timeout[1]),
                        "log_sha256": sha(raw),
                    }
            e["grade_qualified"] = good_repair and qualified_repair(
                e["verdict"], e.get("verifier_counts")
            )
        trace = (
            json.loads((f.parent / "actions.json").read_bytes())
            if (f.parent / "actions.json").exists()
            else []
        )
        # Public trace keeps the actual actions and proof hashes. Source/repo content stays in the local snapshot.
        e["action_trace"] = [
            {
                "action": x["action"].get("action"),
                "arguments_sha256": sha(
                    json.dumps(x["action"], sort_keys=True, ensure_ascii=False).encode()
                ),
                "observation_sha256": sha(
                    json.dumps(
                        x["observation"], sort_keys=True, ensure_ascii=False
                    ).encode()
                ),
            }
            for x in trace
        ]
        e.pop("blind_grade", None)
        episodes.append(e)
    write(archive / "controls.json", controls)
    # Formal rows are obtained from a separate authorized collection ledger; this pilot export cannot promote them.
    canaries = [
        json.loads(p.read_bytes())
        for p in sorted(run.glob("active-canary-*/canary.json"))
    ]
    calibrations = []
    for p in sorted(run.glob("calibration-*/canary.json")):
        calibration = json.loads(p.read_bytes()) | {"run": p.parent.name}
        output_hash = calibration.get("advisor_output_sha256")
        if output_hash and sha((p.parent / "advisor-output.txt").read_bytes()) != output_hash:
            raise ValueError("Calibration advice differs from its saved digest")
        calibrations.append(calibration)
    write(
        archive / "pilot.json",
        {
            "rate_card": "eval/tier25/rates.json",
            "delivery_reporting_version": 1,
            "executor_output_ceiling": LUNA_CAP,
            "forecast_advisor_model": forecast_model,
            "formal_assigned": 0,
            "formal_scored": 0,
            "attempts": rows,
            "episodes": episodes,
            "repair_canaries": canaries,
            "advisor_calibrations": calibrations,
        },
    )
    write(archive / "summary.json", replay(archive))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", action="store_true")
    parser.add_argument("--run", type=Path, default=VENDOR)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    parser.add_argument("--advisor-model", choices=(TERRA, ASTRA), default=ASTRA)
    args = parser.parse_args()
    if args.export:
        export(args.run, args.archive, args.advisor_model)
    result = replay(args.archive)
    if result != json.loads((args.archive / "summary.json").read_bytes()):
        raise ValueError("Published summary differs from replay")
    print(json.dumps(result["all_pilot_instrumentation"], indent=2))


if __name__ == "__main__":
    main()
