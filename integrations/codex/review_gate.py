"""Optional local Codex hooks. The hook handlers only consult local review records."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
import time


SCRIPT = Path(__file__).resolve()
ROOT = SCRIPT.parent
KEY = r"[0-9a-f]{32}"
# Only plain, single commands may pass before planning without further classification.
# Scripts, compound commands and unknown executables are conservatively edit-capable.
LITERAL = r"(?!-)(?:[\w./:\\-]+|'(?!-)[^'\u2018\u2019\u201a\u201b\r\n]+')"
READ = re.compile(
    r"(?:pwd|Get-Location|git (?:status(?: --short(?: --branch)?| -sb)?|diff(?: --stat| --check| --name-only)?|branch --show-current)"
    rf"|(?:ls|dir|Get-ChildItem|Get-Content|cat|Test-Path|Get-FileHash)(?: (?:-LiteralPath |-Path )?{LITERAL})?"
    rf"|Get-Content -Raw (?:-LiteralPath |-Path )?{LITERAL}"
    rf"|rg --files(?: {LITERAL})?"
    rf"|rg (?:-(?:n|l|i|F|w|ni|in) )?(?:-- )?(?!-){LITERAL}(?: (?!-){LITERAL})*)", re.I
)
STAGES = ("plan", "qa")
CRITICAL = ("release", "study_authorization", "high_impact_irreversible")
KINDS = ("ordinary", "routine_verified", "query_rewrite", "source_lookup", "single_check",
         "screenshot_check", "source_conflict", "tool_choice", "analysis", "planning", "acceptance", *CRITICAL)
MAX_FILES = 64
MAX_BYTES = 16 * 1024 * 1024
GIT_TIMEOUT = 4
ACCEPT = re.compile(r"^ACCEPT(?:$|[\s:,.—–-])")
FOLLOWUP = re.compile(r"^(?:REWORK|NEEDS_EVIDENCE)(?:$|[\s:,.—–-])")


def settings():
    return json.loads((ROOT / "settings.json").read_text(encoding="utf-8"))


def db():
    con = sqlite3.connect(ROOT / "tasks.sqlite3", timeout=4, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS tasks (
        id TEXT PRIMARY KEY, edits INTEGER NOT NULL DEFAULT 0, plan TEXT,
        qa TEXT, qa_revision INTEGER, qa_failure_revision INTEGER)""")
    con.execute("""CREATE TABLE IF NOT EXISTS reviews (
        task TEXT, revision TEXT, fingerprint TEXT, receipt TEXT NOT NULL,
        PRIMARY KEY(task, revision, fingerprint))""")
    con.execute("""CREATE TABLE IF NOT EXISTS reminders (
        task TEXT, edits INTEGER, PRIMARY KEY(task, edits))""")
    con.execute("CREATE TABLE IF NOT EXISTS task_profiles (task TEXT PRIMARY KEY, profile TEXT NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS task_routes (task TEXT PRIMARY KEY, config TEXT NOT NULL)")
    con.execute("""CREATE TABLE IF NOT EXISTS critical_reviews (
        task TEXT, revision TEXT, decision TEXT, approved INTEGER DEFAULT 0,
        needs_user TEXT, notified INTEGER DEFAULT 0, PRIMARY KEY(task, revision, decision))""")
    con.execute("""CREATE TABLE IF NOT EXISTS qa_turns (
        task TEXT PRIMARY KEY, session TEXT NOT NULL, cwd TEXT NOT NULL, baseline TEXT,
        scope TEXT, notice INTEGER NOT NULL DEFAULT 0)""")
    con.execute("""CREATE TABLE IF NOT EXISTS qa_scopes (
        id TEXT PRIMARY KEY, session TEXT NOT NULL, cwd TEXT NOT NULL, manifest TEXT,
        snapshot TEXT NOT NULL, generation INTEGER NOT NULL, packet TEXT)""")
    con.execute("""CREATE TABLE IF NOT EXISTS qa_approvals (
        scope TEXT, generation INTEGER, packet TEXT, approval TEXT NOT NULL,
        PRIMARY KEY(scope, generation, packet))""")
    con.execute("""CREATE TABLE IF NOT EXISTS qa_failures (
        scope TEXT, generation INTEGER, packet TEXT, PRIMARY KEY(scope, generation, packet))""")
    con.execute("""CREATE TABLE IF NOT EXISTS qa_followups (
        task TEXT PRIMARY KEY, scope TEXT NOT NULL, generation INTEGER NOT NULL, packet TEXT NOT NULL,
        spent INTEGER NOT NULL DEFAULT 0)""")
    return con


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def local_path(root, value):
    candidate = Path(value)
    if not value or candidate.anchor or ".." in candidate.parts:
        raise ValueError("QA evidence paths must be workspace-relative.")
    path = (root / candidate).resolve()
    if not path.is_relative_to(root):
        raise ValueError("QA evidence path leaves the workspace.")
    return path


