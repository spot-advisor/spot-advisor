"""Optional local Codex hooks. The hook handlers only consult local review records."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile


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
         "screenshot_check", "source_conflict", "tool_choice", *CRITICAL)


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
    con.execute("""CREATE TABLE IF NOT EXISTS critical_reviews (
        task TEXT, revision TEXT, decision TEXT, approved INTEGER DEFAULT 0,
        needs_user TEXT, notified INTEGER DEFAULT 0, PRIMARY KEY(task, revision, decision))""")
    return con


def shell_text(payload):
    args = payload.get("tool_input") or {}
    if not isinstance(args, dict):
        return ""
    return str(args.get("command", args.get("cmd", ""))).strip()


def example(task, stage):
    return (f"python '{SCRIPT.as_posix()}' review {task} {stage} "
            "'task goal' 'specific plan or actual changes and checks' 'focused question?' ")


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


def handle(data):
    event = data["hook_event_name"]
    if event not in ("PreToolUse", "Stop"):
        return {}
    identity = [data.get("session_id"), data.get("turn_id")]
    if not all(isinstance(x, str) and x for x in identity):
        return block(event, "Spot Advisor needs Codex session_id and turn_id.")
    task = hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:32]
    shell = data.get("tool_name", "").lower() in ("bash", "shell", "shell_command", "exec_command", "powershell")
    command = shell_text(data) if shell else ""
    if shell and (READ.fullmatch(command) or checkpoint_command(command)):
        return {}
    profile = settings().get("review_profile")
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        created = con.execute("INSERT OR IGNORE INTO tasks(id) VALUES (?)", (task,)).rowcount
        if created and profile:
            con.execute("INSERT INTO task_profiles VALUES (?,?)", (task, profile))
        stored = con.execute("SELECT profile FROM task_profiles WHERE task=?", (task,)).fetchone()
        profile = stored["profile"] if stored else None
        row = con.execute("SELECT * FROM tasks WHERE id=?", (task,)).fetchone()
        if event == "PreToolUse":
            if shell:
                prefix = f"python '{SCRIPT.as_posix()}'"
                if command == prefix + " context":
                    if profile:
                        return {"hookSpecificOutput": {"hookEventName": event, "permissionDecision": "allow",
                                "updatedInput": {"command": prefix + " context --task " + task}}}
                    return block(event, f"Current gate ID: {task}. Use " + example(task, "plan"))
                # An exact standalone invocation allows review without opening a generic shell path.
                invocation = (re.escape(prefix) + " review " + task
                              + r" (?:plan|qa)(?: '[^'\u2018\u2019\u201a\u201b\r\n]+'){3}"
                              + r"(?: --preview| --review-limit (?:5|10|15)| --decision-kind (?:"
                              + "|".join(KINDS) + r")| --needs-user (?:permission|information|decision)| --user-resolved"
                              + r"| --remaining-seconds [0-9]+(?:\.[0-9]+)?)*")
                if re.fullmatch(invocation, command):
                    return {}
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
            con.execute("UPDATE tasks SET edits=edits+1 WHERE id=?", (task,))
            return {}
        if profile:
            return quiet_hook(con, task, {})
        if row["qa"] and row["qa_revision"] == row["edits"]:
            return {}
        reason = ("Spot Advisor final QA review required. Supply the actual changes, verification results "
                  "and remaining question. Preview with --preview, then repeat without it. "
                  "This is the only reminder for this revision. Report any missing review as incomplete. "
                  + example(task, "qa"))
        first = con.execute("INSERT OR IGNORE INTO reminders VALUES (?,?)", (task, row["edits"])).rowcount
        if not first:
            return {}
        if row["qa_failure_revision"] != row["edits"]:
            return block(event, reason)
        return {"systemMessage": "Spot Advisor final QA incomplete for this revision. Report the missing review."}


def quiet_hook(con, task, output):
    row = con.execute("SELECT rowid, needs_user FROM critical_reviews WHERE task=? AND needs_user IS NOT NULL "
                      "AND notified=0 ORDER BY rowid LIMIT 1", (task,)).fetchone()
    if row:
        con.execute("UPDATE critical_reviews SET notified=1 WHERE rowid=?", (row["rowid"],))
        output["systemMessage"] = f"Spot Advisor needs your {row['needs_user']} for the pending critical action."
    return output


def review(args):
    if not re.fullmatch(KEY, args.task):
        raise ValueError("Use the gate ID from the hook.")
    with db() as con:
        if not con.execute("SELECT 1 FROM tasks WHERE id=?", (args.task,)).fetchone():
            raise ValueError("Unknown gate ID. Request the current context from Codex.")
    task_dir = ROOT / "sessions" / args.task
    task_dir.mkdir(parents=True, exist_ok=True)
    if args.preview:
        return review_packet(args, task_dir)
    # Serialize the cache lookup through receipt publication for this task only.
    # SQLite releases this process lock even if the adapter is interrupted.
    with sqlite3.connect(task_dir / "review.lock", timeout=0) as guard:
        try:
            guard.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            raise ValueError("Another review is in progress for this task.") from exc
        return review_packet(args, task_dir)


def review_packet(args, task_dir):
    stage = args.stage
    config = settings()
    critical = args.decision_kind in CRITICAL
    fingerprint = hashlib.sha256(json.dumps([args.goal, args.evidence, args.question]).encode()).hexdigest()
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        stored = con.execute("SELECT profile FROM task_profiles WHERE task=?", (args.task,)).fetchone()
        profile = stored["profile"] if stored else None
        if (args.needs_user or args.user_resolved) and not (profile and critical):
            raise ValueError("Human input applies to a caller-classified critical review in a quiet profile.")
        if args.decision_kind != "ordinary" and not profile:
            raise ValueError("Caller-directed hook reviews require a configured review profile.")
        edits = con.execute("SELECT edits FROM tasks WHERE id=?", (args.task,)).fetchone()["edits"]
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
        if cached and not profile:
            return {"status": "already_reviewed", "revision": revision, "consultation_id": cached["receipt"]}
    state = {"task_id": args.task, "phase": stage, "revision": revision, "goal": args.goal,
             "constraints": ["Use the supplied evidence."], "acceptance": ["Return a checkable next action."],
             "evidence": [args.evidence]}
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
            if not result.returncode and reply.get("disposition") in ("reviewed", "gather_evidence"):
                validate_receipt(reply, args.task, revision, task_dir, kind=args.decision_kind,
                                 critical_model=config.get("critical_model"))
                disposition = reply["disposition"]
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
                                             "budget_reason", "original_attempt_id", "reused") if k in reply},
                    "revision": revision, "disposition": disposition, "advisor_exit": result.returncode}
        budget_exhausted = False
        next_limit = None
        try:
            if result.returncode:
                try:
                    failure = json.loads(result.stdout)
                    budget_exhausted = failure.get("status") == "budget_exhausted"
                    next_limit = failure.get("next_review_limit")
                except (ValueError, AttributeError):
                    pass
                raise ValueError((result.stdout or result.stderr).strip())
            reply = json.loads(result.stdout)
            if not args.preview:
                validate_receipt(reply, args.task, revision)
        except ValueError:
            if stage == "qa" and not next_limit and (not args.preview or budget_exhausted):
                with db() as con:
                    con.execute("UPDATE tasks SET qa_failure_revision=? WHERE id=? AND edits=?",
                                (edits, args.task, edits))
            raise
    finally:
        Path(f.name).unlink(missing_ok=True)
    if args.preview:
        return reply
    receipt = reply["consultation_id"]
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


def validate_receipt(reply, task, revision, task_dir=None, *, kind=None, critical_model=None):
    receipt = reply.get("consultation_id")
    attempts = reply.get("attempts", [])
    if task_dir and reply.get("reused"):
        journal = task_dir / "session.json.attempts.jsonl"
        if journal.is_file():
            with journal.open(encoding="utf-8") as stream:
                attempts = [a for line in stream if line.endswith("\n") and (a := json.loads(line)).get("event") == "finished"
                            and a.get("attempt_id") == reply.get("original_attempt_id")]
    fields = reply.get("advice_fields") or {}
    if kind in CRITICAL and (reply.get("model") != (critical_model or "gpt-6.1-terra") or not (
            re.match(r"^ACCEPT(?:$|[\s:,.—–-])", fields.get("verdict", "")) or fields.get("action"))):
        raise ValueError("The critical decision lacks an affirmative review from the configured model.")
    if not (reply.get("status") == "ok" and receipt and reply.get("advice_fields")
            and reply.get("task_id") == task and reply.get("revision") == revision
            and any(a.get("status") == "ok" and a.get("dispatch_possible")
                    and a.get("consultation_id") == receipt and (not task_dir or
                    a.get("task_id") == task and a.get("revision") == revision and a.get("model") == reply.get("model")
                    and (a.get("routing") or {}).get("decision_kind") == kind)
                    for a in attempts)):
        raise ValueError("No matching successful Spot Advisor receipt.")


def main():
    if sys.argv[1:] == ["hook"]:
        event = ""
        try:
            payload = json.load(sys.stdin)
            event = payload["hook_event_name"]
            output = handle(payload)
        except (OSError, sqlite3.Error, KeyError, ValueError, TypeError) as exc:
            if event in ("PreToolUse", "Stop"):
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
    human = p.add_mutually_exclusive_group()
    human.add_argument("--needs-user", choices=("permission", "information", "decision"))
    human.add_argument("--user-resolved", action="store_true")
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
