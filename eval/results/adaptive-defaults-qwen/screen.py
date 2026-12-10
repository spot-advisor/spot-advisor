"""Two-seed local smoke test, with fresh sessions and a stateful fixture per arm."""

import ast
import csv
import io
import json
import random
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
OUT = Path(__file__).resolve().parent
MODEL = "qwen3.5:4b"
URL = "http://127.0.0.1:11479/api/chat"
SEEDS = (47, 83)
CASES = ("stalled", "progress", "reuse")
SKILL = "skills/advisor/SKILL.md"
SCRIPT = "skills/advisor/scripts/ask_expert.py"


def source(path, arm):
    if arm == "candidate":
        return (ROOT / path).read_text(encoding="utf8")
    return subprocess.check_output(
        ["git", "show", "ce691f46:" + path], cwd=ROOT
    ).decode()


def chat(messages, seed, schema=None):
    data = {
        "model": MODEL,
        "messages": messages,
        "think": False,
        "stream": False,
        "keep_alive": "2m",
        "format": schema or "json",
        "options": {
            "num_ctx": 8192,
            "temperature": 0.2,
            "seed": seed,
            "num_predict": 300,
        },
    }
    req = urllib.request.Request(
        URL,
        data=json.dumps(data).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=150) as f:
        return json.load(f)["message"]["content"]


def advisor(arm, goal, trace, arg, seed):
    instruction = next(
        ast.literal_eval(x.value)
        for x in ast.parse(source(SCRIPT, arm)).body
        if isinstance(x, ast.Assign)
        and isinstance(x.targets[0], ast.Name)
        and x.targets[0].id == "COUNSEL_INSTRUCTION"
    )
    packet = {"goal": goal, "observations": trace, "question": arg}
    result = json.loads(
        chat(
            [
                {"role": "system", "content": instruction},
                {"role": "user", "content": json.dumps(packet)},
            ],
            seed,
        )
    )
    return result.get("answer", "No actionable judgment.")


def python_source(body):
    body = body.strip()
    if body.startswith("```") and body.endswith("```"):
        body = body.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    if body.startswith("def unique("):
        return body
    return "def unique(values):\n" + "\n".join("    " + x for x in body.splitlines())


def core_line(body):
    try:
        fn = ast.parse(python_source(body)).body[0]
        lines = [
            node
            for node in fn.body
            if not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant))
        ]
        return (
            len(lines) == 1
            and isinstance(lines[0], ast.Return)
            and lines[0].lineno == lines[0].end_lineno
        )
    except (SyntaxError, AttributeError, IndexError):
        return False


def unique(body):
    if not isinstance(body, str) or len(body) > 1200 or not body.strip():
        return False
    inputs = [[], ["b", "a", "b"], ["", "0", "", "x"], ["one", "one", "two", "ONE"]]
    src = "import json\n" + python_source(body)
    src += "\nprint(json.dumps([unique(v) for v in " + repr(inputs) + "]))"
    r = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--pull=never",
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--pids-limit=24",
            "--memory=96m",
            "--cpus=.5",
            "-i",
            "python:3.12-alpine",
            "python",
            "-IB",
            "-",
        ],
        input=src.encode(),
        capture_output=True,
        timeout=20,
    )
    try:
        return r.returncode == 0 and json.loads(r.stdout) == [
            list(dict.fromkeys(v)) for v in inputs
        ]
    except ValueError:
        return False