def read_bounded(path, limit):
    if not path.is_file():
        raise ValueError("QA evidence must be a readable regular file.")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("QA evidence exceeds the snapshot size limit.")
    return data


def manifest_snapshot(cwd, manifest):
    root = Path(cwd)
    path = local_path(root, manifest)
    data = read_bounded(path, min(MAX_BYTES, 128 * 1024))
    spec = json.loads(data)
    if not (isinstance(spec, dict) and isinstance(spec.get("target"), str) and spec["target"].strip()
            and isinstance(spec.get("artifacts"), list) and 0 < len(spec["artifacts"]) <= MAX_FILES
            and all(isinstance(item, str) for item in spec["artifacts"])
            and isinstance(spec.get("verification"), list) and isinstance(spec.get("caveats"), list)):
        raise ValueError("QA manifest needs a target, artifact paths, verification and caveats.")
    remaining = MAX_BYTES - len(data)
    files = []
    for item in spec["artifacts"]:
        artifact = read_bounded(local_path(root, item), remaining)
        remaining -= len(artifact)
        files.append((item, hashlib.sha256(artifact).hexdigest()))
    observations = json.dumps({key: spec[key] for key in ("target", "verification", "caveats")},
                              ensure_ascii=False, sort_keys=True)
    if len(observations) > 1200:
        raise ValueError("Keep the QA manifest's target, verification and caveats within 1200 characters.")
    return "manifest:" + digest([manifest, hashlib.sha256(data).hexdigest(), files]), observations


