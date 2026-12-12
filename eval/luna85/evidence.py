"""Reproduce the bounded offline checkpoint, including a sanitized historical attempt ledger."""

import argparse
import gzip
import json
import tempfile
from pathlib import Path

from eval.luna85 import archive22, offline, usability
from eval.luna85.protocol import ROOT, load, sha

OUT = ROOT / "eval/results/subagent-cost-20261212"


def old_harness(folder):
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp)
        for name in ("archive-manifest.json", "pricing.json"):
            (archive / name).write_bytes((folder / name).read_bytes())
        with gzip.open(folder / "assignments.jsonl.gz", "rb") as stream:
            ledger = stream.read(4_000_001)
        if len(ledger) > 4_000_000:
            raise ValueError("Unexpected ledger size")
        (archive / "assignments.jsonl").write_bytes(ledger)
        stats = archive22.replay(archive)
        rows = [json.loads(line) for line in ledger.splitlines()]
        pairs = {}
        for row in rows:
            if row["arm"] in ("luna_only", "spot_advisor"):
                pairs.setdefault(row["case_key"], {})[row["arm"]] = row
        counts = {key: 0 for key in ("both", "assisted_only", "solo_only", "neither", "unknown")}
        used = {"consulted_tasks": 0, "consulted_both_timely": 0, "assisted_only_with_advice": 0}
        for pair in pairs.values():
            a, b = pair["luna_only"]["timely"], pair["spot_advisor"]["timely"]
            category = ("unknown" if None in (a, b) else "both" if a and b else
                        "solo_only" if a else "assisted_only" if b else "neither")
            counts[category] += 1
            if pair["spot_advisor"]["advisor_calls"]:
                used["consulted_tasks"] += 1
                used["consulted_both_timely"] += category == "both"
                used["assisted_only_with_advice"] += category == "assisted_only"
        stats["spot_21_observed_use"] = used
        stats["same_family_luna_vs_spot_21_timely"] = counts
        return stats


def accepted_times():
    """Attribute only the independently observable timing components, retaining residual time."""
    rows = [r for r in offline.load_rows(offline.HISTORY / "evidence.jsonl")
            if r["suite"] == "swe-bench-pro-v2" and r["arm"] == "spot_advisor" and r["accepted"]]
    result = {}
    for group, late in (("timely", False), ("late", True)):
        sample = [r for r in rows if (r["wall_seconds"] > 900) == late]
        advice = sum(c["elapsed_seconds"] for r in sample for c in r["consultations"])
        agent = sum(r["agent_seconds"] for r in sample)
        wall = sum(r["wall_seconds"] for r in sample)
        if not 0 <= advice <= agent <= wall:
            raise ValueError("Timing scopes do not nest")
        result[group] = {"accepted": len(sample), "no_call": sum(not r["consultations"] for r in sample),
                         "advice_seconds": round(advice, 3), "other_agent_seconds": round(agent - advice, 3),
                         "outside_agent_seconds": round(wall - agent, 3), "wall_seconds": round(wall, 3)}
    return result


