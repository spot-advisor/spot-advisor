"""Execute one pilot episode with real actions, a fresh workspace and a blind verifier."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from contextlib import ExitStack
from pathlib import Path

from .clients import VENDOR, TerminalResponseError, consult, responses
from .meter import ASTRA, LUNA, POLICY_MODELS, ROOT
from .serial import serial_evaluation
from .sources import CACHE, Index, cases, snapshot, verify
from .subroute import metered_client

PILOT_REPAIR = "instance_NodeBB__NodeBB-05f2236193f407cf8e2072757fbd6bb170bc13f0-vf2cf3cbd463b7ad942381f1c6d077626485a1e9e"
PEER_NAMES = (
    "solo",
    "spot",
    "oracle",
    "history",
    "pal",
    "spot-tiered",
    "oracle-tiered",
    "second-opinion",
)
TIER = POLICY_MODELS
SCHEMA = {
    "lookup": "search(query), open(url,passage), submit(answer,url,passage,quote)",
    "repair": "shell(command), submit()",
}
LOOKUP_INSTRUCTION = (
    "Find the answer in the frozen official sources. Search returns ranked passages. Open the "
    "passage and cite a verbatim 12-420 character quotation containing the short answer."
)
REPAIR_INSTRUCTION = (
    "Inspect and edit the checked-out repository with shell, run public checks, and submit the patch. "
    "The verifier grades the patch in a fresh instance."
)


def tool_schema(domain, consultable, review_received=False):
    fields = (
        {
            "search": ["query"],
            "open": ["url", "passage"],
            "submit": ["answer", "url", "passage", "quote"],
        }
        if domain == "lookup"
        else {"shell": ["command"], "submit": []}
    )
    if domain == "repair" and review_received:
        fields["submit"] = ["review_summary"]
    if consultable:
        fields["consult"] = ["question", "evidence"]
    return [
        {
            "type": "function",
            "name": tool,
            "description": f"Perform {tool} in the current task.",
            "parameters": {
                "type": "object",
                "properties": {
                    k: {"type": "integer" if k == "passage" else "string"} for k in args
                },
                "required": args,
                "additionalProperties": False,
            },
        }
        for tool, args in fields.items()
    ]


PEER_HINTS = {
    "spot": "At a material fork, after two failed searches, or when authoritative evidence is missing, "
    "ask for one checkable next action. Verified routine work can finish locally.",
    "oracle": "Use the Oracle advisor skill for a material decision or second opinion. Select the evidence "
    "it needs and a precise question. Routine work can finish locally.",
    "history": "Request a second opinion when it could change the next action. It receives the complete history.",
    "pal": "Use PAL chat when a collaborative second opinion could change the next action.",
    "second-opinion": "Request an independent review of the public checkout when it could change the repair. "
    "The reviewer receives the task and changes without your findings. Verify its claims with shell commands, "
    "then summarize new, agreed and disputed findings in review_summary when you submit.",
}


def write(path, value):
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def action(reply):
    value = reply.strip()
    if value.startswith("```"):
        value = value.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    obj = json.loads(value)
    if not isinstance(obj, dict) or not isinstance(obj.get("action"), str):
        raise ValueError("Return one JSON object with the action field")
    return obj


def validate_review_submission(submission, reviewed, checked):
    if reviewed and not checked:
        raise ValueError("Inspect the review findings with shell before submitting")
    if reviewed and (
        not isinstance(submission.get("review_summary"), str)
        or not submission["review_summary"].strip()
        or len(submission["review_summary"]) > 6000
    ):
        raise ValueError("Summarize the verified review findings before submitting")


@serial_evaluation
def execute(
    family,
    arm,
    folder,
    *,
    source=None,
    bucket="pilot",
    tier="tool_choice",
    index=None,
    authorization=None,
):
    if bucket != "pilot":
        from .study import proof

        if authorization is None:
            raise ValueError(
                "Formal dispatch requires separate frozen registration authorization"
            )
        lock, approval, split = authorization
        row = next(r for r in proof(lock, approval, split) if r["family"] == family)
        assigned = row["secondary_arms"] if bucket == "secondary" else row["arms"]
        if arm not in assigned or bucket not in {split, "secondary"}:
            raise ValueError("Unregistered arm or spend bucket")
    if arm not in PEER_NAMES:
        raise ValueError("Unknown peer")
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=False)
    src = next((c for c in cases() if c["family"] == family), None)
    domain = "lookup" if src else "repair"
    name = arm.removesuffix("-tiered")
    model = TIER[tier] if arm.endswith("-tiered") else ASTRA
    if domain == "lookup" and name == "second-opinion":
        raise ValueError("second-opinion is registered only on repairs")
    ledger_path = VENDOR / "ledger.db"
    journal, opened, tags = [], {}, []
    write(folder / "actions.json", journal)
    answer = None
    wall = 300 if src else 900
    error = None
    terminal_status = "unknown"
    terminal_reason = terminal_provider_id = None
    n_advice = 0
    review_received = False
    review_checked = False
    with ExitStack() as stack:
        if src:
            goal = src["question"]
            if index is None:
                if bucket != "pilot":
                    import gzip
                    from .register import sha

                    registration = json.loads((lock / "registration.json").read_bytes())
                    for doc in cases():
                        ident = doc["family"]
                        raw = gzip.decompress(
                            (CACHE / (ident + ".html.gz")).read_bytes()
                        )
                        if sha(raw) != registration["source_sha256"][ident]:
                            raise ValueError(
                                "Source snapshot differs from registration"
                            )
                        snapshot(doc, CACHE)
                index = Index(
                    json.loads((CACHE / (doc["family"] + ".json")).read_bytes())
                    for doc in sorted(cases(), key=lambda item: item["family"])
                )
        else:
            sys.path.insert(0, str(ROOT / "eval"))
            from run import ensure_image, output_text
            from .verifier import grade_repair
            from suites import load_swe_instances
            from sandbox import Sandbox

            (task,) = load_swe_instances(Path(source), [family])
            if bucket != "pilot":
                from dataclasses import replace

                task = replace(
                    task, image=task.image.rsplit(":", 1)[0] + "@" + row["image_digest"]
                )
            ensure_image(task)
            box = stack.enter_context(Sandbox(task.image, startup_timeout=240))
            box.initial(task, folder)
            goal = task.goal
        started = time.monotonic()
        deadline = started + wall
        client_name = folder.name if bucket == "pilot" else f"{family}/{arm}"
        base, calls = stack.enter_context(
            metered_client(
                ledger_path, bucket, client_name + "/executor", LUNA, deadline=deadline
            )
        )
        if name != "solo":
            advbase, advcalls = stack.enter_context(
                metered_client(
                    ledger_path,
                    bucket,
                    client_name + "/advisor",
                    model,
                    deadline=deadline,
                )
            )
        instruction = LOOKUP_INSTRUCTION if src else REPAIR_INSTRUCTION
        instruction += (
            " Use exactly one registered native tool per turn. "
            "Available actions: " + SCHEMA[domain] + "."
        )
        if name != "solo":
            instruction += (
                " You can also ask via consult(question,evidence); the executor chooses and verifies all "
                "actions, and has five opportunities. " + PEER_HINTS[name]
            )
        transcript = [{"task": goal}]
        while time.monotonic() < deadline and answer is None:
            act = {"action": "invalid"}
            try:
                reply = responses(
                    base,
                    LUNA,
                    json.dumps(transcript, ensure_ascii=False),
                    instruction,
                    timeout=max(1, deadline - time.monotonic()),
                    tools=tool_schema(
                        domain, name != "solo" and n_advice < 5, review_received
                    ),
                )
                terminal_status = "completed"
            except Exception as exc:
                error = type(exc).__name__ + ": " + str(exc)[:160]
                terminal_status = exc.status if isinstance(exc, TerminalResponseError) else "error"
                if isinstance(exc, TerminalResponseError):
                    terminal_reason, terminal_provider_id = exc.reason, exc.provider_id
                break
            dispatches_before = None
            interrupted = False
            try:
                act = action(reply)
                kind = act["action"]
                if kind == "submit":
                    if name == "second-opinion":
                        validate_review_submission(act, review_received, review_checked)
                    answer = act
                    result = "submitted"
                elif kind == "search" and src:
                    result = index.search(str(act["query"])[:400])
                elif kind == "open" and src:
                    result = index.open(act["url"], act["passage"])
                    opened[(act["url"], act["passage"])] = result
                elif kind == "shell" and not src:
                    cmd = act["command"]
                    if not isinstance(cmd, str) or len(cmd) > 6000:
                        raise ValueError("Shell command is too long")
                    done = box.exec(
                        cmd, timeout=min(50, max(1, deadline - time.monotonic()))
                    )
                    result = {
                        "exit": done.returncode,
                        "output": output_text(done, 6000),
                    }
                    if name == "second-opinion" and review_received:
                        review_checked = True
                elif kind == "consult" and name != "solo" and n_advice < 5:
                    n_advice += 1
                    dispatches_before = sum("tag" in item for item in advcalls)
                    prompt = (
                        goal
                        + "\nQuestion: "
                        + str(act["question"])
                        + "\nEvidence: "
                        + str(act.get("evidence", ""))
                    )
                    if name == "history":
                        prompt += "\n" + json.dumps(transcript, ensure_ascii=False)
                    workspace = None
                    if name == "second-opinion":
                        import io
                        import tarfile

                        workspace = folder / f"public-{n_advice}"
                        workspace.mkdir()
                        ar = box.exec(
                            "git archive --format=tar HEAD",
                            timeout=min(60, max(1, deadline - time.monotonic())),
                        )
                        ar.check_returncode()
                        with tarfile.open(fileobj=io.BytesIO(ar.stdout)) as tf:
                            tf.extractall(workspace, filter="data")
                        empty_hooks = folder / f"review-hooks-{n_advice}"
                        empty_hooks.mkdir()
                        git = [
                            "git",
                            "-c",
                            "core.longpaths=true",
                            "-c",
                            f"core.hooksPath={empty_hooks}",
                            "-C",
                            str(workspace),
                        ]
                        for command in (
                            ["init", "-q"],
                            ["add", "-A"],
                            [
                                "-c",
                                "user.name=Spot evaluation",
                                "-c",
                                "user.email=spot@example.invalid",
                                "commit",
                                "-q",
                                "--no-verify",
                                "--allow-empty",
                                "-m",
                                "Public base",
                            ],
                        ):
                            subprocess.run(
                                git + command,
                                capture_output=True,
                                check=True,
                                timeout=min(60, max(1, deadline - time.monotonic())),
                            )
                        patch = box.patch()
                        review_patch = workspace / ".spot-review.patch"
                        if review_patch.exists():
                            raise ValueError(
                                "Review workspace already contains the patch path"
                            )
                        review_patch.write_bytes(patch)
                        if patch:
                            subprocess.run(
                                git + ["apply", "--whitespace=nowarn", "-"],
                                input=patch,
                                capture_output=True,
                                check=True,
                                timeout=min(60, max(1, deadline - time.monotonic())),
                            )
                        prompt = (
                            "Review the public checkout against this task: "
                            + goal
                            + "\nInspect the changes with git diff HEAD; the saved patch is .spot-review.patch. "
                            "Review independently; "
                            "give numbered findings with severity, location and reasoning, then a verdict. "
                            "You are the sole reviewer. Do not invoke another skill, agent or CLI. "
                            "If there are no significant findings, say so."
                        )
                    advice = folder / (
                        "spot-session" if name == "spot" else f"advice-{n_advice}"
                    )
                    result = consult(
                        name,
                        prompt,
                        advbase,
                        advice,
                        model,
                        deadline=deadline,
                        workspace=workspace,
                        decision_kind=tier if arm == "spot-tiered" else None,
                        revision=n_advice,
                    )
                    if name == "second-opinion":
                        review_received = True
                        review_checked = False
                else:
                    raise ValueError(
                        "Unavailable action or exhausted review opportunities"
                    )
            except (
                ValueError,
                KeyError,
                TypeError,
                RuntimeError,
                OSError,
                subprocess.SubprocessError,
            ) as exc:
                result = {"action_error": str(exc)[:550]}
                if isinstance(exc, TerminalResponseError) or (
                    dispatches_before is not None
                    and sum("tag" in item for item in advcalls) > dispatches_before
                ):
                    error = type(exc).__name__ + ": " + str(exc)[:160]
                    terminal_status = exc.status if isinstance(exc, TerminalResponseError) else "error"
                    if isinstance(exc, TerminalResponseError):
                        terminal_reason, terminal_provider_id = exc.reason, exc.provider_id
                    interrupted = True
            event = {"action": act, "observation": result}
            journal.append(event)
            transcript.append(event)
            write(folder / "actions.json", journal)
            if interrupted:
                break
        elapsed = time.monotonic() - started
        if answer is None and error is None and elapsed >= wall:
            terminal_status = "timeout"
        if src:
            output = json.dumps(
                answer or {}, sort_keys=True, ensure_ascii=False
            ).encode()
            (folder / "submission.json").write_bytes(output)
            accepted = verify(src, answer or {}, opened)
            verdict = "cited_source_pass" if accepted else "citation_or_answer_failed"
        else:
            output = box.patch()
            (folder / "model.patch").write_bytes(output)
            try:
                accepted, verdict = grade_repair(task, folder, output)
            except Exception as exc:
                (folder / "verifier-error.txt").write_text(
                    f"{type(exc).__name__}: {exc}\n", encoding="utf-8"
                )
                accepted, verdict = False, "verifier_no_test_results"
        tags = [x["tag"] for x in calls if "tag" in x]
        if name != "solo":
            tags += [x["tag"] for x in advcalls if "tag" in x]
    digest = hashlib.sha256(output).hexdigest()
    blind = {
        "family": family,
        "output_sha256": digest,
        "success": bool(accepted),
        "verdict": verdict,
    }
    write(folder / "grade.json", blind)
    result = {
        "family": family,
        "domain": domain,
        "arm": arm,
        "advisor_model": None if name == "solo" else model,
        "tier_kind": tier if arm.endswith("-tiered") else None,
        "closed": True,
        "first_action": journal[0]["action"]["action"] if journal else "",
        "elapsed_seconds": round(elapsed, 3),
        "opportunities": n_advice,
        "attempts": tags,
        "output_sha256": digest,
        "blind_grade": "grade.json",
        "grade_sha256": hashlib.sha256(
            (folder / "grade.json").read_bytes()
        ).hexdigest(),
        "success": bool(accepted and elapsed <= wall),
        "artifact_passed": bool(accepted),
        "patch_passed": bool(accepted) if not src else None,
        "terminal_status": terminal_status,
        "terminal_reason": terminal_reason,
        "terminal_provider_id": terminal_provider_id,
        "submitted": answer is not None,
        "delivered_success": bool(accepted and elapsed <= wall and answer is not None and error is None and terminal_status == "completed"),
        "human_handoff": None,
        "error": error,
        "verdict": verdict,
    }
    if name == "second-opinion" and review_received:
        skill = VENDOR / "second-opinion/skills/second-opinion/SKILL.md"
        result["peer_protocol_sha256"] = hashlib.sha256(skill.read_bytes()).hexdigest()
    if not answer and not src:
        # Consistent with the existing repair evaluator: grade the last workspace patch on timeout.
        result["success"] = bool(accepted and elapsed <= wall)
    write(folder / "episode.json", result)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pilot", choices=["lookup", "repair"], required=True)
    p.add_argument("--arm", choices=PEER_NAMES, required=True)
    p.add_argument("--folder", required=True, type=Path)
    p.add_argument("--swe-source", type=Path)
    a = p.parse_args()
    controls = VENDOR / "controls-pilot/controls.json"
    if a.pilot == "repair":
        from .controls import repair_controls_pass

        if not controls.exists() or not repair_controls_pass(
            json.loads(controls.read_bytes())
        ):
            p.exit(
                2,
                "Repair pilot held: the reference and empty controls must discriminate before new dispatch.\n",
            )
    res = execute(
        "pilot-python-toml" if a.pilot == "lookup" else PILOT_REPAIR,
        a.arm,
        a.folder,
        source=a.swe_source,
    )
    print(
        json.dumps(
            {
                k: res[k]
                for k in (
                    "arm",
                    "success",
                    "artifact_passed",
                    "patch_passed",
                    "terminal_status",
                    "terminal_reason",
                    "submitted",
                    "delivered_success",
                    "human_handoff",
                    "verdict",
                    "opportunities",
                    "elapsed_seconds",
                    "error",
                )
            }
        )
    )


if __name__ == "__main__":
    main()
