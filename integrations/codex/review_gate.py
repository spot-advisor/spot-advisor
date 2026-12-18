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
PROGRESS_IDLE_SECONDS = 90
PROGRESS_SLICE_SECONDS = 5 * 60
# A coarse boot-time signature lets persisted monotonic timestamps be reset safely
# after a host reboot or a wall-clock discontinuity, without using wall time for elapsed durations.
PROGRESS_BOOT_MARKER = int(round(time.time() - time.monotonic(), -1))
# Optional read-only view of the external OffloadRecovery worker state.
# While a dispatched worker is still live it suppresses the ninety-second idle
# notice; it never moves a clock, changes a recorded result, a review or the fast
# path, and it never runs a shell.
OFFLOAD_DIRNAME = "OffloadRecovery"
OFFLOAD_DATABASE = "recovery.sqlite3"
OFFLOAD_ROOT_ENV = "OFFLOAD_RECOVERY_HOME"
OFFLOAD_JOB_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,127}")
OFFLOAD_ASSIGNMENT_SUFFIX = re.compile(r"\S{1,128}")
OFFLOAD_MAX_ROWS = 32
OFFLOAD_MAX_RUNS = 16
OFFLOAD_MAX_TRANSCRIPTS = 64
OFFLOAD_TRANSCRIPT_DEPTH = 4
OFFLOAD_MAX_ENTRIES = 512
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
    con.execute("""CREATE TABLE IF NOT EXISTS qa_notices (
        task TEXT, revision TEXT, PRIMARY KEY(task, revision))""")
    con.execute("CREATE TABLE IF NOT EXISTS task_profiles (task TEXT PRIMARY KEY, profile TEXT NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS task_routes (task TEXT PRIMARY KEY, config TEXT NOT NULL)")
    con.execute("""CREATE TABLE IF NOT EXISTS progress_handoffs (
        task TEXT PRIMARY KEY, session TEXT NOT NULL, cwd TEXT NOT NULL,
        boot_marker INTEGER NOT NULL, started_at REAL NOT NULL, slice_started_at REAL NOT NULL,
        last_evidence_at REAL NOT NULL, last_evidence_hash TEXT, last_evidence TEXT,
        idle_notice_at REAL, slice_notice_at REAL,
        next_slice TEXT, completed INTEGER NOT NULL DEFAULT 0)""")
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
                           timeout=max(0.01, deadline - time.monotonic()), check=True, env=env,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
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


def counsel_qa_snapshot(cwd, manifest):
    if not cwd:
        raise ValueError("QA needs the workspace reported by the host.")
    tree = git_snapshot(cwd)
    if not manifest:
        if not tree:
            raise ValueError("Supply --qa-evidence with a workspace-relative artifact manifest for QA outside Git.")
        return tree, None
    artifacts, observations = manifest_snapshot(cwd, manifest)
    if tree:
        return tree + "-" + artifacts, observations
    root = Path(cwd).resolve()
    if any((directory / ".git").exists() for directory in (root, *root.parents)):
        raise ValueError("The full Git snapshot is unavailable; retry before accepting final QA.")
    return artifacts, observations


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
    options = (r"(?: --preview| --compact-graph| --strict-total-tokens [0-9]+| --review-limit (?:5|10|15)| --decision-kind (?:"
               + "|".join(KINDS) + r")| --needs-user (?:permission|information|decision)| --user-resolved"
               + r"| --(?:criterion|constraint|criteria-file|extension-reason|graph-focus) " + text_arg
               + r"| --remaining-seconds [0-9]+(?:\.[0-9]+)?| --qa-evidence " + text_arg
               + r"| --resume-qa " + KEY + ")*")
    return re.fullmatch(
        rf"(?P<prefix>{python} {script}) (?:(?P<context>context)|review (?P<task>{KEY})"
        rf" (?:plan|qa)(?:(?: {text_arg}){{3}}| --packet-file {text_arg}){options})", command)


def checkpoint_command(command):
    """Recognize a standalone Second Brain checkpoint without invalidating project QA."""
    codex_home = ROOT.parents[1]
    candidates = (
        codex_home / "skills/second-brain/scripts/brain_cli.py",
        codex_home.parent / ".agents/skills/second-brain/scripts/brain_cli.py",
    )
    # Resolve only to reject symlinked lookalikes. The recognized spelling remains
    # the exact configured host path; arbitrary PATH entries are never considered.
    trusted = []
    for brain in candidates:
        try:
            if brain.is_file() and brain.resolve(strict=True) == brain.absolute():
                trusted.extend((str(brain), brain.as_posix()))
        except OSError:
            continue
    if not trusted:
        return None
    script = "(?:" + "|".join(sorted({re.escape(path) for path in trusted})) + ")"
    token = r"(?:[\w.,:/\\-]+|'[^'\u2018\u2019\u201a\u201b\r\n]*')"
    return re.fullmatch(rf"python (?:{script}|'(?:{script[3:-1]})') (?:--json )?"
                        rf"(?:search|show|list|add|update)(?: {token})+", command)