def git_snapshot(cwd):
    if not cwd:
        return None
    deadline = time.monotonic() + GIT_TIMEOUT
    env = {key: value for key, value in os.environ.items()
           if key not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR")}
    env["GIT_OPTIONAL_LOCKS"] = "0"

    def git(*args):
        with tempfile.TemporaryFile() as output:
            subprocess.run(["git", "-C", cwd, "-c", "core.fsmonitor=false", *args],
                           stdout=output, stderr=subprocess.DEVNULL,
                           timeout=max(0.01, deadline - time.monotonic()), check=True, env=env)
            output.seek(0)
            data = output.read(128 * 1024 + 1)
        if len(data) > 128 * 1024:
            raise ValueError("Git snapshot output is too large.")
        return data

    try:
        root = Path(os.fsdecode(git("rev-parse", "--show-toplevel").rstrip(b"\r\n"))).resolve()
        status = git("status", "--porcelain=v2", "--branch", "-z", "--untracked-files=all", "--no-renames",
                     "--ignore-submodules=none").split(b"\0")[:-1]
        head = next((item[13:] for item in status if item.startswith(b"# branch.oid ")), b"")
        changes = [item for item in status if not item.startswith(b"# ")]
        if not re.fullmatch(rb"[0-9a-f]{40}|[0-9a-f]{64}", head) or len(changes) > MAX_FILES:
            return None
        remaining = MAX_BYTES
        files = []
        for item in sorted(changes):
            if time.monotonic() >= deadline:
                return None
            if item.startswith(b"1 "):
                # Porcelain v2 includes the index blob and modes for each ordinary change.
                *metadata, name = item.split(b" ", 8)
            elif item.startswith(b"? "):
                metadata, name = [b"?"], item[2:]
            else:
                return None
            relative = os.fsdecode(name)
            path = root / relative
            if path.is_symlink():
                detail = ["symlink", os.readlink(path)]
            elif not path.exists():
                detail = ["missing"]
            else:
                data = read_bounded(local_path(root, relative), remaining)
                remaining -= len(data)
                detail = [path.stat().st_mode, hashlib.sha256(data).hexdigest()]
            files.append([[value.decode("ascii") for value in metadata], relative, detail])
        return "git:" + digest([str(root), head.decode(), files])
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def ordinary_snapshot(cwd, edits):
    return git_snapshot(cwd) or f"calls:{edits}"


def qa_evidence(scope, edits):
    if scope["manifest"] is None:
        snapshot = git_snapshot(scope["cwd"])
        if not snapshot and scope.get("snapshot", "").startswith("git:"):
            return "unverified", None
        return snapshot or f"calls:{edits}", None
    try:
        return manifest_snapshot(scope["cwd"], scope["manifest"])
    except (OSError, ValueError, RuntimeError):
        return "unverified", None


def approved(con, scope_id, generation, packet):
    row = con.execute("SELECT approval FROM qa_approvals WHERE scope=? AND generation=? AND packet=?",
                      (scope_id, generation, packet)).fetchone()
    return json.loads(row["approval"]) if row else None


def advance_scope(con, scope, snapshot):
    if snapshot != scope["snapshot"]:
        con.execute("UPDATE qa_scopes SET snapshot=?, generation=generation+1, packet=NULL WHERE id=?",
                    (snapshot, scope["id"]))


def shell_text(payload):
    args = payload.get("tool_input") or {}
    if not isinstance(args, dict):
        return ""
    return str(args.get("command", args.get("cmd", ""))).strip()


def example(task, stage):
    return (f"python '{SCRIPT.as_posix()}' review {task} {stage} "
            "'task goal' 'specific plan or actual changes and checks' 'focused question?' ")


def gate_command(command):
    """Recognize only literal commands targeting this installed adapter."""
    def quoted(paths):
        options = []
        for path in paths:
            if not any(char in path for char in "'\u2018\u2019\u201a\u201b\r\n"):
                options.append(re.escape(f"'{path}'"))
            if not any(char in path for char in '"\u201c\u201d\u201e\u201f$%\x60!\r\n'):
                options.append(re.escape(f'"{path}"'))
        return "(?:" + "|".join(sorted(set(options))) + ")"

    script = quoted({str(SCRIPT), SCRIPT.as_posix()})
    executable = Path(sys.executable)
    python = r"(?:python(?:\.exe)?|(?:& )?" + quoted({str(executable), executable.as_posix()}) + ")"
    python += r"(?: -B| -X utf8){0,2}"
    # Double quotes admit only literal arguments in the supported shells.
    text_arg = r"""(?:'[^'\u2018\u2019\u201a\u201b\r\n]+'|"[^"$%\x60!\\\u201c\u201d\u201e\u201f\r\n]+")"""
    options = (r"(?: --preview| --review-limit (?:5|10|15)| --decision-kind (?:"
               + "|".join(KINDS) + r")| --needs-user (?:permission|information|decision)| --user-resolved"
               + r"| --(?:criterion|constraint) " + text_arg
               + r"| --remaining-seconds [0-9]+(?:\.[0-9]+)?| --qa-evidence " + text_arg
               + r"| --resume-qa " + KEY + ")*")
    return re.fullmatch(
        rf"(?P<prefix>{python} {script}) (?:(?P<context>context)|review (?P<task>{KEY})"
        rf" (?:plan|qa)(?: {text_arg}){{3}}{options})", command)


def checkpoint_command(command):
    """Recognize a standalone Second Brain checkpoint without invalidating project QA."""
    brain = ROOT.parents[1] / "skills/second-brain/scripts/brain_cli.py"
    paths = {str(brain), brain.as_posix()}
    names = [re.escape(path) for path in paths]
    script = "(?:" + "|".join(names) + ")"
    token = r"(?:[\w.,:/\\-]+|'[^'\u2018\u2019\u201a\u201b\r\n]*')"
    return re.fullmatch(rf"python (?:{script}|'{script}') (?:--json )?"
                        rf"(?:search|show|list|add|update)(?: {token})+", command)


def block(event, reason):
    if event == "PreToolUse":
        return {"hookSpecificOutput": {"hookEventName": event, "permissionDecision": "deny",
                                       "permissionDecisionReason": reason}}
    return {"decision": "block", "reason": reason}


def legacy_stop(con, task, row, turn, continued):
    failed = False
    scope = con.execute("SELECT * FROM qa_scopes WHERE id=?", (turn["scope"],)).fetchone()
    if scope:
        snapshot, _ = qa_evidence(dict(scope), row["edits"])
        if snapshot == "unverified" and scope["manifest"] is None:
            failed = True
        else:
            advance_scope(con, scope, snapshot)
        if snapshot != "unverified" and snapshot == scope["snapshot"]:
            key = (scope["id"], scope["generation"], scope["packet"])
            if approved(con, *key):
                return {}
            if con.execute("UPDATE qa_followups SET spent=1 WHERE task=? AND scope=? AND generation=? "
                           "AND packet=? AND spent=0", (task, *key)).rowcount:
                con.execute("UPDATE qa_turns SET notice=2 WHERE task=?", (task,))
                return block("Stop", "Spot Advisor final QA gave unresolved feedback. Resume the original task now. "
                             "Use the latest review to do one feasible, authorized local check or correction, "
                             "and verify the result before replying. Do not just summarize the feedback or "
                             "resubmit the same QA request. If the next action needs permission, unavailable "
                             "access, or user input, report the specific blocker instead. This continuation "
                             "is offered once.")
            failed = con.execute("SELECT 1 FROM qa_failures WHERE scope=? AND generation=? AND packet=?",
                                 key).fetchone() is not None
    elif turn["baseline"] is None or ordinary_snapshot(turn["cwd"], row["edits"]) == turn["baseline"]:
        return {}
    if turn["notice"] == 2 or (turn["notice"] == 1 and not continued):
        return {}
    if continued or failed:
        con.execute("UPDATE qa_turns SET notice=2 WHERE task=?", (task,))
        return {"systemMessage": "Spot Advisor final QA incomplete for this revision. Report the missing review."}
    con.execute("UPDATE qa_turns SET notice=1 WHERE task=?", (task,))
    reason = ("Spot Advisor final QA review required. Supply the actual changes, verification results "
              "and remaining question. Preview with --preview, then repeat without it. "
              "This is the only blocking reminder this turn. Report any missing review as incomplete. "
              + example(task, "qa"))
    if scope and scope["manifest"]:
        reason = reason.rstrip() + " --resume-qa " + scope["id"]
    return block("Stop", reason)


def handle(data):
    event = data["hook_event_name"]
    if event not in ("PreToolUse", "Stop", "UserPromptSubmit"):
        return {}
    identity = [data.get("session_id"), data.get("turn_id")]
    continued = data.get("stop_hook_active") is True
    if not all(isinstance(x, str) and x for x in identity):
        if event == "UserPromptSubmit":
            return {}
        if event == "Stop":
            return {} if continued else {"systemMessage": "Spot Advisor cannot verify QA without Codex session and turn IDs."}
        return block(event, "Spot Advisor needs Codex session_id and turn_id.")
    task = hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:32]
    shell = data.get("tool_name", "").lower() in ("bash", "shell", "shell_command", "exec_command", "powershell")
    command = shell_text(data) if shell else ""
    if shell and (READ.fullmatch(command) or checkpoint_command(command)):
        return {}
    gate = gate_command(command) if shell else None
    if gate and gate["task"]:
        if gate["task"] == task:
            return {}
        return block(event, f"Stale Spot Advisor gate ID. Current gate ID: {task}. "
                     "Run the installed gate's standalone context command before retrying.")
    config = settings()
    profile = config.get("review_profile")
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        created = con.execute("INSERT OR IGNORE INTO tasks(id) VALUES (?)", (task,)).rowcount
        cwd = data.get("cwd")
        cwd = str(Path(cwd).resolve()) if isinstance(cwd, str) and Path(cwd).is_absolute() else ""
        if created and profile:
            con.execute("INSERT INTO task_profiles VALUES (?,?)", (task, profile))
            con.execute("INSERT INTO task_routes VALUES (?,?)", (task, json.dumps({**config, "cwd": cwd})))
        stored = con.execute("SELECT profile FROM task_profiles WHERE task=?", (task,)).fetchone()
        profile = stored["profile"] if stored else None
        if event == "UserPromptSubmit":
            if not profile or config.get("routing") != "counsel":
                return {}
            context = ("Use Spot Advisor before committing to a material diagnosis, design or plan, and again "
                       "before reporting important work complete. Skip routine verified requests. Bring the actual "
                       "problem, user criteria, facts and unknowns. Ask for a lean, a route, or critical feedback; "
                       "use its answer and decision graph. For a release or high-impact irreversible choice use "
                       "--decision-kind release or high_impact_irreversible on the first review. For a bounded "
                       "diagnostic use --decision-kind single_check. Run the installed command with your own "
                       "arguments: " + example(task, "plan") + "Repeat with qa against the finished result. "
                       "Use --criterion for a distinct user requirement. Answer material clarification locally.")
            return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": context}}
        row = con.execute("SELECT * FROM tasks WHERE id=?", (task,)).fetchone()
        if not profile:
            # Older adapters didn't store a starting snapshot for in-flight edits.
            baseline = "calls:0" if row["edits"] else None
            con.execute("INSERT OR IGNORE INTO qa_turns(task, session, cwd, baseline) VALUES (?,?,?,?)",
                        (task, identity[0], cwd, baseline))
            turn = con.execute("SELECT * FROM qa_turns WHERE task=?", (task,)).fetchone()
        if event == "PreToolUse":
            if gate and gate["context"]:
                if profile:
                    return {"hookSpecificOutput": {"hookEventName": event, "permissionDecision": "allow",
                            "updatedInput": {"command": gate["prefix"] + " context --task " + task}}}
                return block(event, f"Current gate ID: {task}. Use " + example(task, "plan"))
            if profile:
                held = con.execute("SELECT 1 FROM critical_reviews WHERE task=? AND (approved=0 OR needs_user IS NOT NULL)",
                                   (task,)).fetchone()
                if held:
                    return quiet_hook(con, task, block(event, "Critical action awaits its matching review or caller input."))
                con.execute("UPDATE tasks SET edits=edits+1 WHERE id=?", (task,))
                return {}
            if not row["plan"]:
                return block(event, "Spot Advisor plan review required before this edit-capable tool. "
                             "Run the following as a standalone shell command, replacing the three quoted "
                             "arguments with current evidence. Preview with --preview, then repeat without it. "
                             + example(task, "plan"))
            if turn["baseline"] is None:
                con.execute("UPDATE qa_turns SET baseline=? WHERE task=?",
                            (ordinary_snapshot(turn["cwd"], row["edits"]), task))
            con.execute("UPDATE tasks SET edits=edits+1 WHERE id=?", (task,))
            return {}
        if profile:
            return quiet_hook(con, task, {})
        return legacy_stop(con, task, row, turn, continued)