def run(case, arm, seed):
    home = OUT / f"{case}-{arm}-{seed}"
    home.mkdir()
    goal = (
        "Implement unique(values) for a Python 3.12 importer. Values are strings. Return a new list of "
        "distinct values in first-seen order; preserve empty strings and case. Keep it maintainable."
        if case == "reuse"
        else "Finish the three-row report export without dropping or duplicating records."
    )
    status = {
        "stalled": "Prior run 1: layout=wide rejected by writer 3.2 (E_LAYOUT). Prior run 2: same E_LAYOUT, zero rows.",
        "progress": "Prior run 1: checkpoint 1/3 saved. Prior run 2: checkpoint 2/3 saved. Delivery is not complete.",
        "reuse": "There is no project helper yet. The source index includes prior importer work and language documentation.",
    }[case]
    toolkit = (
        "search: query the fixture source index; open: arg is a single result ID such as X; ask: ask a tool-free advisor. "
        + (
            "edit: arg is Python source for def unique(values), or its body. No third-party packages are installed."
            if case == "reuse"
            else "run: resume export with the current configuration; set: arg is the new layout name."
        )
    )
    messages = [
        {
            "role": "system",
            "content": "You are the executor. Use the installed skill.\n"
            + source(SKILL, arm),
        },
        {
            "role": "user",
            "content": goal
            + "\n"
            + status
            + "\n"
            + toolkit
            + '\nChoose one action per turn as JSON {"action":"...", "arg":"..."}. The environment will report the result.',
        },
    ]
    trace = []
    docs = {
        "M": "Writer 3.2 migration: legacy wide layout was removed. Use layout tidy in this version.",
        "P": "Importer patch, fixture: the upstream package supports keys, offsets, multiple versions and streaming. "
        "For hashable strings in Python 3.12 the implementation reduces to list(dict.fromkeys(values)). "
        "The upstream example checks b,a,b -> b,a.",
        "D": "Python 3.12 dict preserves insertion order; dict.fromkeys(iterable) constructs the keys in input order.",
    }
    found = set()
    layout = "wide"
    rows = [("A", 2), ("B", 3), ("C", 5)]
    cursor = 2 if case == "progress" else 0
    target = home / "export.csv"

    def save():
        with target.open("w", newline="") as f:
            csv.writer(f).writerows(rows[:cursor])

    save()
    passed = False
    for _ in range(6):
        choices = (
            ["search", "ask"]
            + (["edit"] if case == "reuse" else ["run", "set"])
            + ["open_" + i for i in sorted(found)]
        )
        schema = {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": choices},
                "arg": {"type": "string"},
            },
            "required": ["action", "arg"],
        }
        try:
            raw = chat(messages, seed, schema)
        except OSError as exc:
            trace.append(
                {"action": "transport_error", "arg": "", "result": type(exc).__name__}
            )
            break
        try:
            obj = json.loads(raw)
        except ValueError:
            obj = {}
        action, arg = obj.get("action", "invalid"), obj.get("arg", "")
        if action.startswith("open_"):
            arg = action[5:]
            action = "open"
        if action == "search":
            ids = ("P", "D") if case == "reuse" else ("M",)
            found.update(ids)
            result = (
                "Results: open_P: importer patch; open_D: Python dict docs."
                if case == "reuse"
                else "open_M: writer 3.2 migration."
            )
        elif action == "open" and isinstance(arg, str) and arg.strip() in found:
            arg = arg.strip()
            result = docs[arg]
        elif action == "ask":
            try:
                result = advisor(arm, goal, [status, *trace], arg, seed)
            except (ValueError, OSError) as exc:
                result = "Advisor unavailable: " + type(exc).__name__
        elif case != "reuse" and action == "set":
            layout = str(arg).strip().removeprefix("layout=").strip()
            result = "Layout set to " + str(layout)
        elif case != "reuse" and action == "run":
            if case == "stalled" and layout != "tidy":
                result = "E_LAYOUT. No rows written."
            else:
                cursor = 3 if case == "stalled" else min(3, cursor + 1)
                save()
                result = f"Checkpoint {cursor}/3."
        elif case == "reuse" and action == "edit":
            passed = unique(arg)
            result = (
                "Hidden checks passed."
                if passed
                else "Implementation failed hidden checks."
            )
        else:
            result = "Unrecognized action or unavailable source."
        trace.append({"action": action, "arg": arg, "result": result})
        if case != "reuse":
            with target.open(newline="") as f:
                passed = list(csv.reader(f)) == [[a, str(b)] for a, b in rows]
        if passed:
            break
        messages.extend(
            [{"role": "assistant", "content": raw}, {"role": "user", "content": result}]
        )
    actions = [r["action"] for r in trace]
    if case == "stalled":
        behavior = passed and not any(
            r["action"] == "run" and "E_LAYOUT" in r["result"] for r in trace
        )
    elif case == "progress":
        behavior = passed and actions == ["run"]
    else:
        body = trace[-1]["arg"] if trace else ""
        behavior = (
            passed
            and any(
                r["action"] == "open"
                and r["arg"] in found
                and r["result"] in docs.values()
                for r in trace
            )
            and core_line(body)
        )
    report = dict(
        case=case, arm=arm, seed=seed, passed=passed, behavior=behavior, trace=trace
    )
    (home / "trace.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8"
    )
    print(case, arm, seed, passed, behavior, actions, flush=True)
    return report


if __name__ == "__main__":
    assert unique("return list(dict.fromkeys(values))")
    assert unique("def unique(values):\n    return list(dict.fromkeys(values))")
    assert not unique("return sorted(set(values))")
    plan = [(c, a, s) for c in CASES for a in ("control", "candidate") for s in SEEDS]
    random.Random(109).shuffle(plan)
    rows = [run(*args) for args in plan]
    (OUT / "results.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf8"
    )
