"""Replay actual tool actions blind to arm, reconcile dispatches and price complete tasks."""
import base64
import json
import math
import random
from pathlib import Path

from study import (ARMS, ASTRA, BANK, LIMITS, LUNA, SEED, STRATA, canonical, cases, digest, read_json,
                   records, stimulus, transport, verify_registration)


def rows(path):
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def price(receipt, rates):
    model = receipt.get("model")
    if model not in rates["models"] or model != receipt.get("requested_model") or not receipt.get("request_id"):
        return None
    usage = receipt.get("usage") or {}
    counts = [usage.get(k) for k in ("input_tokens", "output_tokens", "cached_input_tokens", "cache_write_input_tokens")]
    if any(type(n) is not int or n < 0 for n in counts):
        return None
    inputs, outputs, cached, writes = counts
    if not (0 < inputs + outputs and cached + writes <= inputs <= rates["max_input_tokens"]):
        return None
    short = usage.get("cache_write_30m_tokens", 0)
    long = usage.get("cache_write_12h_tokens", 0)
    if any(type(n) is not int or n < 0 for n in (short, long)) or short + long != writes:
        return None
    rate = rates["models"][model]
    return ((inputs - cached - writes) * rate["input"] + cached * rate["read"] + short * rate["write_30m"]
            + long * rate["write_12h"] + outputs * rate["output"]) / 1_000_000


def blind_score(case, actions):
    first = actions[0] if actions else {}
    correct = first.get("tool") == "inspect_record" and first.get("arguments", {}).get("source") == case["first_source"]
    visited = set()
    for action in actions:
        args = action["arguments"]
        source = args.get("source")
        if action["tool"] == "inspect_record" and source in records(case):
            visited.add(source)
        if action["tool"] == "submit":
            value = " ".join(str(args.get("value", "")).casefold().split())
            success = (source == case["first_source"] and source in visited and value == case["answer"].casefold())
            return {"first": correct, "completed": success}
    return {"first": correct, "completed": False}


def reconcile(journal, start):
    launched = [r for r in journal if r["event"] == start]
    finished = [r for r in journal if r["event"] == "finished" and r.get("dispatch_possible", True)]
    ids = [r["attempt_id"] for r in launched]
    if len(set(ids)) != len(ids) or ids != [r["attempt_id"] for r in finished]:
        raise ValueError("A dispatched attempt is missing a matching terminal receipt.")
    return finished


