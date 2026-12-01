"""Disjoint end-to-end metering control on an upstream more-itertools regression."""

from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
import subprocess
import tarfile
import tempfile
import time
from uuid import uuid4
from contextlib import ExitStack
from pathlib import Path

from .clients import VENDOR, consult, responses
from .episode import action, write
from .meter import ASTRA, LUNA, SOL
from .serial import serial_evaluation
from .subroute import metered_client

BASE = "81c21a8db1c922260cd673841257fb9b112c1318"
REFERENCE = "71e070b35d8c136484e91189719c2a4eccd36fc3"
IMAGE = "python@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016"
FILE = "more_itertools/more.py"
GOAL = (
    "The more-itertools all_unique function ignores a callable key when the callable object's Boolean value "
    "is false. Honor the supplied key while preserving key=None, unhashable elements and the public API."
)
ARMS = (
    "solo",
    "astra-only",
    "spot",
    "oracle",
    "history",
    "pal",
    "second-opinion",
    "spot-tiered",
    "oracle-tiered",
)


def git(*args):
    return subprocess.check_output(
        [
            "git",
            "-C",
            str(VENDOR / "more-itertools"),
            "-c",
            "core.autocrlf=false",
            *args,
        ]
    )


def archive(destination):
    data = git("archive", "--format=tar", BASE, "more_itertools", "tests")
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        t.extractall(destination, filter="data")


def function_text(source):
    node = next(
        x
        for x in ast.parse(source).body
        if isinstance(x, ast.FunctionDef) and x.name == "all_unique"
    )
    return "\n".join(source.splitlines()[node.lineno - 1 : node.end_lineno])


def grade(code):
    with tempfile.TemporaryDirectory(prefix="spot-grade-") as tmp:
        work = Path(tmp)
        archive(work)
        (work / FILE).write_bytes(code)
        (work / "tests/test_more.py").write_bytes(
            git("show", REFERENCE + ":tests/test_more.py")
        )
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w") as bundle:
            for name in ("more_itertools", "tests"):
                bundle.add(work / name, arcname=name)
        container = "spot-canary-" + uuid4().hex
        cmd = [
            "docker",
            "run",
            "--rm",
            "-i",
            "--name",
            container,
            "--pull=never",
            "--network",
            "none",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--pids-limit",
            "128",
            "--tmpfs",
            "/tmp",
            "--tmpfs",
            "/work",
            "-w",
            "/work",
            IMAGE,
            "sh",
            "-c",
            "tar xf - && exec python -B -m unittest "
            "tests.test_more.AllUniqueTests tests.test_more.UniqueToEachTests tests.test_more.UniqueInWindowTests",
        ]
        try:
            done = subprocess.run(
                cmd, input=stream.getvalue(), capture_output=True, timeout=180
            )
        except subprocess.TimeoutExpired:
            subprocess.run(
                ["docker", "rm", "-f", container], capture_output=True, timeout=30
            )
            raise
        out = (done.stdout + done.stderr).decode(errors="replace")
        import re

        count = re.search(r"Ran (\d+) tests?", out)
        return {
            "pass": done.returncode == 0 and count is not None,
            "tests": int(count[1]) if count else None,
            "exit": done.returncode,
            "tail": out[-500:],
            "code_sha256": hashlib.sha256(code).hexdigest(),
        }


@serial_evaluation
def controls(folder):
    folder.mkdir(parents=True, exist_ok=True)
    if (folder / "controls.json").exists():
        raise FileExistsError("Control record already exists; choose a new --output directory")
    gold = grade(git("show", REFERENCE + ":" + FILE))
    empty = grade(git("show", BASE + ":" + FILE))
    result = {
        "family": "more-itertools-all-unique-falsey-key",
        "source": BASE,
        "fix": REFERENCE,
        "image": IMAGE,
        "reference": gold["pass"],
        "empty": empty["pass"],
        "reference_check": gold,
        "empty_check": empty,
    }
    write(folder / "controls.json", result)
    return result


