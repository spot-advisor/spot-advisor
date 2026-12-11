"""Replay the Max pair, or add --high for the separate default-effort comparison."""
import hashlib
import json
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = 'f8c44835711f8df423596027a3a0e402abf86c59'
SHA = 'ec48f19680c54781754098b664d987854020522cf14eae8a79ef3bef86f5f6a4'
FILES = {'integrations/codex/install.py','integrations/codex/async_review.py',
         'tests/test_install_receipt.py','tests/test_task_lookup.py'}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(root):
    def run(*args):
        return subprocess.run([sys.executable, "-B", *args], cwd=root,
                              capture_output=True, timeout=120)
    return (run(str(HERE / "grade.py"), str(root)),
            run("-m", "pytest", "-q", "-p", "no:cacheprovider",
                "tests/test_install_receipt.py", "tests/test_task_lookup.py"))


def regrade(arm, grade):
    patch = HERE / (arm + ".patch")
    assert grade["patch_sha256"] == digest(patch)
    with tempfile.TemporaryDirectory(prefix="spot replay ") as tmp:
        root = Path(tmp)
        archive = root / "input.zip"
        repo = subprocess.check_output(["git", "-C", str(HERE), "rev-parse", "--show-toplevel"],
                                       text=True).strip()
        subprocess.run(["git", "-c", "core.autocrlf=false", "archive", "--format=zip", "-o", str(archive), BASE],
                       cwd=repo, check=True)
        with zipfile.ZipFile(archive) as data:
            data.extractall(root)
        if patch.stat().st_size:
            subprocess.run(["git", "apply", "--whitespace=nowarn", str(patch)], cwd=root, check=True)
        from boundary import probe
        cli, tests = verify(root)
        assert probe(root) == json.loads((HERE / "boundary.json").read_bytes())[arm]
        assert cli.returncode == grade["cli_exit"], cli.stderr[-700:]
        assert tests.returncode == grade["tests_exit"], tests.stdout[-700:]


KEYS = ("input_tokens", "output_tokens", "cached_input_tokens", "reasoning_output_tokens")
THRESHOLD = 0.20


def report(folder, high=False, repaired=False):
    def read(file):
        return json.loads((folder / file).read_bytes())

    if not __debug__:
        raise RuntimeError("Run verification without Python optimization.")
    assert digest(folder / "packet.json") == SHA
    for file, key in read("packet.json")["files"].items():
        assert digest(folder / file) == key
    manifest = read("manifest.json")
    deadline = manifest["deadline_s"]
    prefix = manifest["native_prefix"]
    rows = read("post-usage.json" if repaired else "high-usage.json" if high else "native-usage.json")
    advisors = read("post-advisor.json" if repaired else "high-advisor.json" if high else "advisor-attempts.json")
    assert len({r["response_id_set_sha256"] for r in rows}) == len(rows)
    assert len({r["thread"] for r in rows}) == len(rows)
    assert all(c["arm"] in (("shared", "high") if high else ("shared", "solo", "working"))
               for c in advisors["attempts"])
    assert len({a["consultation_id"] for a in advisors["attempts"]}) == len(advisors["attempts"])
    starts, summary = [], {}
    for arm in (("high",) if high else ("solo", "working")):
        arm_rows = [r for r in rows if r["path"].startswith(f"{prefix}{arm}_v7")]
        parent, = [r for r in arm_rows if r["path"] == f"{prefix}{arm}_v7"]
        calls = [a for a in advisors["attempts"] if a["arm"] in (arm, "shared") and a["generated"]]
        starts.append(datetime.fromisoformat(parent["start"]))
        assert sum(c["arm"] == "shared" for c in calls) == 1
        native_known = all(r["counter_reconciles_with_responses"] and
                           r["unique_response_input_plus_output"] == r["native_totals"]["total_tokens"] ==
                           r["native_totals"]["input_tokens"] + r["native_totals"]["output_tokens"] for r in arm_rows)
        external_known = advisors["complete"][arm] and all(isinstance(a["usage"], dict) for a in calls)
        native = [r["native_totals"] for r in arm_rows]
        external = [a["usage"] for a in calls]
        totals = {k: sum(c.get(k, 0) for c in native + external if c) for k in KEYS}
        expected = arm != "solo"
        topology = len(arm_rows) == (2 if expected else 1)
        route = all(r["contexts"] and all(x.get("service_tier") in (None, "default", "standard") and x["model"] == "gpt-6-luna" and
                    x["effort"] == ("max" if r is parent and not high else "high") for x in r["contexts"])
                    for r in arm_rows)
        terminal = all(r["finish"] and r["finish"]["event"] == "task_complete" for r in arm_rows)
        finished = terminal and all(r["elapsed_s"] <= deadline and r["finish"]["at"] <= parent["finish"]["at"] for r in arm_rows)
        snapshot = "repaired" if repaired else arm
        g = read(f"{snapshot}-grade.json")
        if "--regrade" in sys.argv:
            regrade(snapshot, g)
        grade = set(g["changed"]) == FILES and g["cli_exit"] == g["tests_exit"] == 0
        summary[arm] = {"elapsed_s": round(parent["elapsed_s"] + advisors["plan_seconds"], 3),
                        "deadline_passed": finished, "native_threads": len(arm_rows),
                        "topology_matches_arm": topology, "model_effort_verified": route,
                        "independent_grade_passed": grade, "all_usage_known": native_known and external_known and terminal,
                        "advisor_provider_calls": len(calls), **totals,
                        "input_excluding_cache": totals["input_tokens"] - totals["cached_input_tokens"],
                        "observed_tokens": totals["input_tokens"] + totals["output_tokens"]}
    gap = 0 if high else abs((starts[1] - starts[0]).total_seconds())
    assert sum(r["native_threads"] for r in summary.values()) == len(rows)
    valid = gap <= 45 and all(all(r[k] for k in ("deadline_passed","topology_matches_arm","model_effort_verified",
                                   "independent_grade_passed","all_usage_known")) for r in summary.values())
    if high:
        return {"arm": summary["high"], "valid": valid}
    base, cand = summary["solo"], summary["working"]
    ratio = None
    if valid:
        ratio = {"time_saved_fraction": 1 - cand["elapsed_s"] / base["elapsed_s"],
                 "tokens_saved_fraction": 1 - cand["observed_tokens"] / base["observed_tokens"]}
    return {"start_gap_s": gap, "arms": summary, "quality_matched_and_metered": valid, "comparison": ratio,
            "exploratory_threshold_met": bool(ratio and ratio["time_saved_fraction"] >= THRESHOLD
                                             and ratio["tokens_saved_fraction"] > 0)}