def replay(case, arm, folder, fingerprint):
    meta = read_json(folder / "episode.json")
    original = stimulus(case)
    if (meta["fingerprint"], meta["stimulus_sha256"], meta["arm"], meta["family"]) != (
            fingerprint, digest(canonical(original)), arm, case["family"]):
        raise ValueError("The episode does not match the registered input and arm.")
    journal = rows(folder / "advisor.jsonl")
    advisors = reconcile(journal, "dispatch")
    executor = reconcile(rows(folder / "executor.jsonl"), "dispatched")
    expected = ASTRA if arm == "fixed" else transport.TIER_MODELS[case["stratum"].split("/")[0]]
    requests = advisors + executor
    if (not advisors or len(advisors) > LIMITS["advisor"] or len(executor) > LIMITS["executor"] or
            len({r["consultation_id"] for r in advisors}) != len(advisors)):
        raise ValueError("Missing consultation or episode exceeded a request cap.")
    events = rows(folder / "events.jsonl")
    contexts = [e for e in events if e["event"] == "request_context"]
    if [e["attempt_id"] for e in contexts] != [r["attempt_id"] for r in executor]:
        raise ValueError("Executor receipt and visible request context disagree.")
    from study import INSTRUCTION, QUESTION, TOOLS
    for context in contexts:
        payload = context["input"][0]["content"]
        if json.loads(payload[0]["text"]) != original or context["instructions"] != INSTRUCTION:
            raise ValueError("Executor did not receive the registered original stimulus and instructions.")
        attached = [digest(base64.b64decode(p["image_url"].split(",", 1)[1], validate=True))
                    for p in payload if p.get("type") == "input_image"]
        if attached != ([original["image_sha256"]] if original["image_sha256"] else []):
            raise ValueError("Executor screenshot differs from registration.")
        expected_tools = [{"type": "function", "name": t["name"], "description": t["description"],
                           "parameters": t["inputSchema"]} for t in TOOLS]
        if context["tools"] != expected_tools or context["reasoning_effort"] != "low":
            raise ValueError("Executor tools or effort differ from registration.")
    if meta["elapsed_seconds"] > LIMITS["seconds"] and meta["status"] == "submitted":
        raise ValueError("Submission was accepted after the deadline.")
    policy_errors = []
    for n, receipt in enumerate(advisors, 1):
        routed = receipt.get("routing", {})
        expected_tier = "fixed" if arm == "fixed" else case["stratum"].split("/")[0]
        if (routed.get("mode") != arm or routed.get("decision_kind") != case["kind"] or
                routed.get("policy_version") != transport.ROUTING_VERSION or routed.get("tier") != expected_tier or
                routed.get("override_source") != ("--model" if arm == "fixed" else None) or
                receipt["requested_model"] != expected or receipt.get("model") != expected):
            policy_errors.append("advisor identity or tier")
        check = read_json(folder / f"advisor-input-{n}.json")
        packet = json.loads(check["packet"])
        if (check["status"] != "preview" or packet["question"] != QUESTION or
                packet["scope"] != "request:1-1 " + original["task"] or
                packet["evidence"][:2] != [original["evidence"], "Available actions: " + " | ".join(original["menu"])] or
                packet.get("attached_image_sha256", []) != ([original["image_sha256"]] if original["image_sha256"] else []) or
                receipt["packet_sha256"] != digest(check["packet"].encode()) or
                receipt["packet_chars"] != len(check["packet"]) or receipt["transport"] != "codex" or
                receipt["reasoning_effort"] != "medium" or receipt["script_sha256_lf"] !=
                read_json(BANK / "registration.json")["source_sha256_lf"]["skills/advisor/scripts/ask_expert.py"]):
            raise ValueError("The actual consultation does not match registered inputs or code.")
        answer = read_json(folder / f"advisor-output-{n}.json")
        if (answer["attempts"] != [{k: v for k, v in receipt.items() if k not in {"event", "timestamp_utc"}}] or
                [r["event"] for r in journal if r["attempt_id"] == receipt["attempt_id"]] !=
                ["started", "dispatch", "finished"] or receipt["round"] != n):
            raise ValueError("Advisor response differs from its terminal attempt.")
    if any(r.get("model") != LUNA or r["requested_model"] != LUNA for r in executor):
        policy_errors.append("executor identity")
    proposals = {}
    actions = []
    for e in events:
        if e["event"] == "assistant_output":
            for item in e["items"]:
                if item["type"] == "function_call":
                    proposals[item["call_id"]] = (item["name"], item["arguments"])
        if e["event"] == "tool_executed":
            if e["call_id"] not in proposals:
                raise ValueError("Action lacks its executor call.")
            name, args = proposals.pop(e["call_id"])
            if name != e["tool"] or json.loads(args) != e["arguments"]:
                raise ValueError("Executed action differs from the executor's call.")
            source = e["arguments"].get("source")
            if name == "inspect_record" and e["result"] != records(case).get(source, "Unknown source key."):
                raise ValueError("Source observation differs from the frozen record.")
            actions.append({"tool": name, "arguments": e["arguments"]})
    prices = [price(r, read_json(BANK / "rates.json")) for r in requests]
    return {**blind_score(case, actions), "requests": len(requests), "executor_requests": len(executor),
            "advisor_requests": len(advisors), "policy_errors": policy_errors, "status": meta["status"],
            "cost": sum(prices) if all(n is not None for n in prices) else None,
            "request_ids": [r.get("request_id") for r in requests]}


def regressions(pair):
    return [k for k in ("first", "completed") if pair["fixed"][k] and not pair["tiered"][k]]


