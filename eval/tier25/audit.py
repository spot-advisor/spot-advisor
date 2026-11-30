"""Independently recalculate the archived tier comparison using only evidence.zip."""
import csv
import hashlib
import io
import json
import math
import random
import sys
import zipfile
from collections import Counter
from decimal import Decimal
from pathlib import Path

DEFAULT = Path(__file__).resolve().parents[1] / "results/spot25-tier-routing-v1"


def usd(model, u, rates):
    keys = ("input_tokens", "output_tokens", "cached_input_tokens", "cache_write_input_tokens")
    if model not in rates or any(type(u.get(k)) is not int or u[k] < 0 for k in keys):
        return None
    inp, out, cached, written = [u[k] for k in keys]
    short, long = u.get("cache_write_30m_tokens", 0), u.get("cache_write_12h_tokens", 0)
    if short is None or long is None or short + long != written or inp < cached + written or not inp + out:
        return None
    prices = rates[model]
    amounts = dict(input=inp - cached - written, read=cached, write_30m=short, write_12h=long, output=out)
    return sum(Decimal(count) * Decimal(str(prices[k])) for k, count in amounts.items()) / 1_000_000


def audit(folder):
    recorded = json.loads((folder / "report.json").read_bytes())
    evidence = folder / "evidence.zip"
    if hashlib.sha256(evidence.read_bytes()).hexdigest() != recorded["archive_sha256"]:
        raise ValueError("Archive checksum mismatch.")
    with zipfile.ZipFile(evidence) as z:
        names = set(z.namelist())
        def obj(name):
            return json.loads(z.read(name))
        def lines(name):
            return [json.loads(s) for s in z.read(name).splitlines()] if name in names else []
        bank = "_registered/eval/tier25/"
        config = obj(bank + "registration.json")
        rates = obj(bank + "rates.json")["models"]
        for name, expected in config["source_sha256_lf"].items():
            if hashlib.sha256(z.read("_registered/" + name).replace(b"\r\n", b"\n")).hexdigest() != expected:
                raise ValueError(f"Registered source changed: {name}")
        cases = list(csv.DictReader(io.StringIO(z.read(bank + "families.psv").decode()), delimiter="|"))
        reserved = [(r["family"], r["consultation"]) for r in lines("astra-reservations.jsonl")]
        eligible = obj("baseline-index.json")
        if len(set(reserved)) != len(reserved) or len(reserved) > config["budget"]["new_astra"]:
            raise ValueError("Astra reservation ceiling violated.")
        pair_reports = {p["family"]: p for p in recorded["pairs"]}
        all_ids, totals, pairs, actual_models = set(), {}, [], Counter()
        for idx, case in enumerate(cases):
            family = case["family"]
            if family not in pair_reports:
                if family not in recorded["invalid"] and any(n.startswith(family + "/") for n in names):
                    raise ValueError("An attempted pair disappeared from the report.")
                continue
            expected_stimulus = config["stimuli_sha256"][family]
            arms = {}
            for arm in ("fixed", "tiered"):
                prefix = f"{family}/{arm}/"
                meta = obj(prefix + "episode.json")
                if meta["stimulus_sha256"] != expected_stimulus:
                    raise ValueError("Original input differs between arms.")
                advisor = lines(prefix + "advisor.jsonl")
                executor = lines(prefix + "executor.jsonl")
                visible = lines(prefix + "events.jsonl")
                receipts = []
                for journal, event in ((advisor, "dispatch"), (executor, "dispatched")):
                    starts = [r["attempt_id"] for r in journal if r["event"] == event]
                    ends = [r for r in journal if r["event"] == "finished" and r.get("dispatch_possible", True)]
                    if sorted(starts) != sorted(r["attempt_id"] for r in ends) or len(set(starts)) != len(starts):
                        raise ValueError("Dispatch and terminal receipts differ.")
                    receipts.extend(ends)
                adv = [r for r in receipts if "consultation_id" in r]
                if arm == "fixed" and family not in eligible:
                    if any((family, r["round"]) not in reserved for r in adv):
                        raise ValueError("Unreserved Astra dispatch.")
                observed = {}
                for e in visible:
                    if e["event"] == "assistant_output":
                        for item in e["items"]:
                            if item["type"] == "function_call":
                                observed[item["call_id"]] = (item["name"], json.loads(item["arguments"]))
                actions = [e for e in visible if e["event"] == "tool_executed"]
                decisive = case["first_source"]
                first = bool(actions and actions[0]["tool"] == "inspect_record" and actions[0]["arguments"].get("source") == decisive)
                seen, success = set(), False
                for e in actions:
                    if observed.pop(e["call_id"]) != (e["tool"], e["arguments"]):
                        raise ValueError("Local tool execution differs from the provider call.")
                    args = e["arguments"]
                    if e["tool"] == "inspect_record":
                        source = args["source"]
                        if e["result"] != {decisive: case["record"], case["alternative"]: case["other_record"]}.get(source, "Unknown source key."):
                            raise ValueError("Instrument returned different source contents.")
                        seen.add(source)
                    elif e["tool"] == "submit":
                        success = args["source"] == decisive and decisive in seen and " ".join(str(args["value"]).lower().split()) == case["answer"].lower()
                        break
                spent = []
                for r in receipts:
                    rid = r.get("request_id")
                    if rid and rid in all_ids:
                        raise ValueError("Duplicated provider ID.")
                    if rid:
                        all_ids.add(rid)
                    actual_models[r.get("model") or "unknown"] += 1
                    price = usd(r.get("model"), r["usage"], rates) if rid and r.get("model") == r["requested_model"] else None
                    spent.append(price)
                cost = sum(spent) if all(v is not None for v in spent) else None
                official = pair_reports[family][arm]
                if ([first, success] != [official["first"], official["completed"]] or
                        (cost is None) != (official["cost"] is None) or
                        cost is not None and not math.isclose(float(cost), official["cost"], abs_tol=1e-12)):
                    raise ValueError("Independent score or spend differs.")
                arms[arm] = (float(cost) if cost is not None else None, success)
                tally = totals.setdefault(arm, {"first": 0, "verified": 0})
                tally["first"] += first
                tally["verified"] += success
            pairs.append((idx // 15, arms))
        upper = None
        if len(pairs) == 60 and all(v[0] is not None for _, p in pairs for v in p.values()) and all(t["verified"] for t in totals.values()):
            rng = random.Random(config["seed"])
            ratios = []
            for _ in range(10_000):
                sample = []
                for group in range(4):
                    members = [pair for bucket, pair in pairs if bucket == group]
                    sample.extend(members[int(rng.random() * 15)] for _ in range(15))
                n0, n1 = [sum(row[a][1] for row in sample) for a in ("fixed", "tiered")]
                c0, c1 = [sum(row[a][0] for row in sample) for a in ("fixed", "tiered")]
                ratios.append(c1 / n1 / (c0 / n0) if n0 and n1 and c0 else math.inf)
            bound = sorted(ratios)[9499]
            upper = bound if math.isfinite(bound) else None
        if ((upper is None) != (recorded["cost_ratio_upper_95"] is None) or upper is not None and
                not math.isclose(upper, recorded["cost_ratio_upper_95"], abs_tol=1e-12)):
            raise ValueError("Independent bootstrap bound differs.")
    return {"paired": len(pairs), "actual_model_requests": dict(actual_models), "unique_provider_receipts": len(all_ids),
            "reserved_astra": len(reserved), "totals": totals, "cost_ratio_upper_95": upper}


if __name__ == "__main__":
    print(json.dumps(audit(Path(sys.argv[1]) if sys.argv[1:] else DEFAULT), indent=2))