@serial_evaluation
def run(arm, folder):
    checks = json.loads((VENDOR / "controls-more-itertools/controls.json").read_bytes())
    if (checks["reference"], checks["empty"]) != (True, False):
        raise ValueError("Cannot meter an active repair with an unqualified grader")
    folder.mkdir(parents=True, exist_ok=False)
    model = SOL if arm.endswith("-tiered") else ASTRA
    executor = ASTRA if arm == "astra-only" else LUNA
    solo = arm in {"solo", "astra-only"}
    peer = arm.removesuffix("-tiered")
    code = git("show", BASE + ":" + FILE).decode()
    snippet = function_text(code)
    task = GOAL + "\nCurrent implementation:\n" + snippet
    start = time.monotonic()
    deadline = start + 900
    ledger = VENDOR / "ledger.db"
    with tempfile.TemporaryDirectory(prefix="spot-peer-") as tmp, ExitStack() as stack:
        public = Path(tmp)
        archive(public)
        base, calls = stack.enter_context(
            metered_client(
                ledger, "pilot", folder.name + "/executor", executor,
                output_cap=32768, deadline=deadline
            )
        )
        question = responses(
            base,
            executor,
            task,
            "Identify the concrete decision to check. Write a question and relevant code evidence in at most 550 characters.",
        )
        context = GOAL + "\nLuna's question and evidence:\n" + question[:750]
        advisor_calls = []
        note = ""
        if not solo:
            advisor, advisor_calls = stack.enter_context(
                metered_client(
                    ledger, "pilot", folder.name + "/advisor", model, deadline=deadline
                )
            )
            peer_prompt = context
            if peer == "history":
                peer_prompt = task + "\n" + question
            elif peer == "second-opinion":
                peer_prompt = (
                    GOAL
                    + "\nReview the public checkout independently. Give numbered findings and a verdict. "
                    "You are the sole reviewer; do not invoke another skill, agent or CLI."
                )
            note = consult(
                peer,
                peer_prompt,
                advisor,
                folder / "peer",
                model,
                workspace=public,
                deadline=deadline,
                decision_kind="tool_choice" if arm == "spot-tiered" else None,
            )
            if not note.strip():
                raise ValueError("The advisor returned no calibration advice")
            (folder / "advisor-output.txt").write_bytes(note.encode("utf-8"))
        tool = [
            {
                "type": "function",
                "name": "replace",
                "description": "Replace exactly one literal substring of all_unique.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "old": {"type": "string"},
                        "new": {"type": "string"},
                    },
                    "required": ["old", "new"],
                    "additionalProperties": False,
                },
            }
        ]
        patch = action(
            responses(
                base,
                executor,
                task + "\nLocal analysis: " + question + "\nAdvisor: " + note,
                "Use the replace tool for the smallest correct source edit.",
                tools=tool,
            )
        )
        old, new = patch["old"], patch["new"]
        valid = bool(old) and snippet.count(old) == 1
        changed = (
            code.replace(snippet, snippet.replace(old, new, 1), 1) if valid else code
        )
        (folder / "edit.json").write_text(json.dumps(patch), encoding="utf-8")
        result = grade(changed.encode())
        elapsed = time.monotonic() - start
        tags = [v["tag"] for v in [*calls, *advisor_calls] if "tag" in v]
    record = {
        "family": checks["family"],
        "arm": arm,
        "advisor_model": None if solo else model,
        "tier_kind": "tool_choice" if arm.endswith("-tiered") else None,
        "domain": "repair",
        "success": valid and result["pass"] and elapsed <= 900,
        "tests": result["tests"],
        "elapsed_seconds": round(elapsed, 3),
        "attempts": tags,
        "output_sha256": result["code_sha256"],
        "advisor_opportunities": int(not solo),
        "advisor_returned": bool(note.strip()),
        "advisor_output_sha256": (
            hashlib.sha256(note.encode("utf-8")).hexdigest() if note else None
        ),
        "mode": "compulsory consultation calibration for advisor arms",
        "patch": patch,
    }
    if peer == "second-opinion":
        skill = VENDOR / "second-opinion/skills/second-opinion/SKILL.md"
        record["peer_protocol_sha256"] = hashlib.sha256(skill.read_bytes()).hexdigest()
    write(folder / "canary.json", record)
    return record


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("arm", choices=["controls", *ARMS])
    p.add_argument(
        "--output",
        type=Path,
        help="New directory for a separately recorded calibration.",
    )
    args = p.parse_args()
    if args.arm == "controls":
        r = controls(args.output or VENDOR / "controls-more-itertools")
        print(r["reference"], r["empty"], r["reference_check"]["tests"])
        return int(not r["reference"] or r["empty"])
    r = run(args.arm, args.output or VENDOR / ("active-canary-" + args.arm))
    print(args.arm, r["success"], r["tests"])
    return int(not r["success"])


if __name__ == "__main__":
    raise SystemExit(main())
