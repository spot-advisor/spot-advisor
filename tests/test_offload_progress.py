"""Exercise the optional read-only live Offload view of the ninety-second idle notice."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

import pytest


ADAPTER = Path(__file__).resolve().parents[1] / "integrations/codex"
LIVE = "Live Offload worker progress"


def _runtime(tmp_path, monkeypatch):
    """Load the adapter against a temporary hook root and a temporary OffloadRecovery home."""
    root = tmp_path / "progress-hooks"
    root.mkdir()
    (root / "settings.json").write_text(json.dumps({"progress_handoff": {"enabled": True}}), encoding="utf-8")
    spec = importlib.util.spec_from_file_location("review_gate_offload_fixture", ADAPTER / "review_gate.py")
    runtime = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runtime)
    runtime.ROOT = root
    runtime.SCRIPT = ADAPTER / "review_gate.py"
    offload = tmp_path / "OffloadRecovery"
    offload.mkdir()
    monkeypatch.setenv("OFFLOAD_RECOVERY_HOME", str(offload))
    return runtime, offload


def _database(offload):
    con = sqlite3.connect(offload / "recovery.sqlite3")
    con.execute("""CREATE TABLE jobs (job_id TEXT PRIMARY KEY, assignment_id TEXT, project TEXT,
        state TEXT, reason TEXT, deadline REAL, cancelled INTEGER, updated REAL)""")
    con.commit()
    con.close()


def _job(offload, task, project, job_id="job-one", suffix="worker", **overrides):
    row = {"job_id": job_id, "assignment_id": f"{task}-{suffix}", "project": str(project),
           "state": "authorized", "reason": "dispatched", "deadline": time.time() + 600,
           "cancelled": 0, "updated": time.time()}
    row.update(overrides)
    with sqlite3.connect(offload / "recovery.sqlite3") as con:
        con.execute("INSERT INTO jobs (job_id, assignment_id, project, state, reason, deadline, "
                    "cancelled, updated) VALUES (:job_id, :assignment_id, :project, :state, :reason, "
                    ":deadline, :cancelled, :updated)", row)
    return row


def _age(offload, job_id, seconds=300):
    """Age a job row so its worker no longer counts as live."""
    with sqlite3.connect(offload / "recovery.sqlite3") as con:
        con.execute("UPDATE jobs SET updated=? WHERE job_id=?", (time.time() - seconds, job_id))


def _extended(path):
    """Windows refuses paths past MAX_PATH unless they carry the extended prefix."""
    text = str(path)
    if os.name == "nt" and not text.startswith("\\\\"):
        return "\\\\?\\" + os.path.abspath(text)
    return text


def _write(path, text='{"type":"assistant"}\n'):
    """Write a transcript through a path form the host can open."""
    target = _extended(path)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8") as stream:
        stream.write(text)
    return target


def _transcript(offload, job_id, name="session.jsonl", fresh=True, relative=None):
    """Create a direct worker transcript and return its path."""
    base = offload / "jobs" / job_id / "scratch" / "runs" / "task-worker" / "profile" / "claude" / "projects"
    path = (offload / relative) if relative else base / "C--project" / name
    _write(path)
    if not fresh:
        stamp = time.time() - 600
        os.utime(_extended(path), (stamp, stamp))
    return path


def _task(session="session", turn="one"):
    return hashlib.sha256(json.dumps([session, turn]).encode()).hexdigest()[:32]


def _event(runtime, kind, now, cwd, turn="one", session="session", command=""):
    payload = dict(hook_event_name=kind, session_id=session, turn_id=turn, tool_name="Bash",
                   tool_input={"command": command}, stop_hook_active=False, cwd=str(cwd))
    return runtime.hook_response(payload, now=now, boot_marker=7)


def _context(response):
    return response.get("hookSpecificOutput", {}).get("additionalContext", "")


def _idle_notice_at(runtime, task):
    """Read the one-shot idle notice timestamp of one task."""
    with runtime.db() as con:
        row = con.execute("SELECT idle_notice_at FROM progress_handoffs WHERE task=?", (task,)).fetchone()
    return row["idle_notice_at"] if row else None


def test_live_worker_activity_suppresses_the_idle_notice(tmp_path, monkeypatch):
    runtime, offload = _runtime(tmp_path, monkeypatch)
    _database(offload)
    project = tmp_path / "project"
    project.mkdir()
    task = _task()
    _job(offload, task, project)
    _event(runtime, "UserPromptSubmit", 100, project)
    idle = _context(_event(runtime, "PreToolUse", 190, project, command="pwd"))
    assert idle == ""
    # The suppressed notice consumes no timestamp, so a stale worker can still warn.
    assert _idle_notice_at(runtime, task) is None

    # The five-minute slice reminder keeps its stock text and never carries the live view.
    slice_notice = _context(_event(runtime, "PreToolUse", 400, project, command="pwd"))
    assert "five-minute work slice" in slice_notice
    assert LIVE not in slice_notice and "offload is optional" not in slice_notice


def test_stale_worker_activity_restores_the_idle_notice(tmp_path, monkeypatch):
    runtime, offload = _runtime(tmp_path, monkeypatch)
    _database(offload)
    project = tmp_path / "project"
    project.mkdir()
    task = _task()
    _job(offload, task, project)
    _event(runtime, "UserPromptSubmit", 100, project)
    assert _context(_event(runtime, "PreToolUse", 190, project, command="pwd")) == ""
    assert _idle_notice_at(runtime, task) is None

    # Once the worker goes stale the normal warning fires and takes the timestamp.
    _age(offload, "job-one")
    idle = _context(_event(runtime, "PreToolUse", 200, project, command="pwd"))
    assert "no distinct verified evidence" in idle
    assert LIVE not in idle
    assert _idle_notice_at(runtime, task) is not None


def test_unrelated_and_stale_jobs_still_notify_without_live_progress(tmp_path, monkeypatch):
    runtime, offload = _runtime(tmp_path, monkeypatch)
    _database(offload)
    project = tmp_path / "project"
    project.mkdir()
    other = tmp_path / "other-project"
    other.mkdir()
    task = _task()
    # An unrelated assignment, a foreign project and a stale worker are all ignored.
    _job(offload, _task(turn="other"), project, job_id="job-other")
    _job(offload, task, other, job_id="job-elsewhere")
    _job(offload, task, project, job_id="job-stale", suffix="stale", updated=time.time() - 600)
    _event(runtime, "UserPromptSubmit", 100, project)
    idle = _context(_event(runtime, "PreToolUse", 190, project, command="pwd"))
    assert "no distinct verified evidence" in idle
    assert LIVE not in idle


def test_fresh_worker_transcript_keeps_the_idle_notice_suppressed(tmp_path, monkeypatch):
    runtime, offload = _runtime(tmp_path, monkeypatch)
    _database(offload)
    project = tmp_path / "project"
    project.mkdir()
    task = _task()
    # The job row is stale, but the worker transcript moved inside the ninety-second window.
    _job(offload, task, project, updated=time.time() - 600)
    _transcript(offload, "job-one")
    _event(runtime, "UserPromptSubmit", 100, project)
    idle = _context(_event(runtime, "PreToolUse", 190, project, command="pwd"))
    assert idle == ""
    assert _idle_notice_at(runtime, task) is None


def test_codex_transcript_without_the_dot_folder_keeps_the_idle_notice_suppressed(tmp_path, monkeypatch):
    runtime, offload = _runtime(tmp_path, monkeypatch)
    _database(offload)
    project = tmp_path / "project"
    project.mkdir()
    task = _task()
    # The job row is stale, but the Codex worker transcript moved inside the ninety-second window.
    _job(offload, task, project, updated=time.time() - 600)
    path = (offload / "jobs" / "job-one" / "scratch" / "runs" / "task-worker" / "profile"
            / "codex" / "sessions" / "2026" / "01" / "02" / "rollout-session.jsonl")
    _write(path)
    stamp = os.stat(_extended(path)).st_mtime
    assert time.time() - stamp < 90

    # The Codex adapter keeps its sessions without the leading dot, so that folder must be searched.
    found = runtime.offload_transcripts(offload, "job-one")
    assert any(str(item).endswith("rollout-session.jsonl") for item in found)

    _event(runtime, "UserPromptSubmit", 100, project)
    idle = _context(_event(runtime, "PreToolUse", 190, project, command="pwd"))
    assert idle == ""
    assert _idle_notice_at(runtime, task) is None
    detail = runtime.offload_progress_detail(task, str(project))
    assert detail is not None and LIVE in detail


def test_long_worker_transcript_path_is_found(tmp_path, monkeypatch):
    runtime, offload = _runtime(tmp_path, monkeypatch)
    _database(offload)
    project = tmp_path / "project"
    project.mkdir()
    task = _task()
    _job(offload, task, project, updated=time.time() - 600)
    # A fresh worker transcript below a path that passes the Windows path limit.
    base = (offload / "jobs" / "job-one" / "scratch" / "runs" / ("r" * 40)
            / "profile" / "claude" / "projects" / ("p" * 120))
    _write(base / "session.jsonl")
    _event(runtime, "UserPromptSubmit", 100, project)
    idle = _context(_event(runtime, "PreToolUse", 190, project, command="pwd"))
    assert idle == ""
    assert _idle_notice_at(runtime, task) is None


def test_cancelled_expired_and_undispatched_jobs_are_ignored(tmp_path, monkeypatch):
    runtime, offload = _runtime(tmp_path, monkeypatch)
    _database(offload)
    project = tmp_path / "project"
    project.mkdir()
    task = _task()
    _job(offload, task, project, job_id="job-cancelled", suffix="cancelled", cancelled=1)
    _job(offload, task, project, job_id="job-expired", suffix="expired", deadline=time.time() - 60)
    _job(offload, task, project, job_id="job-queued", suffix="queued", reason="queued")
    _job(offload, task, project, job_id="job-pending", suffix="pending", state="pending")
    _event(runtime, "UserPromptSubmit", 100, project)
    idle = _context(_event(runtime, "PreToolUse", 190, project, command="pwd"))
    assert "no distinct verified evidence" in idle
    assert LIVE not in idle


def test_invalid_job_ids_and_linked_transcripts_are_rejected(tmp_path, monkeypatch):
    runtime, offload = _runtime(tmp_path, monkeypatch)
    _database(offload)
    project = tmp_path / "project"
    project.mkdir()
    task = _task()
    _job(offload, task, project, job_id="../../escape", suffix="escape")
    _event(runtime, "UserPromptSubmit", 100, project)
    idle = _context(_event(runtime, "PreToolUse", 190, project, command="pwd"))
    assert "no distinct verified evidence" in idle
    assert LIVE not in idle

    # A transcript behind a link is never counted as the worker's own activity.
    linked_task = _task(turn="linked")
    _job(offload, linked_task, project, job_id="job-linked", suffix="linked", updated=time.time() - 600)
    outside = tmp_path / "outside.jsonl"
    outside.write_text('{"type":"assistant"}\n', encoding="utf-8")
    link = offload / "jobs" / "job-linked" / "scratch" / "runs" / "task-worker" / "profile" / "claude" / "projects"
    link.mkdir(parents=True)
    try:
        (link / "linked.jsonl").symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("This host does not allow symbolic links.")
    _event(runtime, "UserPromptSubmit", 100, project, turn="linked")
    notice = _context(_event(runtime, "PreToolUse", 190, project, turn="linked", command="pwd"))
    assert "no distinct verified evidence" in notice
    assert LIVE not in notice


def test_absent_external_state_never_changes_the_notice(tmp_path, monkeypatch):
    runtime, offload = _runtime(tmp_path, monkeypatch)
    project = tmp_path / "project"
    project.mkdir()
    _event(runtime, "UserPromptSubmit", 100, project)
    idle = _context(_event(runtime, "PreToolUse", 190, project, command="pwd"))
    assert "no distinct verified evidence" in idle
    assert LIVE not in idle
    assert "Spot Advisor progress handoff" in idle


def test_external_root_follows_the_environment(tmp_path, monkeypatch):
    runtime, _ = _runtime(tmp_path, monkeypatch)
    assert runtime.offload_root() == tmp_path / "OffloadRecovery"
    monkeypatch.delenv("OFFLOAD_RECOVERY_HOME", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    assert runtime.offload_root() == tmp_path / "local" / "OffloadRecovery"
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    assert runtime.offload_root() == tmp_path / "data" / "OffloadRecovery"


def test_installed_overlay_keeps_the_stock_delegation_text(tmp_path):
    folder = tmp_path / "codex"
    advisor = ADAPTER.parents[1] / "skills/advisor/scripts/ask_expert.py"
    subprocess.run([sys.executable, str(ADAPTER / "install.py"), "--codex-home", str(folder),
                    "--advisor", str(advisor)], check=True)
    installed = (folder / "hooks/spot_advisor/review_gate.py").read_text(encoding="utf-8")
    assert "If native delegation is unavailable, offload is optional." in installed
    assert "Run workers in the background with quiet, noninteractive commands." in installed
    assert "offload_progress_detail" in installed