def render(legacy, archive, native):
    rows = archive["all_assigned"]
    paired = archive["jointly_timely_and_fully_metered"]
    counts = archive["same_family_luna_vs_spot_21_timely"]
    used = archive["spot_21_observed_use"]
    findings = native["findings"]
    pilot = findings["consultation_and_discovery"]
    required = pilot["required_consultation"]
    free = pilot["free_choice_continuation"]
    feedback = findings["regression_and_rework"]
    extra = feedback["supplemental_checks"]
    h = legacy["historical"]
    checks = h["next_check_after_usable"]
    late = legacy["accepted_timings"]["late"]
    lines = [
        "# Does one opinion help a cheap child finish more work?", "",
        "**The current evidence cannot establish that claim or an all-in saving.** "
        "The historical studies used different executors and designs. No new native model turns were run.", "",
        "Recompute the tables with `python -B -m eval.luna85.evidence` at the repository root. "
        "The [protocol](../../../docs/plans/subagent-cost.md) specifies the live gates. "
        "The [manifest](manifest.json) records provenance and the stop decision.", "",
        "## Same public repairs, different deadlines", "",
        f"Of Astra’s {h['arms']['astra_only']['timely']} timely repairs, Luna Max with Spot finished "
        f"{h['both_timely']} on time ({h['coverage']:.1%}). "
        f"{h['astra_only_timely']} were timely only with Astra, {h['spot_only_timely']} only with Spot "
        f"and {h['neither_timely']} with neither. Equal eventual totals hide this difference. "
        "This cohort has no solo Luna arm.", "",
        f"Of {late['accepted']} late Spot passes, {late['no_call']} had no consultation. "
        f"Across those late passes, only {late['advice_seconds']:.3f} of {late['wall_seconds']:.3f} seconds "
        f"were logged in consultations. Other agent work took {late['other_agent_seconds']:.3f} seconds "
        f"and {late['outside_agent_seconds']:.3f} seconds fell outside the agent clock, including setup and grading. "
        "Check repeated work at the same blocker before changing the trigger. These timings cannot reveal "
        "whether advice changed the amount of later work.", "",
        "## Earlier four-arm experiment", "",
        "The unit column below is a descriptive, success-selected sensitivity check. "
        f"Only {paired['intersection_case_count']} identical tasks had timely, metered results in every arm. "
        "Each unit cost divides that subset’s recorded executor and advice charges by the same task count. "
        "It omits failures outside the subset. The source has no separate native child, retry or verification "
        "role fields. These figures cannot identify the savings of the current native workflow.", "",
        "| Historical arm | Assigned | Timely observed | No result | Failed | Late pass | Unpriced assignments | "
        "Advice calls | Common subset USD/task |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    labels = {"luna_only": "Luna Max", "spot_advisor": "Luna Max + Spot 2.1",
              "spot_advisor_22": "Luna Max + Spot 2.2", "astra_only": "Astra 6.2"}
    for arm, label in labels.items():
        r = rows[arm]
        usd = paired["arms"][arm]["api_equivalent_usd_per_timely_success"]
        lines.append(f"| {label} | {r['assigned']} | {r['timely_successes_observed']} | {r['missing_results']} | "
                     f"{r['failed_or_not_accepted']} | {r['late_accepted_after_deadline']} | "
                     f"{r['unpriced_assignments']} | {r['advisor_attempts']} | ${usd:.5f} |")
    lines += [
        "", f"Across all assigned Luna and Spot 2.1 pairs, {counts['both']} succeeded together on time, "
        f"{counts['solo_only']} only with solo Luna, {counts['assisted_only']} only with Spot, "
        f"{counts['neither']} with neither. The outcome was unknown for {counts['unknown']} pair.", "",
        f"**Of the {used['consulted_tasks']} tasks with a recorded Spot 2.1 consultation, "
        f"{used['consulted_both_timely']} also passed on time with Luna alone.** "
        f"The number of Spot-only timely wins with a recorded consultation was "
        f"{used['assisted_only_with_advice']}. A comparison of voluntary users alone is subject to selection bias. "
        "This small sample cannot isolate the effect of asking.", "",
        "## Where the caller struggled", "",
        f"- In the public repair records, the next check after usable advice passed {checks['True']} times, "
        f"failed {checks['False']} times and was unobserved {checks['None']} time. "
        "Track an actual follow-up check and record unavailable replies separately.",
        f"- In a different small native pilot, {required['calls']}/{required['cases']} mandated consultations "
        f"were made. The advancing exporter received {free['calls']}/{free['cases']} optional calls. "
        "The separate skill-discovery test never ran. Preserve the option to continue locally.",
        f"- A working parent's initial High solution passed the original grade and then passed "
        f"{extra['high']['passed']}/{extra['high']['total']} additional boundary checks. "
        f"After a targeted repair it passed {extra['repaired']['passed']}/{extra['repaired']['total']}. "
        "These checks were added after the fact. The new pilot uses independent wrong-answer controls up front.",
        "", "## What remains unknown", "",
        "No current native pilot, identical-prefix model continuations, development iteration or confirmation "
        "was collected. The provisional private roster still needs independent scope, label and duplicate review. "
        "Check the exact model catalog and enforce included usage with credit fallback disabled before seeking "
        "live authorization. The exploratory USD estimates do not measure a subscription bill.", "",
        offline.sheet(legacy).replace("# What", "## What").rstrip(), "",
    ]
    return "\n".join(lines)


def generate(folder):
    previous = offline.replay()
    previous["accepted_timings"] = accepted_times()
    older = old_harness(folder)
    native = usability.historical_usability()
    return {"legacy.json": previous, "archive22.json": older, "usability.json": native,
            "README.md": render(previous, older, native)}


def verify(folder=OUT):
    manifest = load(folder / "manifest.json")
    for name, digest in manifest["artifacts"].items():
        if sha(folder / name) != digest:
            raise ValueError(f"Artifact changed: {name}")
    for name, value in generate(folder).items():
        observed = (folder / name).read_text(encoding="utf-8") if name.endswith(".md") else load(folder / name)
        if observed != value:
            raise ValueError(f"Replay mismatch: {name}")
    controls = load(folder / "controls.json")
    if (not controls["passed"] or controls["caller"]["live_requests"] or controls["live_requests"]
            or manifest["study_dispatches"] or manifest["savings_established"]):
        raise ValueError("Offline checkpoint scope changed")
    return {"status": "reproduced", "run": manifest["run_id"], "study_dispatches": 0,
            "savings_established": False, "summary": str(folder / "README.md")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=OUT)
    print(json.dumps(verify(parser.parse_args().folder), indent=2))