HIGH_SHA = '6753ec55cd97b8ab3754299e0f2eaa4b8962b55b68f0dc1d45e2ef2adb64bad9'


def high_comparison():
    """The High observation used previously frozen controls, not a simultaneous baseline."""
    h = HERE / "default-high"
    assert digest(h / "packet.json") == HIGH_SHA
    for name, key in json.loads((h / "packet.json").read_bytes())["files"].items():
        path = h / name if name in ("roster.json", "protocol.md") else HERE / name
        assert digest(path) == key, name
    baseline = report(HERE)
    assert baseline == json.loads((HERE / "scorecard.json").read_bytes())
    baseline_calls = json.loads((HERE / "advisor-attempts.json").read_bytes())
    high_calls = json.loads((HERE / "high-advisor.json").read_bytes())
    assert baseline_calls["plan_seconds"] == high_calls["plan_seconds"]
    assert [a for a in high_calls["attempts"] if a["arm"] == "shared"] == [
        a for a in baseline_calls["attempts"] if a["arm"] == "shared"]
    trial = report(HERE, high=True)
    valid = baseline["quality_matched_and_metered"] and trial["valid"]
    deltas = {}
    if valid:
        for other, control in baseline["arms"].items():
            a = trial["arm"]
            deltas[other] = {
                "time_saved_fraction": 1 - a["elapsed_s"] / control["elapsed_s"],
                "tokens_saved_fraction": 1 - a["observed_tokens"] / control["observed_tokens"],
                "excluding_cache_saved_fraction": 1 - (
                    a["observed_tokens"] - a["cached_input_tokens"]) / (
                    control["observed_tokens"] - control["cached_input_tokens"])}
    return {"default_high": trial, "relative_to": deltas,
            "exploratory_threshold_met": bool(valid and deltas["solo"]["time_saved_fraction"] >= .20
                                              and deltas["solo"]["tokens_saved_fraction"] > 0)}


def post_repair():
    prior = high_comparison()
    def read(name):
        return json.loads((HERE / name).read_bytes())

    rows = read("post-usage.json")
    first = read("high-usage.json")
    assert len(rows) == len(first) == 2
    assert rows[1] == first[1]
    assert rows[0]["thread"] == first[0]["thread"] and rows[0]["start"] == first[0]["start"]
    assert rows[0]["elapsed_s"] > first[0]["elapsed_s"]
    assert read("post-advisor.json")["attempts"][:1] == read("high-advisor.json")["attempts"]
    assert [a.get("status") for a in read("post-advisor.json")["attempts"][1:]] == ["invalid_advice", "ok"]
    supplemental = read("boundary.json")
    assert set(supplemental) == {"solo", "working", "high", "repaired"}
    assert all(len(x) == 3 for x in supplemental.values())
    cost = report(HERE, high=True, repaired=True)
    control = read("scorecard.json")["arms"]["solo"]
    valid = (cost["valid"] and prior["default_high"]["valid"] and
             all(all(supplemental[k].values()) for k in ("solo", "working", "repaired")))
    delta = {}
    if valid:
        result = cost["arm"]
        delta = {"time_saved_fraction": 1 - result["elapsed_s"] / control["elapsed_s"],
                 "tokens_saved_fraction": 1 - result["observed_tokens"] / control["observed_tokens"],
                 "excluding_cache_saved_fraction": 1 - (
                     result["observed_tokens"] - result["cached_input_tokens"]) / (
                     control["observed_tokens"] - control["cached_input_tokens"])}
    return {"corrected": cost, "corrected_and_controls_pass_extra_checks": valid,
            "extra_checks_by_snapshot": supplemental, "versus_max_solo": delta,
            "observed_threshold_met": bool(delta and delta["time_saved_fraction"] >= .20
                                            and delta["tokens_saved_fraction"] > 0)}


if __name__ == "__main__":
    if "--repair" in sys.argv:
        result = post_repair()
    elif "--high" in sys.argv:
        result = high_comparison()
    else:
        result = report(HERE)
    print(json.dumps(result, indent=2))