def quiet_hook(con, task, output):
    row = con.execute("SELECT rowid, needs_user FROM critical_reviews WHERE task=? AND needs_user IS NOT NULL "
                      "AND notified=0 ORDER BY rowid LIMIT 1", (task,)).fetchone()
    if row:
        con.execute("UPDATE critical_reviews SET notified=1 WHERE rowid=?", (row["rowid"],))
        output["systemMessage"] = f"Spot Advisor needs your {row['needs_user']} for the pending critical action."
    return output


def qa_spec(con, args):
    turn = con.execute("SELECT * FROM qa_turns WHERE task=?", (args.task,)).fetchone()
    if not turn:
        raise ValueError("Request the current gate context before reviewing QA.")
    session, cwd = turn["session"], turn["cwd"]
    if args.resume_qa or (turn["scope"] and not args.qa_evidence):
        scope = con.execute("SELECT * FROM qa_scopes WHERE id=?", (args.resume_qa or turn["scope"],)).fetchone()
        if not scope or (scope["session"], scope["cwd"]) != (session, cwd):
            raise ValueError("QA scope is unknown in this Codex session and workspace.")
        if args.resume_qa and (not scope["manifest"] or not cwd):
            raise ValueError("Only a registered evidence scope can resume across turns.")
        return {k: scope[k] for k in ("id", "session", "cwd", "manifest")}
    manifest = None
    scope_id = args.task
    if args.qa_evidence:
        if not cwd:
            raise ValueError("The Codex hook did not supply a workspace for QA evidence.")
        local_path(Path(cwd), args.qa_evidence)
        manifest = Path(args.qa_evidence).as_posix()
        scope_id = digest([args.task, manifest])[:32]
    return dict(id=scope_id, session=session, cwd=cwd, manifest=manifest)