def progress_handoff_enabled(config):
    if not isinstance(config, dict):
        return False
    value = config.get("progress_handoff")
    return value is True or isinstance(value, dict) and value.get("enabled") is True


def ensure_progress(con, task, session, cwd, now, boot_marker):
    con.execute("""INSERT OR IGNORE INTO progress_handoffs
        (task, session, cwd, boot_marker, started_at, slice_started_at, last_evidence_at)
        VALUES (?,?,?,?,?,?,?)""", (task, session, cwd, boot_marker, now, now, now))


def refresh_progress_clock(con, row, now, boot_marker):
    if row["boot_marker"] != boot_marker or any(
            now < row[field] for field in ("started_at", "slice_started_at", "last_evidence_at")):
        con.execute("""UPDATE progress_handoffs SET boot_marker=?, started_at=?, slice_started_at=?,
            last_evidence_at=?, idle_notice_at=NULL, slice_notice_at=NULL WHERE task=?""",
            (boot_marker, now, now, now, row["task"]))
        return con.execute("SELECT * FROM progress_handoffs WHERE task=?", (row["task"],)).fetchone()
    return row


def progress_context(task):
    command = f"python '{SCRIPT.as_posix()}' progress {task} --verified --evidence 'RESULT'"
    return ("Bounded progress handoff is enabled: after 90 seconds without a distinct verified result, "
            "the next safe hook asks you to forward the unresolved decision and evidence to Advisor before retrying, "
            "while continuing independent authorized work. The five-minute slice clock is separate. "
            f"Record verified progress with {command}; append --new-slice --next-slice 'NEXT OBJECTIVE' "
            "to record a completed slice and start another, or --complete to close the task. "
            "Generic progress resets only the 90-second clock. Hooks do not poll or interrupt running calls; "
            "Stop notices are advisory.")


def progress_notice(con, task, now, boot_marker):
    row = con.execute("SELECT * FROM progress_handoffs WHERE task=?", (task,)).fetchone()
    if not row or row["completed"]:
        return None
    row = refresh_progress_clock(con, row, now, boot_marker)
    idle_due = now - row["last_evidence_at"] >= PROGRESS_IDLE_SECONDS
    slice_due = now - row["slice_started_at"] >= PROGRESS_SLICE_SECONDS
    # A dispatched Offload worker already holds this assignment. While it is live the
    # idle notice is suppressed and its one-shot timestamp stays free, so the normal
    # warning still fires once the worker goes stale.
    live = offload_progress_detail(task, row["cwd"]) if idle_due and row["idle_notice_at"] is None else None
    if slice_due and row["slice_notice_at"] is None:
        con.execute("UPDATE progress_handoffs SET slice_notice_at=? WHERE task=?", (now, task))
        # A slice handoff subsumes an idle handoff due at the same boundary.
        if idle_due and row["idle_notice_at"] is None and not live:
            con.execute("UPDATE progress_handoffs SET idle_notice_at=? WHERE task=?", (now, task))
        detail = (f" The last recorded result was: {row['last_evidence']}"
                  if row["last_evidence"] else " No verified result has been recorded in this slice.")
        next_step = f" The recorded next objective is: {row['next_slice']}" if row["next_slice"] else ""
        return ("Spot Advisor progress handoff: this five-minute work slice has reached its safe-boundary limit. "
                "Record the checked result. If work remains, choose a smaller in-scope check and continue it now. You can open the next slice yourself. Keep any running test on its current handle."
                + detail + next_step + " The hook does not interrupt an in-flight call.")
    if idle_due and row["idle_notice_at"] is None:
        if live:
            return None
        con.execute("UPDATE progress_handoffs SET idle_notice_at=? WHERE task=?", (now, task))
        detail = (f" Last verified result: {row['last_evidence']}"
                  if row["last_evidence"] else " No verified result has been recorded yet.")
        return ("Spot Advisor progress handoff: no distinct verified evidence has been recorded for 90 seconds. "
                "Forward the unresolved decision and observed evidence to Advisor for judgment before another retry; "
                "continue independent authorized work while it responds. State what is known and the precise blocker."
                + detail + " The hook does not interrupt an in-flight call.")
    return None


def offload_root():
    """Locate the external OffloadRecovery root from the environment alone."""
    override = os.environ.get(OFFLOAD_ROOT_ENV, "").strip()
    if override:
        return Path(override)
    base = os.environ.get("LOCALAPPDATA", "").strip() or os.environ.get("XDG_DATA_HOME", "").strip()
    if base:
        return Path(base) / OFFLOAD_DIRNAME
    return Path.home() / ".local" / "share" / OFFLOAD_DIRNAME


def canonical_path(value):
    """Canonical comparison form for a workspace or a recorded project path."""
    if not isinstance(value, str) or not value.strip():
        return ""
    try:
        return os.path.normcase(os.path.realpath(os.path.abspath(value)))
    except (OSError, ValueError):
        return ""


