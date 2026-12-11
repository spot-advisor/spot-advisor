"""Replay the matched exploratory comparison from compact native and Advisor evidence."""
import argparse
import json
from pathlib import Path

KEYS = ("input_tokens", "output_tokens", "cached_input_tokens", "reasoning_output_tokens")
THRESHOLD = 0.20


def report(folder):
    def read(file):
        return json.loads((folder / file).read_bytes())

    manifest = read("manifest.json")
    deadline = manifest["deadline_s"]
    prefix = manifest["native_prefix"]
    rows = read("native-usage.json")
    advisors = read("advisor-attempts.json")
    summary = {}
    for arm in ("solo", "adaptive"):
        arm_rows = [r for r in rows if r["path"].startswith(f"{prefix}{arm}")]
        parent, = [r for r in arm_rows if r["path"] == f"{prefix}{arm}"]
        calls = [a for a in advisors["attempts"] if a["arm"] == arm and a["generated"]]
        native_known = all(r["counter_reconciles_with_responses"] for r in arm_rows)
        external_known = advisors["complete"][arm] and all(isinstance(a["usage"], dict) for a in calls)
        native = [r["native_totals"] for r in arm_rows]
        external = [a["usage"] for a in calls]
        totals = {k: sum(c.get(k, 0) for c in native + external if c) for k in KEYS}
        expected = arm == "adaptive"
        topology = len(arm_rows) == (3 if expected else 1)
        route = all(r["contexts"] and all(x["model"] == "gpt-6-luna" and
                    x["effort"] == ("max" if r is parent else "high") for x in r["contexts"])
                    for r in arm_rows)
        terminal = all(r["finish"] and r["finish"]["event"] == "task_complete" for r in arm_rows)
        finished = terminal and parent["elapsed_s"] <= deadline
        grade = read(f"{arm}-grade.json")["independent_grader_exit"] == 0
        summary[arm] = {"elapsed_s": parent.get("elapsed_s"),
                        "deadline_passed": finished, "native_threads": len(arm_rows),
                        "topology_matches_arm": topology, "model_effort_verified": route,
                        "independent_grade_passed": grade, "all_usage_known": native_known and external_known and terminal,
                        "advisor_provider_calls": len(calls), **totals,
                        "input_excluding_cache": totals["input_tokens"] - totals["cached_input_tokens"],
                        "observed_tokens": totals["input_tokens"] + totals["output_tokens"]}
    base, cand = summary["solo"], summary["adaptive"]
    valid = all(all(r[k] for k in ("deadline_passed","topology_matches_arm","model_effort_verified",
                                   "independent_grade_passed","all_usage_known")) for r in summary.values())
    ratio = None
    if valid:
        ratio = {"time_saved_fraction": 1 - cand["elapsed_s"] / base["elapsed_s"],
                 "tokens_saved_fraction": 1 - cand["observed_tokens"] / base["observed_tokens"]}
    return {"arms": summary, "quality_matched_and_metered": valid, "comparison": ratio,
            "exploratory_threshold_met": bool(ratio and ratio["time_saved_fraction"] >= THRESHOLD
                                             and ratio["tokens_saved_fraction"] > 0)}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--output", type=Path)
    args = p.parse_args()
    result = json.dumps(report(args.folder), indent=2) + "\n"
    if args.output:
        args.output.write_text(result, encoding="utf8")
    print(result, end="")