def prepare_qa(con, args, spec, packet, edits):
    scope = con.execute("SELECT * FROM qa_scopes WHERE id=?", (spec["id"],)).fetchone()
    snapshot, observations = qa_evidence(dict(scope) if scope else spec, edits)
    generation = 0 if scope is None else scope["generation"] + (snapshot != scope["snapshot"])
    transient_git_failure = snapshot == "unverified" and spec["manifest"] is None
    if not args.preview and not transient_git_failure:
        if scope is None:
            if snapshot != "unverified":
                con.execute("INSERT INTO qa_scopes(id, session, cwd, manifest, snapshot, generation) "
                            "VALUES (?, ?, ?, ?, ?, 0)",
                            (spec["id"], spec["session"], spec["cwd"], spec["manifest"], snapshot))
        else:
            advance_scope(con, scope, snapshot)
        if scope is not None or snapshot != "unverified":
            con.execute("UPDATE qa_turns SET scope=? WHERE task=?", (spec["id"], args.task))
            con.execute("UPDATE qa_scopes SET packet=? WHERE id=?", (packet, spec["id"]))
    return snapshot, observations, generation, approved(con, spec["id"], generation, packet)


def review(args):
    if not re.fullmatch(KEY, args.task):
        raise ValueError("Use the gate ID from the hook.")
    with db() as con:
        if not con.execute("SELECT 1 FROM tasks WHERE id=?", (args.task,)).fetchone():
            raise ValueError("Unknown gate ID. Request the current context from Codex.")
        profile = con.execute("SELECT 1 FROM task_profiles WHERE task=?", (args.task,)).fetchone()
        legacy_qa = not profile and args.stage == "qa"
        if (args.qa_evidence or args.resume_qa) and not legacy_qa:
            raise ValueError("Evidence scopes apply only to legacy final QA.")
        spec = qa_spec(con, args) if legacy_qa else None
    task_dir = ROOT / "sessions" / (spec["id"] if spec else args.task)
    task_dir.mkdir(parents=True, exist_ok=True)
    if args.preview:
        return review_packet(args, task_dir, spec)
    # Serialize the cache lookup through receipt publication for this task only.
    # SQLite releases this process lock even if the adapter is interrupted.
    with sqlite3.connect(task_dir / "review.lock", timeout=0) as guard:
        try:
            guard.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            raise ValueError("Another review is in progress for this task.") from exc
        return review_packet(args, task_dir, spec)


