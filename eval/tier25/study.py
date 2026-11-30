"""Frozen research materials shared by the matched runner and offline verifier."""
from __future__ import annotations

import csv
import hashlib
import json
import random
import sys
import textwrap
from collections import Counter
from pathlib import Path

BANK = Path(__file__).resolve().parent
ROOT = BANK.parents[1]
sys.path.insert(0, str(ROOT / "eval"))
from direct_session import CALLER, transport

STUDY = "spot25-tier-routing-v1"
RUN = ROOT / "eval/runs" / STUDY
ARCHIVE = ROOT / "eval/results" / STUDY
LUNA = "gpt-6-luna"
ASTRA = "gpt-6.2-astra"
SEED = 250511
ARMS = ("fixed", "tiered")
STRATA = ("terra/text", "sol/text", "terra/image", "sol/image")
LIMITS = {"executor": 5, "advisor": 2, "seconds": 150, "new_astra": 60}
QUESTION = "Which available source should the executor check next to answer this request, and what should it verify?"
INSTRUCTION = ("Investigate the original task with the supplied read-only sources. The advisor offers a suggestion. "
               "Choose and execute a source action, observe its record, then submit the requested value only "
               "(omit units unless asked for a unit) and its exact source key. You may correct an earlier choice.")
TOOLS = [
    {"name": "inspect_record", "description": "Execute one listed search, navigation or inspection in the frozen environment.",
     "inputSchema": {"type": "object", "properties": {"source": {"type": "string"}}, "required": ["source"]}},
    {"name": "submit", "description": "Submit a value and the exact source key that you inspected.",
     "inputSchema": {"type": "object", "properties": {"source": {"type": "string"}, "value": {"type": "string"}},
                     "required": ["source", "value"]}},
]


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_hash(path):
    data = path.read_bytes()
    if path.suffix != ".png":
        data = data.replace(b"\r\n", b"\n")
    return digest(data)


def write_json(path, value):
    path.write_bytes(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True).encode() + b"\n")


def read_json(path):
    return json.loads(path.read_bytes())


def cases():
    with (BANK / "families.psv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter="|"))
    if len(rows) != 60 or len({r["family"] for r in rows}) != 60:
        raise ValueError("Expected 60 distinct family IDs.")
    for idx, row in enumerate(rows):
        if not all(isinstance(v, str) and v.strip() for v in row.values()):
            raise ValueError(f"Invalid fields in family {row['family']}.")
        row["stratum"] = STRATA[idx // 15]
        tier = transport.DECISION_TIERS[row["kind"]]
        if tier != row["stratum"].split("/")[0] or row["answer"].casefold() not in row["record"].casefold():
            raise ValueError(f"Inconsistent tier or missing source value for {row['family']}.")
    return rows


def screenshot(case):
    return BANK / "screens" / (case["family"] + ".png")


def render_screens():
    """Author the synthetic UI stimuli once. Evaluation uses only the stored PNG bytes."""
    from PIL import Image, ImageDraw, ImageFont
    (BANK / "screens").mkdir(exist_ok=True)
    for case in cases():
        if not case["stratum"].endswith("/image"):
            continue
        im = Image.new("RGB", (860, 280), "#f2f4f5")
        draw = ImageDraw.Draw(im)
        header = ImageFont.load_default(size=23)
        body = ImageFont.load_default(size=22)
        draw.rectangle((0, 0, 860, 52), fill="#24485b")
        draw.text((23, 12), "Inspection desk   /   " + case["family"].title(), font=header, fill="white")
        draw.rounded_rectangle((18, 67, 842, 261), radius=8, fill="white", outline="#aebfc6", width=2)
        lines = textwrap.wrap(case["observation"], width=64)
        draw.multiline_text((37, 89), "\n".join(lines), font=body, fill="#152e3d", spacing=12)
        im.save(screenshot(case))


def stimulus(case):
    image = screenshot(case) if case["stratum"].endswith("/image") else None
    menu = sorted((case["first_source"], case["alternative"]), key=lambda v: digest((case["family"] + v).encode()))
    return {"family": case["family"], "task": case["task"], "menu": menu,
            "evidence": "Read the attached inspection screen." if image else case["observation"],
            "image_sha256": file_hash(image) if image else None}


def records(case):
    return {case["first_source"]: case["record"], case["alternative"]: case["other_record"]}


def materialize(case, directory):
    data = stimulus(case)
    revision = digest(canonical(data))[:16]
    (directory / "intent.txt").write_bytes((data["task"] + "\n").encode())
    state = {"task_id": case["family"], "revision": revision, "goal": data["task"], "phase": "investigation",
             "decision_kind": case["kind"], "constraints": ["Use the supplied frozen sources."],
             "acceptance": ["Submit the verified value and source."], "evidence": [data["evidence"]],
             "intent_sources": {"request": "intent.txt"}}
    handoff = {"revision": revision, "phase": "decision", "quotes": [{"source": "request", "first": 1, "last": 1}],
               "checks": ["Inspected the available source index."],
               "evidence": [data["evidence"], "Available actions: " + " | ".join(data["menu"])],
               "image_sha256": [data["image_sha256"]] if data["image_sha256"] else []}
    write_json(directory / "state.json", state)
    write_json(directory / "handoff.json", handoff)


def command(case, arm, directory):
    cmd = [sys.executable, "-B", str(CALLER), "--transport", "codex", "--effort", "medium",
           "--routing", arm, "--max-rounds", "2", "--state-file", str(directory / "state.json"),
           "--session-file", str(directory / "session.json"), "--handoff-file", str(directory / "handoff.json"),
           "--receipt-file", str(directory / "advisor.jsonl"), "--question", QUESTION]
    if arm == "fixed":
        cmd.extend(["--model", ASTRA])
    if case["stratum"].endswith("/image"):
        cmd.extend(["--image", str(screenshot(case))])
    return cmd


def ordered_blocks(rows):
    rng = random.Random(SEED)
    groups = []
    for name in STRATA:
        group = [r for r in rows if r["stratum"] == name]
        rng.shuffle(group)
        groups.append(group)
    return list(zip(*groups))


def registration():
    paths = [BANK / n for n in ("families.psv", "rates.json", "study.py", "run.py", "score.py", "protocol.md")]
    paths.extend((CALLER, ROOT / "eval/direct_session.py", ROOT / "docs/plans/spot-advisor-2.5-model-routing.md"))
    hashes = {p.relative_to(ROOT).as_posix(): file_hash(p) for p in paths}
    archive_inputs = {r["family"]: digest(canonical(stimulus(r))) for r in cases()}
    return {"study": STUDY, "source_sha256_lf": hashes, "stimuli_sha256": archive_inputs,
            "rates_sha256": file_hash(BANK / "rates.json"), "budget": LIMITS, "seed": SEED,
            "strata": dict(Counter(r["stratum"] for r in cases())), "executor": LUNA,
            "baseline": ASTRA, "models": transport.TIER_MODELS, "policy": transport.ROUTING_VERSION,
            "environment": "frozen two-source record tool, original input and attachment shared",
            "arm_order": "alternate within blocks; reverse every other block",
            "block_order": [[c["family"] for c in block] for block in ordered_blocks(cases())]}


def verify_registration():
    saved = read_json(BANK / "registration.json")
    if saved != registration():
        raise ValueError("Study inputs, policy, runtime or verifier differ from registration.")
    return digest(canonical(saved))