def offload_number(value):
    """Read a numeric column as a float, or None when the column is unusable."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None


def offload_cancelled(value):
    """A cancelled job is never live work."""
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    return str(value).strip().lower() not in ("", "0", "false", "no", "null", "none")


def offload_rows(database, prefix):
    """Read the bounded job rows of one assignment prefix from the recovery database."""
    try:
        base = database.absolute().as_uri()
    except (OSError, ValueError):
        return []
    upper = prefix[:-1] + chr(ord(prefix[-1]) + 1)
    for query in ("?mode=ro", "?mode=ro&readonly_shm=1"):
        con = None
        try:
            con = sqlite3.connect(base + query, uri=True, timeout=1.0)
            con.row_factory = sqlite3.Row
            rows = con.execute(
                "SELECT job_id, assignment_id, project, state, reason, deadline, cancelled, updated "
                "FROM jobs WHERE assignment_id >= ? AND assignment_id < ? LIMIT ?",
                (prefix, upper, OFFLOAD_MAX_ROWS)).fetchall()
            con.close()
            return rows
        except sqlite3.Error:
            if con is not None:
                con.close()
            continue
    return []


def offload_jobs(root, task, project, now):
    """Read the dispatched jobs of one task from the external recovery database."""
    if not re.fullmatch(KEY, task) or not project:
        return []
    database = root / OFFLOAD_DATABASE
    try:
        # A link is never followed: only the real local database is read.
        if database.is_symlink() or not database.is_file():
            return []
    except OSError:
        return []
    matches = []
    for row in offload_rows(database, task + "-"):
        assignment = str(row["assignment_id"] or "")
        if not re.fullmatch(re.escape(task) + "-" + OFFLOAD_ASSIGNMENT_SUFFIX.pattern, assignment):
            continue
        if canonical_path(row["project"]) != project:
            continue
        if str(row["state"] or "").strip() != "authorized":
            continue
        if str(row["reason"] or "").strip() != "dispatched":
            continue
        if offload_cancelled(row["cancelled"]):
            continue
        deadline = offload_number(row["deadline"])
        if deadline is not None and deadline <= now:
            continue
        job_id = str(row["job_id"] or "")
        if not OFFLOAD_JOB_ID.fullmatch(job_id):
            continue
        matches.append((job_id, assignment, offload_number(row["updated"])))
    return matches


def offload_long_path(path):
    """Windows refuses paths past MAX_PATH unless they carry the extended prefix."""
    text = os.fspath(path)
    if os.name != "nt" or text.startswith("\\\\"):
        return text
    return "\\\\?\\" + os.path.abspath(text)


def offload_linked(entry):
    """Report whether an entry is a link or a junction that must never be followed."""
    try:
        if entry.is_symlink():
            return True
        is_junction = getattr(entry, "is_junction", None)
        if is_junction is not None and is_junction():
            return True
    except OSError:
        return True
    return False


def offload_entries(directory, limit=OFFLOAD_MAX_ENTRIES):
    """List the bounded entries of a directory without following links."""
    found = []
    try:
        with os.scandir(offload_long_path(directory)) as entries:
            for entry in entries:
                # The scan is capped before the sort, so a huge folder cannot stall the gate.
                if len(found) >= limit:
                    break
                found.append(entry)
    except OSError:
        return []
    return sorted(found, key=lambda entry: entry.name)


def offload_jsonl(directory, depth, limit):
    """Collect bounded JSONL files below a directory without following links."""
    found = []
    if depth < 0 or limit <= 0:
        return found
    for entry in offload_entries(directory):
        if len(found) >= limit:
            break
        try:
            # A symlink or a junction points elsewhere, so it is never the worker's own folder.
            if offload_linked(entry):
                continue
            if entry.is_dir():
                found.extend(offload_jsonl(entry.path, depth - 1, limit - len(found)))
            elif entry.is_file() and os.path.splitext(entry.name)[1] == ".jsonl":
                found.append(entry.path)
        except OSError:
            continue
    return found


def offload_codex_sessions(profile):
    """Return the Codex session folders of one profile, with and without the leading dot."""
    return [os.path.join(profile, "codex", "sessions"),
            os.path.join(profile, ".codex", "sessions")]


def offload_transcripts(root, job_id):
    """List the bounded worker transcripts of one job, for Claude and Codex runs."""
    base = offload_long_path(root / "jobs" / job_id)
    if os.path.islink(base) or not os.path.isdir(base):
        return []
    found = []
    runs = os.path.join(base, "scratch", "runs")
    for run in [entry for entry in offload_entries(runs)
                if entry.is_dir() and not offload_linked(entry)][:OFFLOAD_MAX_RUNS]:
        profile = os.path.join(run.path, "profile")
        found.extend(offload_jsonl(os.path.join(profile, "claude", "projects"), OFFLOAD_TRANSCRIPT_DEPTH,
                                   OFFLOAD_MAX_TRANSCRIPTS - len(found)))
        for sessions in offload_codex_sessions(profile):
            found.extend(offload_jsonl(sessions, OFFLOAD_TRANSCRIPT_DEPTH,
                                       OFFLOAD_MAX_TRANSCRIPTS - len(found)))
    for sessions in offload_codex_sessions(os.path.join(base, "profile")):
        found.extend(offload_jsonl(sessions, OFFLOAD_TRANSCRIPT_DEPTH,
                                   OFFLOAD_MAX_TRANSCRIPTS - len(found)))
    return found[:OFFLOAD_MAX_TRANSCRIPTS]


def offload_activity(root, job_id, updated, now):
    """Return the age in seconds of the freshest worker activity, or None."""
    newest = updated
    for path in offload_transcripts(root, job_id):
        try:
            mtime = os.stat(offload_long_path(path)).st_mtime
        except OSError:
            continue
        if newest is None or mtime > newest:
            newest = mtime
    if newest is None:
        return None
    return now - newest


def offload_progress_detail(task, cwd, now=None):
    """Describe live Offload worker activity for the current task, read-only."""
    try:
        now = time.time() if now is None else now
        root = offload_root()
        project = canonical_path(cwd)
        if not project:
            return None
        best = None
        for job_id, assignment, updated in offload_jobs(root, task, project, now):
            age = offload_activity(root, job_id, updated, now)
            if age is None or age > PROGRESS_IDLE_SECONDS:
                continue
            if best is None or age < best[0]:
                best = (age, job_id, assignment)
        if best is None:
            return None
    except Exception:
        # An unreadable external state only removes the annotation, never the notice.
        return None
    age, job_id, assignment = best
    return (f"Live Offload worker progress: job {job_id} (assignment {assignment}) was authorized and dispatched "
            f"for this project and was active {int(max(0.0, age))} seconds ago. The delegated worker is still "
            "running; wait for its result instead of repeating the assignment.")


def record_progress(task, evidence, verified, new_slice=False, next_slice=None, complete=False,
                    now=None, boot_marker=None):
    if not re.fullmatch(KEY, task):
        raise ValueError("Supply a valid gate ID.")
    if not verified:
        raise ValueError("Progress must be marked --verified and describe an observed, completed result.")
    evidence = evidence.strip() if isinstance(evidence, str) else ""
    if not 12 <= len(evidence) <= 1000 or any(ord(char) < 32 for char in evidence):
        raise ValueError("Verified evidence must contain 12 to 1000 characters.")
    next_slice = next_slice.strip() if isinstance(next_slice, str) else ""
    if new_slice and (not 8 <= len(next_slice) <= 300 or any(ord(char) < 32 for char in next_slice)):
        raise ValueError("--new-slice needs a concrete --next-slice objective (8 to 300 characters).")
    if not new_slice and next_slice:
        raise ValueError("--next-slice is valid only with --new-slice.")
    if new_slice and complete:
        raise ValueError("Choose --new-slice or --complete, not both.")
    now = time.monotonic() if now is None else now
    boot_marker = PROGRESS_BOOT_MARKER if boot_marker is None else boot_marker
    digest_value = digest(evidence)
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        if not progress_handoff_enabled(settings()):
            raise ValueError("Progress handoff is not enabled in settings.json.")
        row = con.execute("SELECT * FROM progress_handoffs WHERE task=?", (task,)).fetchone()
        if not row:
            raise ValueError("Request the current Codex hook context before recording progress.")
        row = refresh_progress_clock(con, row, now, boot_marker)
        if row["completed"]:
            raise ValueError("This progress task is complete; start a new Codex turn for new work.")
        if new_slice:
            if row["last_evidence_hash"] == digest_value and row["next_slice"] == next_slice:
                return {"status": "duplicate", "task": task,
                        "slice_seconds": PROGRESS_SLICE_SECONDS}
            con.execute("""UPDATE progress_handoffs SET slice_started_at=?, last_evidence_at=?,
                last_evidence_hash=?, last_evidence=?, idle_notice_at=NULL, slice_notice_at=NULL,
                next_slice=?, completed=0, boot_marker=? WHERE task=?""",
                (now, now, digest_value, evidence, next_slice, boot_marker, task))
            return {"status": "new_slice", "task": task,
                    "slice_seconds": PROGRESS_SLICE_SECONDS, "idle_seconds": PROGRESS_IDLE_SECONDS}
        if complete:
            con.execute("""UPDATE progress_handoffs SET last_evidence_at=?, last_evidence_hash=?,
                last_evidence=?, completed=1, boot_marker=? WHERE task=?""",
                (now, digest_value, evidence, boot_marker, task))
            return {"status": "complete", "task": task}
        if row["last_evidence_hash"] == digest_value:
            return {"status": "duplicate", "task": task,
                    "idle_seconds": PROGRESS_IDLE_SECONDS}
        con.execute("""UPDATE progress_handoffs SET last_evidence_at=?, last_evidence_hash=?,
            last_evidence=?, idle_notice_at=NULL, boot_marker=? WHERE task=?""",
            (now, digest_value, evidence, boot_marker, task))
        return {"status": "progress_recorded", "task": task,
                "idle_seconds": PROGRESS_IDLE_SECONDS, "slice_seconds": PROGRESS_SLICE_SECONDS}


def progress_command(command):
    """Recognize a literal progress command so the hook leaves its own receipt alone."""
    script = re.escape(str(SCRIPT))
    script_posix = re.escape(SCRIPT.as_posix())
    text_arg = r"(?:'[^'\u2018\u2019\u201a\u201b\r\n]+'|\"[^\"$%`!\\\u201c\u201d\u201e\u201f\r\n]+\")"
    return re.fullmatch(
        rf"python(?:\.exe)? (?:'{script}'|'{script_posix}'|\"{script}\"|\"{script_posix}\") "
        rf"progress (?P<task>{KEY}) --verified --evidence {text_arg}"
        rf"(?: --new-slice --next-slice {text_arg}| --complete)?", command)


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
                return None
            followup = con.execute("SELECT spent FROM qa_followups WHERE task=? AND scope=? "
                                   "AND generation=? AND packet=?", (task, *key)).fetchone()
            if followup:
                if followup["spent"]:
                    return None
                con.execute("UPDATE qa_followups SET spent=1 WHERE task=?", (task,))
                return ("Spot Advisor final QA has unresolved feedback. "
                        "Review the latest findings and record any remaining verification.")
            failed = con.execute("SELECT 1 FROM qa_failures WHERE scope=? AND generation=? AND packet=?",
                                 key).fetchone() is not None
    else:
        if turn["baseline"] is None:
            return None
        snapshot = ordinary_snapshot(turn["cwd"], row["edits"])
        if snapshot == turn["baseline"]:
            return None
    packet = scope["packet"] if scope and snapshot == scope["snapshot"] else None
    revision = digest([turn["scope"], snapshot, packet])
    first = con.execute("INSERT OR IGNORE INTO qa_notices VALUES (?,?)", (task, revision)).rowcount
    if not first:
        return None
    if continued or failed:
        return "Spot Advisor final QA is incomplete for this revision."
    reason = ("Spot Advisor final QA review is pending. Supply the actual changes, verification results "
              "and remaining question. Preview with --preview, then repeat without it. "
              "This is a reminder for the current revision. "
              + example(task, "qa"))
    if scope and scope["manifest"]:
        reason = reason.rstrip() + " --resume-qa " + scope["id"]
    return reason


def handle(data, now=None, boot_marker=None):
    event = data["hook_event_name"]
    if event not in ("PreToolUse", "Stop", "UserPromptSubmit"):
        return None
    now = time.monotonic() if now is None else now
    boot_marker = PROGRESS_BOOT_MARKER if boot_marker is None else boot_marker
    identity = [data.get("session_id"), data.get("turn_id")]
    continued = data.get("stop_hook_active") is True
    if not all(isinstance(x, str) and x for x in identity):
        return None if continued else "Spot Advisor cannot check reviews without Codex session and turn IDs."
    task = hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:32]
    shell = data.get("tool_name", "").lower() in ("bash", "shell", "shell_command", "exec_command", "powershell")
    command = shell_text(data) if shell else ""
    safe_read = shell and (READ.fullmatch(command) or checkpoint_command(command))
    if safe_read:
        try:
            config = settings()
            progress_enabled = progress_handoff_enabled(config)
        except (OSError, ValueError, TypeError, AttributeError):
            return None
        if not progress_enabled:
            return None
    if shell and checkpoint_command(command):
        return None
    gate = gate_command(command) if shell else None
    if gate and gate["task"]:
        if gate["task"] == task:
            return None
        return (f"Stale Spot Advisor gate ID. Current gate ID: {task}. "
                "Use the current ID for reviews of this turn.")
    progress = progress_command(command) if shell else None
    if progress:
        if progress["task"] == task:
            return None
        return (f"Stale Spot Advisor gate ID. Current gate ID: {task}. "
                "Use the current ID for progress records in this turn.")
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
        bounded_progress = progress_handoff_enabled(config)
        if bounded_progress:
            ensure_progress(con, task, identity[0], cwd, now, boot_marker)
        if event == "UserPromptSubmit":
            context = None
            if profile and config.get("routing") == "counsel":
                bridge = SCRIPT.with_name("async_review.py").as_posix()
                context = ("Use Spot Advisor before committing to a material diagnosis, design or plan, and again "
                       "before reporting important work complete. Skip routine verified requests. "
                       "For substantial ordinary work, ask for a split first: "
                       f"python '{bridge}' split {task} --goal 'OUTCOME AND CONSTRAINTS' "
                       "--evidence 'FACTS'. Continue independent checks, then read status REVIEW_ID. "
                       "Use the first checked slice and integrated test to guide dispatch. "
                       "For substantial independent subtasks, use native subagents first when available. "
                       "Use gpt-6-luna for workers. Choose reasoning_effort=high for bounded work by default, "
                       "or max per subtask for conflicting cross-component requirements or competing explanations "
                       "left after a cheap check. Honor explicit user effort choices. "
                       "On Codex Desktop set fork_turns=none and pass each worker its scope and check. Run workers in the background with quiet, noninteractive commands. Workers can "
                       "ask Advisor directly using their own task and session and return evidence and the receipt. "
                       "If native delegation is unavailable, offload is optional. Bring the actual "
                       "problem, user criteria, facts and unknowns. Ask for a lean, a route, or critical feedback; "
                       "use its answer and decision graph. Choose the lowest-cost check likely to change the decision. "
                       "On repeated failure, name the failed assumption, search and open relevant sources when "
                       "outside facts matter, then ask Advisor which route to keep or drop before repeating "
                       "an unchanged attempt. Before building, look for a working upstream solution, reuse the "
                       "smallest fitting piece and test it locally. Preserve the original acceptance criteria. "
                       "For a release or high-impact irreversible choice use "
                       "--decision-kind release or high_impact_irreversible on the first review. For a bounded "
                       "diagnostic use --decision-kind single_check. Write a UTF-8 JSON packet in your temporary "
                       "directory with strings goal, evidence and question, and optional string arrays acceptance "
                       "and constraints. This preserves quotes and multiline user text. Invoke "
                       f"python '{SCRIPT.as_posix()}' review {task} plan --packet-file 'ABSOLUTE_PACKET_PATH' "
                       "with the appropriate --decision-kind. Repeat with qa and updated evidence for delivery. "
                       "Answer material clarification locally. "
                       "For final QA, preview the revision and pass --criteria-file with checked evidence. "
                       "For a consequential task carry its critical kind into QA. Keep the original question on a "
                       "clarification and supply the new observations as evidence. Use the answer and any valid graph. "
                       "Never request a rewrite for formatting alone. "
                       "A reasoned no-go can settle the recommendation while the action remains held. "
                       "Full acceptance needs ACCEPT. For ordinary work, finish with the returned verification scope when the 20/80 budget stops. For a substantive gap or REWORK, "
                       "send only the new evidence that could change the decision.")
            if bounded_progress:
                handoff = progress_context(task)
                context = (context + " " + handoff) if context else handoff
            return context
        if event == "PreToolUse" and safe_read:
            return progress_notice(con, task, now, boot_marker) if bounded_progress else None
        row = con.execute("SELECT * FROM tasks WHERE id=?", (task,)).fetchone()
        if not profile:
            # Older adapters didn't store a starting snapshot for in-flight edits.
            baseline = "calls:0" if row["edits"] else None
            con.execute("INSERT OR IGNORE INTO qa_turns(task, session, cwd, baseline) VALUES (?,?,?,?)",
                        (task, identity[0], cwd, baseline))
            turn = con.execute("SELECT * FROM qa_turns WHERE task=?", (task,)).fetchone()
        if event == "PreToolUse":
            handoff = progress_notice(con, task, now, boot_marker) if bounded_progress else None
            if gate and gate["context"]:
                return "\n\n".join(part for part in (f"Current gate ID: {task}.", handoff) if part)
            if not profile and turn["baseline"] is None:
                con.execute("UPDATE qa_turns SET baseline=? WHERE task=?",
                            (ordinary_snapshot(turn["cwd"], row["edits"]), task))
            con.execute("UPDATE tasks SET edits=edits+1 WHERE id=?", (task,))
            if profile:
                return "\n\n".join(part for part in (critical_notice(con, task), handoff) if part) or None
            if not row["plan"] and turn["baseline"] is None and row["edits"] == 0:
                handoff = "\n\n".join(part for part in
                                        ("Spot Advisor plan review is pending. " + example(task, "plan"), handoff)
                                        if part)
            return handoff
        handoff = (progress_notice(con, task, now, boot_marker)
                   if bounded_progress and not continued else None)
        if profile:
            review = critical_notice(con, task)
        else:
            review = legacy_stop(con, task, row, turn, continued)
        return "\n\n".join(part for part in (review, handoff) if part) or None


def hook_response(payload, now=None, boot_marker=None):
    try:
        message = handle(payload, now=now, boot_marker=boot_marker)
        event = payload["hook_event_name"]
        if message and event in ("PreToolUse", "UserPromptSubmit"):
            return {"hookSpecificOutput": {
                "hookEventName": event, "additionalContext": message}}
        return {"systemMessage": message} if message else {}
    except Exception:
        # A review or input failure must leave authorization with the host.
        return {"systemMessage": "Spot Advisor could not check local review state."}


def critical_notice(con, task):
    row = con.execute("SELECT decision FROM critical_reviews AS pending WHERE task=? "
                      "AND (approved=0 OR needs_user IS NOT NULL) AND NOT EXISTS "
                      "(SELECT 1 FROM critical_reviews AS shown WHERE shown.task=pending.task "
                      "AND shown.decision=pending.decision AND shown.notified=1) ORDER BY rowid LIMIT 1",
                      (task,)).fetchone()
    if row:
        con.execute("UPDATE critical_reviews SET notified=1 WHERE task=? AND decision=?", (task, row["decision"]))
        return "Spot Advisor critical review is pending."
    return None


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
        route = con.execute("SELECT config FROM task_routes WHERE task=?", (args.task,)).fetchone()
        graph_qa = bool(route and json.loads(route["config"]).get("routing") == "counsel" and args.stage == "qa")
        if (args.qa_evidence and not (legacy_qa or graph_qa)) or (args.resume_qa and not legacy_qa):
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
    fingerprint = digest([args.goal, args.evidence, args.question])
    advisor_task = spec["id"] if spec else args.task
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        if counsel:
            # A high-impact task retains its trusted classification through final QA,
            # even when the executor paraphrases the goal or omits the label there.
            latest = con.execute("SELECT config FROM task_routes WHERE task=?", (args.task,)).fetchone()
            route_state = json.loads(latest["config"]) if latest else {}
            if stage == "qa" and args.decision_kind not in CRITICAL and route_state.get("critical_kind") in CRITICAL:
                args.decision_kind = route_state["critical_kind"]
            elif args.decision_kind == "ordinary":
                args.decision_kind = "acceptance" if stage == "qa" else "planning"
            if latest and args.decision_kind in CRITICAL and not args.preview:
                route_state["critical_kind"] = args.decision_kind
                con.execute("UPDATE task_routes SET config=? WHERE task=?", (json.dumps(route_state), args.task))
        critical = args.decision_kind in CRITICAL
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
            snapshot, observations = counsel_qa_snapshot(workspace, args.qa_evidence)
            if observations:
                state["evidence"].append("Declared artifact and verification: " + observations)
            # Local file operations used to record a check can increment the hook edit counter.
            # Only the inspected workspace snapshot identifies the v3 QA revision.
            revision = state["revision"] = "qa-" + snapshot
        if args.graph_focus:
            receipt, separator, indices = args.graph_focus.partition(":")
            if not separator or not re.fullmatch(r"[0-9a-f]{32}", receipt) or not re.fullmatch(r"[0-7](,[0-7])*", indices):
                raise ValueError("--graph-focus takes RECEIPT:INDEX[,INDEX].")
            state["graph_focus"] = {"receipt": receipt, "nodes": [int(i) for i in indices.split(",")]}
        if args.criteria_file:
            manifest = Path(args.criteria_file).resolve()
            manifest_bytes = manifest.read_bytes()
            contract = json.loads(manifest_bytes.decode("utf-8-sig"))
            if (not isinstance(contract, dict) or not isinstance(contract.get("criteria"), dict)
                    or not all(isinstance(r, dict) and isinstance(r.get("text"), str) for r in contract["criteria"].values())
                    or not isinstance(contract.get("evidence_sources", {}), dict)):
                raise ValueError("Supply criteria and evidence_sources as JSON objects.")
            state["criteria"] = contract["criteria"]
            if not args.criterion:
                state["acceptance"] = [r["text"] for r in state["criteria"].values()]
            state["evidence_sources"] = contract.get("evidence_sources", {})
            for record in state["evidence_sources"].values():
                if not isinstance(record, dict):
                    raise ValueError("Each evidence source must be a record.")
                for key in ("path", "artifact_path"):
                    if key in record:
                        if not isinstance(record[key], str) or not record[key]:
                            raise ValueError("Evidence paths must be nonempty strings.")
                        record[key] = str((manifest.parent / record[key]).resolve())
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
        if args.extension_reason:
            cmd.extend(["--extension-reason", args.extension_reason])
        if args.compact_graph:
            cmd.append("--compact-graph")
        if args.strict_total_tokens is not None:
            cmd.extend(["--strict-total-tokens", str(args.strict_total_tokens)])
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
                                capture_output=True, text=True, encoding="utf-8",
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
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
            if counsel and stage == "qa":
                current, _ = counsel_qa_snapshot(workspace, args.qa_evidence)
                if current != snapshot:
                    return {"status": "stale", "disposition": "hold_critical" if critical else "rework", "revision": revision}
            if counsel and args.criteria_file and manifest.read_bytes() != manifest_bytes:
                return {"status": "stale", "disposition": "hold_critical" if critical else "rework", "revision": revision}
            if counsel and reply.get("status") in ("local_review", "verification_stopped"):
                return {**reply, "revision": revision, "advisor_exit": result.returncode}
            if not result.returncode and reply.get("disposition") in ("reviewed", "gather_evidence", "rework"):
                validate_receipt(reply, args.task, revision, task_dir, kind=args.decision_kind,
                                 critical_model=("gpt-6.3-astra" if counsel else config.get("critical_model")),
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
                                             "budget_reason", "error", "verification", "contract", "task_round", "task_limit",
                                             "live_requests", "original_attempt_id", "reused", "routing", "critical_disposition",
                                             "usage_normalized", "incremental_usage", "cumulative_tokens", "known_cumulative_tokens",
                                             "unknown_usage_rounds", "strict_total_tokens", "stop_after_tokens") if k in reply},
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
        expected_model = "gpt-6.2-sol" if expected_effort == "medium" else "gpt-6.3-astra"
        if reply.get("model") != expected_model or reply.get("contract") != "grounded-2":
            raise ValueError("Missing validated v3 contract or incorrect advisor model.")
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
        try:
            output = hook_response(json.load(sys.stdin))
        except Exception:
            output = {"systemMessage": "Spot Advisor could not check local review state."}
        print(json.dumps(output))
        return 0
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    context = subs.add_parser("context", help="Ask the Codex PreToolUse hook for the active gate ID.")
    context.add_argument("--task", help=argparse.SUPPRESS)
    progress = subs.add_parser("progress", help="Record a verified result for the opt-in bounded progress handoff.")
    progress.add_argument("task")
    progress.add_argument("--verified", action="store_true", required=True,
                          help="Confirm the evidence describes an observed, completed result.")
    progress.add_argument("--evidence", required=True, help="Short, distinct description of the verified result.")
    progress_action = progress.add_mutually_exclusive_group()
    progress_action.add_argument("--new-slice", action="store_true",
                                 help="Record this slice's result and start a new five-minute slice.")
    progress_action.add_argument("--complete", action="store_true",
                                 help="Close this progress task after its verified result.")
    progress.add_argument("--next-slice", help="Concrete next objective; required with --new-slice.")
    reconcile = subs.add_parser("reconcile", help="Reconcile a task attempt locally using trusted gateway accounting.")
    reconcile.add_argument("task")
    reconcile.add_argument("--reconcile-attempt", required=True)
    p = subs.add_parser("review")
    p.add_argument("task")
    p.add_argument("stage", choices=STAGES)
    for name in ("goal", "evidence", "question"):
        p.add_argument(name, nargs="?")
    p.add_argument("--packet-file", type=Path, help="UTF-8 JSON with goal, evidence, question and optional criteria.")
    p.add_argument("--preview", action="store_true")
    p.add_argument("--review-limit", type=int, choices=(5, 10, 15))
    p.add_argument("--remaining-seconds", type=float)
    p.add_argument("--decision-kind", choices=KINDS, default="ordinary")
    p.add_argument("--graph-focus", help="Prior receipt and connected node indices, RECEIPT:0,1.")
    p.add_argument("--criteria-file", help="JSON criterion bindings and revision-bound evidence source records.")
    p.add_argument("--extension-reason")
    p.add_argument("--strict-total-tokens", type=int)
    p.add_argument("--compact-graph", action="store_true")
    p.add_argument("--criterion", action="append", default=[], help="User acceptance criterion; repeat as needed.")
    p.add_argument("--constraint", action="append", default=[], help="User constraint or priority; repeat as needed.")
    human = p.add_mutually_exclusive_group()
    human.add_argument("--needs-user", choices=("permission", "information", "decision"))
    human.add_argument("--user-resolved", action="store_true")
    evidence = p.add_mutually_exclusive_group()
    evidence.add_argument("--qa-evidence")
    evidence.add_argument("--resume-qa")
    args = parser.parse_args()
    if args.command == "reconcile":
        if not re.fullmatch(KEY, args.task) or not re.fullmatch(KEY, args.reconcile_attempt):
            parser.error("Supply valid gate and attempt IDs.")
        with db() as con:
            saved = con.execute("SELECT config FROM task_routes WHERE task=?", (args.task,)).fetchone()
        if not saved or json.loads(saved["config"]).get("routing") != "counsel":
            parser.error("Reconciliation requires an existing counsel task.")
        advisor = json.loads(saved["config"])["advisor"]
        session = ROOT / "sessions" / args.task / "session.json"
        return subprocess.run([sys.executable, advisor, "--session-file", str(session),
                               "--reconcile-attempt", args.reconcile_attempt],
                              stdin=subprocess.DEVNULL, stdout=sys.stdout, stderr=sys.stderr,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode
    if args.command == "progress":
        if not re.fullmatch(KEY, args.task):
            parser.error("Supply a valid gate ID.")
        if args.new_slice != bool(args.next_slice):
            parser.error("--new-slice and --next-slice must be used together.")
        try:
            result = record_progress(args.task, args.evidence, args.verified, args.new_slice,
                                     args.next_slice, args.complete)
        except (ValueError, OSError, sqlite3.Error) as exc:
            parser.error(str(exc))
        print(json.dumps(result))
        return 0
    if args.command == "context":
        if args.task and re.fullmatch(KEY, args.task):
            print("Current gate ID: " + args.task)
            return 0
        if settings().get("review_profile"):
            print(json.dumps({"status": "hook_context_unavailable", "disposition": "continue_locally",
                              "critical_disposition": "hold_critical", "notify_user": False}))
            return 1
        parser.exit(1, "Look for the current gate ID in Codex hook context. If it is missing, check hook trust.\n")
    try:
        names = ("goal", "evidence", "question")
        if args.packet_file:
            if any(getattr(args, name) is not None for name in names):
                raise ValueError("Choose either a packet file or positional review text.")
            packet = json.loads(read_bounded(args.packet_file, 64 * 1024).decode("utf-8-sig"))
            if not isinstance(packet, dict):
                raise ValueError("Review packet must be a JSON object.")
            for name in names:
                setattr(args, name, packet.get(name))
            for field, values in (("acceptance", args.criterion), ("constraints", args.constraint)):
                items = packet.get(field, [])
                if not isinstance(items, list) or not all(isinstance(i, str) and i.strip() for i in items):
                    raise ValueError(f"{field} must contain nonempty strings.")
                values.extend(items)
        if not all(isinstance(getattr(args, name), str) and getattr(args, name).strip() for name in names):
            raise ValueError("Supply the actual goal, evidence and question.")
        print(json.dumps(review(args), ensure_ascii=True))
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f"{exc}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