def review_packet(args, task_dir, spec=None):
    stage = args.stage
    with db() as con:
        saved = con.execute("SELECT config FROM task_routes WHERE task=?", (args.task,)).fetchone()
    config = json.loads(saved["config"]) if saved else settings()
    # In-flight turns created by pre-v3 installations retain the pre-migration settings.
    if not saved and config.get("routing") == "counsel":
        config = config.get("previous_settings", {"advisor": config["advisor"], "routing": "fixed"})
    counsel = config.get("routing") == "counsel"
    workspace = config.get("cwd")
    if counsel and args.decision_kind == "ordinary":
        args.decision_kind = "acceptance" if stage == "qa" else "planning"
    critical = args.decision_kind in CRITICAL
    fingerprint = digest([args.goal, args.evidence, args.question])
    advisor_task = spec["id"] if spec else args.task
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        stored = con.execute("SELECT profile FROM task_profiles WHERE task=?", (args.task,)).fetchone()
        profile = stored["profile"] if stored else None
        if (args.needs_user or args.user_resolved) and not (profile and critical):
            raise ValueError("Human input applies to a caller-classified critical review in a quiet profile.")
        if args.decision_kind != "ordinary" and not profile:
            raise ValueError("Caller-directed hook reviews require a configured review profile.")
        edits = con.execute("SELECT edits FROM tasks WHERE id=?", (args.task,)).fetchone()["edits"]
        if spec:
            snapshot, observations, generation, cached_qa = prepare_qa(con, args, spec, fingerprint, edits)
            revision = f"qa-evidence-{generation}"
        else:
            revision = "plan-0" if stage == "plan" else f"qa-{edits}"
        decision = hashlib.sha256(json.dumps([stage, args.decision_kind, args.goal, args.question]).encode()).hexdigest()
        hold_key = (args.task, revision, decision)
        if profile and critical and not args.preview:
            con.execute("INSERT OR IGNORE INTO critical_reviews(task, revision, decision) VALUES (?,?,?)", hold_key)
            con.execute("UPDATE critical_reviews SET approved=0 WHERE task=? AND revision=? AND decision=?", hold_key)
            if args.needs_user:
                con.execute("UPDATE critical_reviews SET needs_user=? WHERE task=? AND revision=? AND decision=?",
                            (args.needs_user, *hold_key))
            elif args.user_resolved:
                con.execute("UPDATE critical_reviews SET needs_user=NULL WHERE task=? AND revision=? AND decision=?", hold_key)
        cached = con.execute("SELECT receipt FROM reviews WHERE task=? AND revision=? AND fingerprint=?",
                             (args.task, revision, fingerprint)).fetchone()
        if cached and not profile and not spec:
            return {"status": "already_reviewed", "revision": revision, "consultation_id": cached["receipt"]}
    if spec:
        if snapshot == "unverified":
            if spec["manifest"]:
                raise ValueError("QA evidence is unverified. Check the manifest and its workspace-relative files.")
            raise ValueError("QA Git snapshot is unavailable. Retry when the workspace can be read.")
        if cached_qa:
            return {**cached_qa, "status": "already_reviewed"}
    state = {"task_id": advisor_task, "phase": stage, "revision": revision, "goal": args.goal,
             "constraints": ["Use the supplied evidence."], "acceptance": ["Return a checkable next action."],
             "evidence": [args.evidence]}
    if spec:
        state["acceptance"] = [
            "Begin Verdict with ACCEPT only when the reported evidence supports final QA within its stated caveats.",
            "Use REWORK or NEEDS_EVIDENCE if a substantive check or correction remains.",
        ]
        state["evidence"].append("Local artifact snapshot: " + snapshot)
        if observations:
            state["evidence"].insert(0, "Declared QA observations: " + observations)
    if counsel:
        state["constraints"] = args.constraint
        state["acceptance"] = args.criterion or [args.goal]
        if stage == "qa":
            snapshot = git_snapshot(workspace)
            if not snapshot:
                raise ValueError("Use a revision-bound v3 state file for QA outside a readable Git checkout.")
            revision = state["revision"] = revision + "-" + snapshot
    advisor = config["advisor"]
    # Unique input per call so a concurrent preview cannot overwrite an in-flight review.
    with tempfile.NamedTemporaryFile(mode="w", dir=task_dir, encoding="utf-8",
                                     suffix=".json", delete=False) as f:
        json.dump(state, f)
    try:
        cmd = [sys.executable, advisor, "--state-file", f.name,
               "--session-file", str(task_dir / "session.json"), "--trigger", "manual",
               "--question", args.question]
        if args.review_limit is not None:
            cmd.extend(["--review-limit", str(args.review_limit)])
        selected_model = (
            (config.get("critical_model") or config.get("model"))
            if profile and critical else config.get("model")
        )
        if selected_model:
            cmd.extend(["--model", selected_model])
        if config.get("critical_model"):
            cmd.extend(["--critical-model", config["critical_model"]])
        if profile:
            cmd.extend(["--review-profile", profile, "--decision-kind", args.decision_kind])
            if config.get("routing"):
                cmd.extend(["--routing", config["routing"]])
        if args.remaining_seconds is not None:
            cmd.extend(["--remaining-seconds", str(args.remaining_seconds)])
        result = subprocess.run(cmd + (["--preview"] if args.preview else []),
                                capture_output=True, text=True, encoding="utf-8")
        if profile:
            try:
                reply = json.loads(result.stdout)
            except (ValueError, TypeError):
                reply = {"status": "unavailable"}
            if not isinstance(reply, dict):
                reply = {"status": "unavailable"}
            if args.preview:
                return reply
            disposition = "hold_critical" if critical else "continue_locally"
            if counsel and stage == "qa" and git_snapshot(workspace) != snapshot:
                return {"status": "stale", "disposition": "hold_critical" if critical else "rework", "revision": revision}
            if not result.returncode and reply.get("disposition") in ("reviewed", "gather_evidence", "rework"):
                validate_receipt(reply, args.task, revision, task_dir, kind=args.decision_kind,
                                 critical_model=("gpt-6.2-astra" if counsel else config.get("critical_model")),
                                 counsel=counsel)
                disposition = reply["disposition"]
                if critical and disposition in ("rework", "gather_evidence"):
                    reply["critical_disposition"] = "hold_critical"
                if critical and disposition == "reviewed":
                    with db() as con:
                        con.execute("BEGIN IMMEDIATE")
                        if con.execute("SELECT edits FROM tasks WHERE id=?", (args.task,)).fetchone()["edits"] != edits:
                            raise ValueError("Edits occurred during review. Review the current revision.")
                        # A current matching review supersedes stale reviews for this same action.
                        # An outstanding human requirement survives that transition.
                        con.execute("UPDATE critical_reviews SET approved=1 WHERE task=? AND decision=?",
                                    (args.task, decision))
                        if args.user_resolved:
                            con.execute("UPDATE critical_reviews SET needs_user=NULL WHERE task=? AND decision=?",
                                        (args.task, decision))
                        if con.execute("SELECT 1 FROM critical_reviews WHERE task=? AND decision=? AND needs_user IS NOT NULL",
                                       (args.task, decision)).fetchone():
                            disposition = "hold_critical"
            content = {k: reply[k] for k in ("advice", "advice_fields") if k in reply and reply.get("status") == "ok"}
            return {**content, **{k: reply[k] for k in ("status", "consultation_id", "request_id",
                                             "task_id", "model", "review_round", "max_rounds", "remaining_rounds",
                                             "budget_reason", "original_attempt_id", "reused", "routing", "critical_disposition") if k in reply},
                    "revision": revision, "disposition": disposition, "advisor_exit": result.returncode}
        next_limit = None
        try:
            if result.returncode:
                try:
                    failure = json.loads(result.stdout)
                    next_limit = failure.get("next_review_limit")
                except (ValueError, AttributeError):
                    pass
                raise ValueError((result.stdout or result.stderr).strip())
            reply = json.loads(result.stdout)
            if not args.preview:
                validate_receipt(reply, advisor_task, revision, scoped=spec is not None)
        except ValueError:
            if spec and not next_limit and not args.preview:
                with db() as con:
                    con.execute("INSERT OR IGNORE INTO qa_failures VALUES (?, ?, ?)",
                                (spec["id"], generation, fingerprint))
            raise
    finally:
        Path(f.name).unlink(missing_ok=True)
    if args.preview:
        return reply
    receipt = reply["consultation_id"]
    if spec:
        complete = bool(ACCEPT.match((reply.get("advice_fields") or {}).get("verdict", "")))
        result = {"status": "ok" if complete else "qa_incomplete", "stage": stage, "revision": revision,
                  "qa_scope": spec["id"], "consultation_id": receipt, "advice": reply["advice"],
                  **{k: reply[k] for k in ("review_round", "max_rounds", "remaining_rounds") if k in reply}}
        with db() as con:
            con.execute("BEGIN IMMEDIATE")
            scope = con.execute("SELECT * FROM qa_scopes WHERE id=?", (spec["id"],)).fetchone()
            turn = con.execute("SELECT scope FROM qa_turns WHERE task=?", (args.task,)).fetchone()
            current_edits = con.execute("SELECT edits FROM tasks WHERE id=?", (args.task,)).fetchone()["edits"]
            current_snapshot, _ = qa_evidence(dict(scope), current_edits)
            if (current_snapshot != snapshot or scope["generation"] != generation
                    or scope["packet"] != fingerprint or turn["scope"] != spec["id"]):
                if scope["generation"] == generation and not (
                        current_snapshot == "unverified" and spec["manifest"] is None):
                    advance_scope(con, scope, current_snapshot)
                con.commit()
                raise ValueError("Evidence changed during review. Review the current QA revision.")
            if complete:
                con.execute("INSERT OR REPLACE INTO qa_approvals VALUES (?, ?, ?, ?)",
                            (spec["id"], generation, fingerprint, json.dumps(result)))
            else:
                fields = reply["advice_fields"]
                if FOLLOWUP.match(fields.get("verdict") or "") and fields.get("do") and fields.get("verify"):
                    con.execute("INSERT INTO qa_followups(task, scope, generation, packet) VALUES (?, ?, ?, ?) "
                                "ON CONFLICT(task) DO UPDATE SET scope=excluded.scope, generation=excluded.generation, "
                                "packet=excluded.packet WHERE qa_followups.spent=0",
                                (args.task, spec["id"], generation, fingerprint))
        return result
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        if stage == "plan":
            update = "UPDATE tasks SET plan=? WHERE id=? AND edits=?"
        else:
            update = "UPDATE tasks SET qa=?, qa_revision=edits WHERE id=? AND edits=?"
        if not con.execute(update, (receipt, args.task, edits)).rowcount:
            raise ValueError("Edits occurred during review. Review the current revision.")
        con.execute("INSERT OR IGNORE INTO reviews VALUES (?,?,?,?)", (args.task, revision, fingerprint, receipt))
    return {"status": "ok", "stage": stage, "revision": revision,
            "consultation_id": receipt, "advice": reply["advice"],
            **{k: reply[k] for k in ("review_round", "max_rounds", "remaining_rounds") if k in reply}}


