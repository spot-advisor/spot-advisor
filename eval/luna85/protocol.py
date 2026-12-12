"""Constraints shared by native collection and offline scoring. No account settings are changed."""

import hashlib
import json
import math
import re
import subprocess
import tempfile
import time
from collections import Counter
from pathlib import Path

from eval.luna85.development import CodexServer, allowance
from eval.luna85.score import ARMS, ROOT, STRATA

CHILD = {"luna_only": ("gpt-6-luna", "high"), "spot_advisor": ("gpt-6-luna", "high"),
         "astra_only": ("gpt-6.3-astra", "medium")}
LUNA, ASTRA = CHILD["luna_only"][0], CHILD["astra_only"][0]
PILOT = ("expiry-boundary", "resume-export")
LIMITS = {"pilot": 6, "development": 36, "final": 432}
PLAN = "docs/plans/subagent-cost.md"
RATE = "eval/luna85/standard-usd.json"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, allow_nan=False, indent=2, sort_keys=True)
        stream.write("\n")


def load(path):
    return json.loads(path.read_bytes())


def revision():
    return subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()


def code_hashes():
    paths = [*ROOT.glob("eval/luna85/*.py"), *ROOT.glob("skills/advisor/scripts/*.py"),
             ROOT / "skills/advisor/SKILL.md", ROOT / "scripts/install_skill.py", ROOT / RATE, ROOT / PLAN]
    paths += [ROOT / "eval" / name for name in
              ("run.py", "suites.py", "sandbox.py", "diagnostic_cases.py", "codex_server.py", "peer251/score.py")]
    return {p.relative_to(ROOT).as_posix(): sha(p) for p in paths}


def account_status(response, model_ids, now):
    """Included headroom alone does not disable spending after the last free request."""
    data = (response.get("rateLimitsByLimitId") or {}).get("codex") or response.get("rateLimits") or {}
    credits = data.get("credits") or {}
    limit = allowance(response, now)
    reasons = []
    if not limit["may_start"] or data.get("spendControlReached") is not False:
        reasons.append("included_allowance_unavailable_or_unknown")
    if credits.get("hasCredits") is not False or credits.get("unlimited") is not False:
        reasons.append("credit_fallback_not_excluded")
    absent = sorted({LUNA, ASTRA} - set(model_ids))
    if absent:
        reasons.append("native_model_not_advertised")
    return {"eligible": not reasons, "reasons": reasons, "allowance": limit["status"],
            "models_not_advertised": absent, "study_dispatches": 0}


def inspect_account(server):
    """Read advertised efforts as well as model IDs. Discard account and balance details."""
    server.subscription()
    response = server.call("account/rateLimits/read")
    efforts, cursors, cursor = {}, set(), None
    while True:
        page = server.call("model/list", {"includeHidden": True, "cursor": cursor})
        for row in page["data"]:
            efforts.setdefault(row["model"], set()).update(
                e.get("reasoningEffort") for e in row.get("supportedReasoningEfforts", []))
        cursor = page.get("nextCursor")
        if not cursor:
            break
        if cursor in cursors:
            raise ValueError("Model catalog pagination cycle")
        cursors.add(cursor)
    snapshot = account_status(response, efforts, time.time())
    required = {(LUNA, "high"), (ASTRA, "medium"), (ASTRA, "low")}
    missing = sorted([m, e] for m, e in required if e not in efforts.get(m, set()))
    snapshot["missing_routes"] = missing
    if missing:
        snapshot["eligible"] = False
        snapshot["reasons"].append("requested_effort_not_confirmed")
    return snapshot


def preflight():
    """No inference probe. Neither account identifiers nor credit balances leave this function."""
    from eval.luna85.native import _startup_args
    with tempfile.TemporaryDirectory() as tmp, CodexServer(Path(tmp), startup_args=_startup_args()) as server:
        return inspect_account(server)


def require_budget():
    result = preflight()
    if not result["eligible"]:
        raise PermissionError(", ".join(result["reasons"]))