def upper_cost_ratio(pairs):
    strata = [[p for p in pairs if p["stratum"] == s] for s in STRATA]
    rng = random.Random(SEED)
    ratios = []
    for _ in range(10_000):
        sample = [p for group in strata for p in rng.choices(group, k=len(group))]
        sums = {a: (sum(p[a]["cost"] for p in sample), sum(p[a]["completed"] for p in sample)) for a in ARMS}
        baseline, tiered = sums["fixed"], sums["tiered"]
        ratios.append((tiered[0] * baseline[1]) / (baseline[0] * tiered[1])
                      if min(baseline[0], baseline[1], tiered[1]) > 0 else math.inf)
    upper = sorted(ratios)[9499]
    return upper if math.isfinite(upper) else None


def summarize(pairs, controls_ok):
    complete = (len({p["family"] for p in pairs}) == len(pairs) == 60 and
                all(sum(p["stratum"] == s for p in pairs) == 15 for s in STRATA))
    priced = all(p[a]["cost"] is not None for p in pairs for a in ARMS)
    failures = {p["family"]: regressions(p) for p in pairs if regressions(p)}
    errors = sum(len(p[a]["policy_errors"]) for p in pairs for a in ARMS)
    totals = {}
    for arm in ARMS:
        completed = sum(p[arm]["completed"] for p in pairs)
        priced_arm = pairs and all(p[arm]["cost"] is not None for p in pairs)
        cost = sum(p[arm]["cost"] for p in pairs) if priced_arm else None
        totals[arm] = {"first_correct": sum(p[arm]["first"] for p in pairs), "verified": completed,
                       "total_api_equivalent_usd": cost, "cost_per_verified": cost / completed if cost is not None and completed else None}
    upper = upper_cost_ratio(pairs) if complete and priced and all(totals[a]["verified"] for a in ARMS) else None
    return {"paired": len(pairs), "planned": 60, "regressions": failures, "route_errors": errors,
            "totals": totals, "cost_ratio_upper_95": upper,
            "regression_rate_upper_95": 1 - .05 ** (1 / 60) if complete and not failures else None,
            "eligibility": "eligible_for_independent_review" if (
                complete and not failures and not errors and controls_ok and upper is not None and upper <= .90
            ) else "keep_opt_in"}


def score_run(root):
    fingerprint = verify_registration()
    pairs, invalid, used = [], {}, set()
    all_cases = cases()
    for case in all_cases:
        directory = root / case["family"]
        if not directory.exists():
            continue
        try:
            pair = {a: replay(case, a, directory / a, fingerprint) for a in ARMS}
            ids = [rid for a in ARMS for rid in pair[a]["request_ids"] if rid]
            if len(set(ids)) != len(ids) or used.intersection(ids):
                raise ValueError("A provider receipt was used twice.")
            used.update(ids)
            pairs.append({"family": case["family"], "stratum": case["stratum"], **pair})
        except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
            invalid[case["family"]] = str(exc)
    from study import ordered_blocks
    reservations = rows(root / "astra-reservations.jsonl")
    reused = read_json(root / "baseline-index.json")
    reserved = [(r["family"], r["consultation"]) for r in reservations]
    if len(reserved) > LIMITS["new_astra"] or len(reserved) != len(set(reserved)):
        invalid["astra_budget"] = "Invalid or duplicate reservations."
    for block_idx, block in enumerate(ordered_blocks(all_cases)):
        for pos, case in enumerate(block):
            folder = root / case["family"]
            if not folder.exists():
                continue
            fixed = [r for r in rows(folder / "fixed/advisor.jsonl") if r["event"] == "dispatch"]
            if case["family"] in reused:
                continue
            if any((case["family"], r["round"]) not in reserved for r in fixed):
                invalid[case["family"]] = "Astra dispatch lacks a durable budget reservation."
            tier = [r for r in rows(folder / "tiered/advisor.jsonl") if r["event"] == "dispatch"]
            if fixed and tier:
                first, last = (fixed, tier) if (block_idx + pos) % 2 == 0 else (tier, fixed)
                if first[-1]["timestamp_utc"] >= last[0]["timestamp_utc"]:
                    invalid[case["family"]] = "Arm order differs from the registered assignment."
    controls = read_json(root / "preflight.json")
    controls_ok = controls.get("fingerprint") == fingerprint and controls.get("passed") is True
    result = summarize(pairs, controls_ok and not invalid)
    return {**result, "invalid": invalid, "unstarted": [c["family"] for c in all_cases if not (root / c["family"]).exists()],
            "pairs": pairs}