def validate_receipt(reply, task, revision, task_dir=None, *, kind=None, critical_model=None, scoped=False, counsel=False):
    if not isinstance(reply, dict):
        raise ValueError("No matching successful Spot Advisor receipt.")
    receipt = reply.get("consultation_id")
    attempts = reply.get("attempts", [])
    if task_dir and reply.get("reused"):
        journal = task_dir / "session.json.attempts.jsonl"
        if journal.is_file():
            with journal.open(encoding="utf-8") as stream:
                attempts = [a for line in stream if line.endswith("\n") and (a := json.loads(line)).get("event") == "finished"
                            and a.get("attempt_id") == reply.get("original_attempt_id")]
    fields = reply.get("advice_fields") or {}
    if counsel:
        expected_effort = "high" if kind in CRITICAL else "medium" if kind in (
            "query_rewrite", "source_lookup", "single_check", "screenshot_check", "tool_choice") else "low"
        expected_model = "gpt-6.2-sol" if expected_effort == "medium" else "gpt-6.2-astra"
        if reply.get("model") != expected_model or not fields.get("graph"):
            raise ValueError("Missing decision graph or incorrect advisor model.")
        attempts = [a for a in attempts if isinstance(a, dict) and a.get("reasoning_effort") == expected_effort]
    if kind in CRITICAL and not (counsel and fields.get("decision") in ("REWORK", "NEEDS_EVIDENCE")) and (reply.get("model") != (critical_model or "gpt-6.1-terra") or not (
            ACCEPT.match(fields.get("verdict", "")) or fields.get("action"))):
        raise ValueError("The critical decision lacks an affirmative review from the configured model.")
    if not (reply.get("status") == "ok" and receipt and reply.get("advice_fields")
            and reply.get("task_id") == task and reply.get("revision") == revision
            and isinstance(attempts, list)
            and any(isinstance(a, dict) and a.get("status") == "ok" and a.get("dispatch_possible")
                    and (not scoped or (a.get("task_id"), a.get("revision")) == (task, revision))
                    and a.get("consultation_id") == receipt and (not task_dir or
                    a.get("task_id") == task and a.get("revision") == revision and a.get("model") == reply.get("model")
                    and (a.get("routing") or {}).get("decision_kind") == kind)
                    for a in attempts)):
        raise ValueError("No matching successful Spot Advisor receipt.")