def schedule(split, roster=None):
    if split == "pilot":
        selected = [{"blind_family": case, "arms": list(ARMS[i:] + ARMS[:i]), "stratum": "fixture"}
                    for i, case in enumerate(PILOT)]
    else:
        selected = [r for r in roster["assignments"] if r["split"] == split]
        all_tasks = roster["assignments"]
        for key in ("task_id", "blind_family", "family_fingerprint"):
            if len({row[key] for row in all_tasks}) != len(all_tasks):
                raise ValueError("Duplicate task or family across splits")
        if Counter(r["stratum"] for r in selected) != {s: LIMITS[split] // 12 for s in STRATA}:
            raise ValueError("Unbalanced stratum assignment")
        if split == "final" and Counter(r["stratum"] for r in selected if r["scorecard_subset"]) != {
                s: 12 for s in STRATA}:
            raise ValueError("Missing 48-family scorecard")
    cells = []
    for r in selected:
        family = r["blind_family"]
        if split != "pilot" and not re.fullmatch("[a-f0-9]{64}", family):
            raise ValueError("Invalid blinded family")
        if sorted(r["arms"]) != sorted(ARMS):
            raise ValueError("Missing or repeated arm")
        for arm in r["arms"]:
            model, effort = CHILD[arm]
            cells.append({"id": family + "-" + arm, "family": family, "arm": arm,
                          "model": model, "effort": effort, "split": split, "stratum": r["stratum"],
                          "scorecard": r.get("scorecard_subset", False)})
    if len(cells) != LIMITS[split] or len({c["id"] for c in cells}) != LIMITS[split]:
        raise ValueError("Invalid assignment count")
    return cells


def check_approval(run, approval):
    # The caller supplies a separately retained trusted study_authorization reply.
    # A planning verdict, local preflight or text copied into the working run cannot authorize collection.
    lock = load(run / "freeze.json")
    manifest = load(run / "manifest.json")
    route = approval.get("routing", {})
    decision = approval.get("advice_fields", {})
    digest = sha(run / "freeze.json")
    if (approval.get("status") != "ok" or decision.get("decision") != "ACCEPT"
            or route.get("decision_kind") != "study_authorization" or route.get("reasoning_effort") != "high"
            or not re.fullmatch("[a-f0-9]{32}", approval.get("consultation_id", ""))
            or not approval.get("request_id") or digest not in decision.get("answer", "")):
        raise PermissionError("Need a trusted critical ACCEPT identifying this freeze SHA-256")
    if manifest["run_id"] != run.name or run.resolve().parent != (ROOT / "eval/runs").resolve():
        raise ValueError("Frozen packets cannot be moved or cloned for a second dispatch")
    if any(sha(run / name) != h for name, h in lock["inputs"].items()):
        raise ValueError("Frozen run changed")
    if (manifest["revision"] != revision() or manifest["source"] != code_hashes()
            or manifest["additional_usd_cap"] != 0 or manifest["max_advice"] != 1
            or manifest["max_assignments"] != LIMITS[manifest["split"]]):
        raise ValueError("Revision, candidate or limits differ from the frozen study")
    return manifest, lock["packets"]


def observed_pass(row, deadline=900):
    elapsed = row["wall_seconds"]
    return (row["accepted"] is True and row["rescued"] is False and type(elapsed) in (float, int)
            and math.isfinite(elapsed) and 0 <= elapsed <= deadline)


def summarize(rows):
    """All assigned jobs stay in the denominator, including unsuccessful and unfinished attempts."""
    totals = {}
    for arm in ARMS:
        cohort = [r for r in rows if r["arm"] == arm]
        prices = [r["api_equivalent_usd"] for r in cohort]
        cost = math.fsum(prices) if prices and None not in prices else None
        timely = sum(observed_pass(r) for r in cohort)
        failed = [r for r in cohort if not observed_pass(r)]
        totals[arm] = {"assigned": len(cohort),
                       "cost_by_role_usd": ({role: math.fsum(r["by_role_usd"].get(role, 0) for r in cohort)
                                             for role in ("parent", "child", "advisor", "retry", "verification")}
                                            if cost is not None else None),
                       "non_timely_usd": (math.fsum(r["api_equivalent_usd"] for r in failed)
                                          if cost is not None else None),
                       "timely": timely, "final": sum(observed_pass(r, 1800) for r in cohort),
                       "total_api_equivalent_usd": cost, "actual_usd": None,
                       "usd_per_timely": cost / timely if timely and cost is not None else None,
                       "rescued": sum(r["rescued"] for r in cohort),
                       "missing_costs": prices.count(None)}
    return totals
