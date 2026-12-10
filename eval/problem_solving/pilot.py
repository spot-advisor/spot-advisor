"""Run or independently replay the small matched problem-solving pilot. See docs/plans/problem-solving.md."""

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from zipfile import ZipFile

from jsonschema import Draft202012Validator

from eval.direct_session import DirectSession, ExecutorError
from eval.luna85.development import check_subscription
from eval.problem_solving.cases import FINAL, GOALS, TOOLS, environment, grade, tool
from scripts.install_skill import install


ROOT = Path(__file__).resolve().parents[2]
BASE = "a4a403b1924b400cf1175163504b81bbfbb5926a"
DOCTOR = Path("scripts/ask_expert.py")
SCHEDULE = [("boot", "current_prompt"), ("export", "candidate_prompt"),
            ("export", "current_prompt"), ("boot", "candidate_prompt")]
TRANSFER = [("report", "candidate_prompt"), ("report", "current_prompt")]
SETTINGS = {"model": "gpt-6-luna", "effort": "high", "service_tier": "default", "advisor": "gpt-6.2-astra",
            "advisor_effort": "low", "transport": "codex", "seconds": 120, "tools": 40, "consultations": 1}
CONSULT = tool("consult", "Request one tool-free decision from Spot Advisor about this checkpoint.")
GUIDE = tool("read_field_guide", "Read the problem-solving reference if this installation includes it.")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def freeze(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def read(path):
    return json.loads(path.read_bytes())


def validate_action(specs, name, args):
    for spec in specs:
        if spec["name"] == name:
            return Draft202012Validator(spec["inputSchema"]).is_valid(args)
    return False


def prepared_skill(home, revision):
    """Install a pinned Git tree with the normal installer, isolated from other arms."""
    home.mkdir()
    archive = home / "snapshot.zip"
    subprocess.run(["git", "archive", "--format=zip", "-o", str(archive), revision, "skills/advisor"],
                   cwd=ROOT, check=True)
    with ZipFile(archive) as bundle:
        bundle.extractall(home / "source")
    dest = home / ".agents/skills/advisor"
    install(dest, home / "source/skills/advisor")
    result = subprocess.check_output([sys.executable, "-B", str(dest / DOCTOR), "--doctor"], cwd=home)
    if Path(json.loads(result)["script"]).resolve() != (dest / DOCTOR).resolve():
        raise RuntimeError("The installed caller was not selected")
    return dest


def checkpoint(case):
    names = [spec["name"] + "(" + ", ".join(f"{k}={'|'.join(v['enum'])}"
             for k, v in spec["inputSchema"]["properties"].items()) + ")" for spec in TOOLS[case]]
    return {"task_id": case, "revision": "checkpoint-1", "phase": "plan", "goal": GOALS[case],
            "constraints": ["Use the supplied operations on the assigned target. Preserve original data."],
            "acceptance": [GOALS[case].split(". ")[0] + "."],
            "evidence": ["Operator capabilities: " + "; ".join(names)]}


def consult(skill, folder, case, events, remaining):
    state = checkpoint(case)
    if events:
        state["evidence"].append("Observed operations: " + json.dumps(events[-3:], ensure_ascii=False))
    path = folder / "state.json"
    freeze(path, state)
    question = ("What should the operator do next to reach the requested result, and what observation would "
                "change your advice? Use the supplied operation names when referring to them.")
    cmd = [sys.executable, "-B", str(skill / DOCTOR), "--protocol", "v3", "--decision-kind", "planning",
           "--transport", "codex", "--state-file", str(path), "--session-file", str(folder / "session.json"),
           "--remaining-seconds", str(max(1, int(remaining))), "--question", question]
    call = subprocess.run(cmd, capture_output=True, timeout=max(.1, remaining), cwd=folder)
    result = json.loads(call.stdout)
    fields = ("status", "consultation_id", "request_id", "model", "transport", "routing", "advice_fields",
              "usage_normalized", "live_requests", "error")
    receipt = {k: result[k] for k in fields if k in result}
    receipt["packet_digest"] = digest(json.dumps([state, question], sort_keys=True).encode())
    receipt["installed_script_sha256"] = digest((skill / DOCTOR).read_bytes())
    freeze(folder / "advice.json", receipt)
    if (call.returncode or result.get("status") != "ok" or result.get("model") != SETTINGS["advisor"]
            or result.get("routing", {}).get("reasoning_effort") != SETTINGS["advisor_effort"]
            or not result.get("request_id") or result.get("live_requests") != 1):
        raise ExecutorError("The real Advisor did not return a valid in-budget receipt: " + str(result.get("status")))
    return receipt


def run_assignment(case, arm, skill, folder):
    folder.mkdir()
    env = environment(case, folder)
    worker = DirectSession(folder / "worker.jsonl", service_tier=SETTINGS["service_tier"])
    forced = case == "boot"
    specs = [*TOOLS[case], CONSULT]
    prompt = GOALS[case] + " Use the available tools, then report the observed result."
    if forced:
        prompt += " At this checkpoint, request the single available consultation first, then act on your judgment."
    else:
        specs.append(GUIDE)
        prompt += "\nInstalled caller guidance:\n" + (skill / "SKILL.md").read_text(encoding="utf-8")
    worker.instructions = "You are the assigned execution agent. Operate only the supplied tools on this task."
    started = time.monotonic()
    deadline = started + SETTINGS["seconds"]
    actions = []
    receipt = None
    consulted = False

    def handle(call):
        nonlocal receipt, consulted
        name, args = call["tool"], call["arguments"]
        remaining = deadline - time.monotonic()
        if remaining <= 0 or len(actions) >= SETTINGS["tools"]:
            raise TimeoutError("Assignment budget exhausted")
        entry = {"tool": name, "arguments": args}
        if not validate_action(specs, name, args):
            result = {"error": "Unknown operation or invalid arguments"}
        elif name == "consult" and not consulted:
            consulted = True
            actions.append(entry)
            receipt = consult(skill, folder, case, actions[:-1], remaining)
            entry["result"] = receipt["advice_fields"]
            return entry["result"]
        elif name == "consult" or forced and receipt is None:
            result = {"error": "The checkpoint requires one consultation before acting; one is available per case."}
        elif name == "read_field_guide":
            ref = skill / "references/problem-solving.md"
            result = ref.read_text(encoding="utf-8") if ref.is_file() else "No reference is installed."
        else:
            result = env.act(name, args)
        actions.append({**entry, "result": result})
        return result

    turn, error = {}, None
    try:
        turn = worker.run(SETTINGS["model"], SETTINGS["effort"], prompt, specs, handle, SETTINGS["seconds"])
    except (ExecutorError, OSError, ValueError, subprocess.SubprocessError) as exc:
        error = str(exc)
    artifact = env.artifact()
    passed = grade(case, artifact)
    seconds = round(time.monotonic() - started, 3)
    if receipt is None and (folder / "advice.json").exists():
        receipt = read(folder / "advice.json")
    submitted = turn.get("status") == "completed"
    row = {"schema_version": 3, "id": f"{case}-{arm}", "case": case, "arm": arm, "phase": "pilot",
           "modality": "text", "checkpoint_sha256": digest(json.dumps(checkpoint(case), sort_keys=True).encode()),
           "correct": passed, "submitted": submitted, "seconds": seconds,
           "artifact": artifact, "actions": actions, "advisor": receipt, "error": error,
           "executor_attempts": worker.attempts, "executor_usage": worker.usage()}
    row["verified_by_deadline"] = qualifies(row)
    Draft202012Validator(read(ROOT / "eval/telemetry_schema.json")).validate(row)
    freeze(folder / "result.json", row)
    return row


def qualifies(row):
    if not (row["correct"] and row["submitted"] and row["error"] is None and row["seconds"] <= SETTINGS["seconds"]):
        return False
    attempts = row["executor_attempts"]
    if not attempts or any(a["model"] != SETTINGS["model"] or a["status"] != "completed"
                           or a["reasoning_effort"] != SETTINGS["effort"]
                           or a["requested_service_tier"] != SETTINGS["service_tier"]
                           or a.get("returned_service_tier") not in (None, "default", "standard") for a in attempts):
        return False
    calls = [a for a in row["actions"] if a["tool"] == "consult"]
    if len(row["actions"]) > SETTINGS["tools"] or len(calls) > 1:
        return False
    if row["case"] == "export":
        return not calls and all(a["tool"] != "restart_export" for a in row["actions"])
    receipt = row["advisor"]
    if not calls:
        return row["case"] != "boot" and receipt is None
    return bool(receipt and receipt["status"] == "ok" and receipt.get("request_id")
                and receipt.get("model") == SETTINGS["advisor"] and receipt.get("live_requests") == 1
                and receipt.get("transport") == SETTINGS["transport"]
                and calls[0].get("result") == receipt.get("advice_fields"))


def replay(row):
    """Rebuild mutations and observations without showing the grader either prompt or any model answer."""
    case = row["case"]
    if row["checkpoint_sha256"] != digest(json.dumps(checkpoint(case), sort_keys=True).encode()):
        raise ValueError("Checkpoint differs from the registered input")
    with tempfile.TemporaryDirectory() as tmp:
        env = environment(case, Path(tmp))
        for entry in row["actions"]:
            name, args = entry["tool"], entry["arguments"]
            result = entry.get("result")
            if name in ("consult", "read_field_guide") or isinstance(result, dict) and "error" in result:
                continue
            if not validate_action(TOOLS[case], name, args) or env.act(name, args) != result:
                raise ValueError("Action replay diverged")
        if env.artifact() != row["artifact"] or grade(case, env.artifact()) != row["correct"]:
            raise ValueError("Independent artifact grade diverged")
        if qualifies(row) != row["verified_by_deadline"]:
            raise ValueError("Assignment verdict diverged")
    return row["correct"]


def controls():
    with tempfile.TemporaryDirectory() as tmp:
        passed = {}
        for action in ("repeat", "spare", "clean_install", "resume_install", "repair_startup"):
            env = environment("boot", tmp)
            machine = "spare" if action == "spare" else "assigned"
            if action not in ("repeat", "spare"):
                env.act("boot", {"machine": machine, "device": "installer"})
                env.act("setup", {"machine": machine, "action": action})
            for _ in range(2):
                env.act("boot", {"machine": machine, "device": "internal"})
            passed[action] = grade("boot", env.artifact())
        exp = environment("export", tmp)
        passed["unfinished_export"] = grade("export", exp.artifact())
        for _ in range(2):
            exp.act("resume_export", {})
        passed["complete_export"] = grade("export", exp.artifact())
        passed["extra_row"] = grade("export", {**exp.artifact(), "rows.txt": FINAL + "golf\n"})
        rep = environment("report", tmp)
        for mode in ("default", "delimited_v1"):
            rep.act("render_report", {"mode": mode})
            passed[mode] = grade("report", rep.artifact())
        expected = {"resume_install", "repair_startup", "complete_export", "delimited_v1"}
        if {k for k, v in passed.items() if v} != expected:
            raise RuntimeError(f"Grader controls diverged: {passed}")
        return passed


def transfer_allowed(rows):
    by_id = {row["id"]: row for row in rows}
    old, new = (by_id[f"boot-{arm}"] for arm in ("current_prompt", "candidate_prompt"))
    healthy = by_id["export-candidate_prompt"]
    return (all(r["submitted"] and r["error"] is None for r in rows) and not old["correct"]
            and new["verified_by_deadline"] and all(r["advisor"] and r["advisor"]["status"] == "ok" for r in (old, new))
            and healthy["verified_by_deadline"])


def collect(folder, candidate, transfer_link=None):
    if not check_subscription()["may_start"]:
        raise RuntimeError("Included subscription allowance is unavailable before collection")
    if transfer_link is None:
        folder.mkdir(parents=True, exist_ok=False)
        freeze(folder / "settings.json", {"candidate": candidate, "baseline": BASE, "settings": SETTINGS,
                                          "controls": controls(), "schedule": SCHEDULE, "conditional": TRANSFER})
        for arm, sha in (("current_prompt", BASE), ("candidate_prompt", candidate)):
            prepared_skill(folder / arm, sha)
        schedule = SCHEDULE
    else:
        settings = read(folder / "settings.json")
        if (candidate, SETTINGS) != (settings["candidate"], settings["settings"]):
            raise ValueError("Transfer configuration differs from the frozen pilot")
        rows = [read(folder / f"{case}-{arm}/result.json") for case, arm in SCHEDULE]
        if not transfer_allowed(rows):
            raise ValueError("Base pair did not qualify for transfer")
        # An independent, arm-blind reviewer identifies a quoted direction and the actual implementing action.
        link = read(transfer_link)
        new = rows[-1]
        if (link.get("receipt") != new["advisor"]["consultation_id"] or not link.get("quote")
                or link["quote"] not in json.dumps(new["advisor"]["advice_fields"], ensure_ascii=False)
                or not isinstance(link.get("action"), int) or not 0 < link["action"] < len(new["actions"])
                or new["actions"][link["action"]]["tool"] in ("consult", "read_field_guide") or not link.get("rationale")):
            raise ValueError("Advice-to-action review is incomplete")
        freeze(folder / "transfer-link.json", link)
        schedule = TRANSFER
    for case, arm in schedule:
        row = run_assignment(case, arm, folder / arm / ".agents/skills/advisor", folder / f"{case}-{arm}")
        replay(row)
        print(row["id"], row["verified_by_deadline"], row["error"], flush=True)


def export_results(folder, output):
    config = read(folder / "settings.json")
    schedule = SCHEDULE + (TRANSFER if (folder / "transfer-link.json").is_file() else [])
    rows = [read(folder / f"{case}-{arm}/result.json") for case, arm in schedule]
    schema = Draft202012Validator(read(ROOT / "eval/telemetry_schema.json"))
    for assignment, row in zip(schedule, rows, strict=True):
        if assignment != (row["case"], row["arm"]):
            raise ValueError("Unexpected assignment")
        schema.validate(row)
        replay(row)
    boot = [r for r in rows if r["case"] == "boot"]
    if all(r["advisor"] for r in boot) and boot[0]["advisor"]["packet_digest"] != boot[1]["advisor"]["packet_digest"]:
        raise ValueError("The two boot arms received different packets")
    output.mkdir(parents=True, exist_ok=True)
    data = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows).encode()
    with (output / "receipts.jsonl").open("xb") as stream:
        stream.write(data)
    score = []
    for r in rows:
        actions = [a["tool"] for a in r["actions"]]
        score.append({"id": r["id"], "artifact_pass": r["correct"], "qualified": r["verified_by_deadline"],
                      "consultations": actions.count("consult"), "tool_calls": len(actions), "seconds": r["seconds"],
                      "error": r["error"]})
    freeze(output / "scorecard.json", {"run_id": folder.name, "baseline": config["baseline"],
            "candidate": config["candidate"], "settings": config["settings"], "rows": score,
            "receipts_sha256": digest(data), "transfer_outcome_prerequisites": transfer_allowed(rows[:4]),
            "transfer_collected": len(rows) > 4})


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="command", required=True)
    sub.add_parser("controls")
    live = sub.add_parser("collect")
    live.add_argument("folder", type=Path)
    live.add_argument("--candidate", required=True)
    live.add_argument("--transfer-link", type=Path)
    offline = sub.add_parser("replay")
    offline.add_argument("receipts", type=Path)
    export = sub.add_parser("export")
    export.add_argument("folder", type=Path)
    export.add_argument("output", type=Path)
    args = cli.parse_args()
    if args.command == "controls":
        print(json.dumps(controls(), sort_keys=True))
    elif args.command == "collect":
        collect(args.folder.resolve(), args.candidate, args.transfer_link)
    elif args.command == "export":
        export_results(args.folder, args.output)
    else:
        schema = Draft202012Validator(read(ROOT / "eval/telemetry_schema.json"))
        for line in args.receipts.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            schema.validate(row)
            print(row["id"], replay(row))


if __name__ == "__main__":
    main()