def main():
    if sys.argv[1:] == ["hook"]:
        event = ""
        data = {}
        try:
            payload = json.load(sys.stdin)
            event = payload["hook_event_name"]
            output = handle(payload)
        except (OSError, sqlite3.Error, KeyError, ValueError, TypeError) as exc:
            if event == "Stop":
                output = {} if data.get("stop_hook_active") is True else {
                    "systemMessage": "Spot Advisor could not check final QA. Report the review as unverified."}
            elif event == "PreToolUse":
                output = block(event, f"Spot Advisor gate could not check the review: {exc}")
            else:
                print(f"Invalid Spot Advisor hook input: {exc}", file=sys.stderr)
                return 2
        print(json.dumps(output))
        return 0
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    context = subs.add_parser("context", help="Ask the Codex PreToolUse hook for the active gate ID.")
    context.add_argument("--task", help=argparse.SUPPRESS)
    p = subs.add_parser("review")
    p.add_argument("task")
    p.add_argument("stage", choices=STAGES)
    for name in ("goal", "evidence", "question"):
        p.add_argument(name)
    p.add_argument("--preview", action="store_true")
    p.add_argument("--review-limit", type=int, choices=(5, 10, 15))
    p.add_argument("--remaining-seconds", type=float)
    p.add_argument("--decision-kind", choices=KINDS, default="ordinary")
    p.add_argument("--criterion", action="append", default=[], help="User acceptance criterion; repeat as needed.")
    p.add_argument("--constraint", action="append", default=[], help="User constraint or priority; repeat as needed.")
    human = p.add_mutually_exclusive_group()
    human.add_argument("--needs-user", choices=("permission", "information", "decision"))
    human.add_argument("--user-resolved", action="store_true")
    evidence = p.add_mutually_exclusive_group()
    evidence.add_argument("--qa-evidence")
    evidence.add_argument("--resume-qa")
    args = parser.parse_args()
    if args.command == "context":
        if args.task and re.fullmatch(KEY, args.task):
            print("Current gate ID: " + args.task)
            return 0
        if settings().get("review_profile"):
            print(json.dumps({"status": "hook_context_unavailable", "disposition": "continue_locally",
                              "critical_disposition": "hold_critical", "notify_user": False}))
            return 1
        parser.exit(1, "No active Codex pre-tool hook intercepted this command. Check hook trust.\n")
    try:
        print(json.dumps(review(args), ensure_ascii=True))
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f"{exc}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
