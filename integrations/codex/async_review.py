"""Submit a durable, non-blocking Codex plan review and recover its receipt."""
import argparse
from contextlib import contextmanager
import ctypes
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid


SCRIPT = Path(__file__).resolve()
ROOT = SCRIPT.parent
GATE = ROOT / "review_gate.py"
DATABASE = ROOT / "async_reviews.sqlite3"
TASK_ID = re.compile(r"^[0-9a-f]{32}$")
DECISION_KINDS = (
    "ordinary", "routine_verified", "query_rewrite", "source_lookup", "single_check",
    "screenshot_check", "source_conflict", "tool_choice", "analysis", "planning",
    "acceptance", "release", "study_authorization", "high_impact_irreversible",
)
PACKET_FIELDS = {"goal", "evidence", "question", "acceptance", "constraints"}
MAX_PACKET_BYTES = 64 * 1024
LAUNCH_GRACE_SECONDS = 30
SPLIT_QUESTION = (
    "Review this plan before dispatch. Give ACCEPT if the scope is sound, or narrow it and name "
    "the missing check. Give the first testable slice, work the parent can do now, and independent "
    "worker scopes where useful. For each, name the source of truth and one compatibility check. "
    "Only link tasks with an evidenced dependency. Keep coupled work together. End with the "
    "integrated acceptance test."
)


class BridgeError(ValueError):
    """A request that was rejected before dispatch."""


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def utf8_environment():
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def no_window_kwargs():
    if os.name != "nt":
        return {}
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = subprocess.SW_HIDE
    return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000), "startupinfo": startup}


def connect():
    con = sqlite3.connect(DATABASE, timeout=10, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=10000")
    con.execute("""CREATE TABLE IF NOT EXISTS reviews (
        id TEXT PRIMARY KEY,
        task TEXT NOT NULL,
        request_hash TEXT NOT NULL,
        request_json TEXT NOT NULL,
        gate_digest TEXT NOT NULL,
        journal_offset INTEGER,
        revision TEXT NOT NULL,
        decision_kind TEXT NOT NULL,
        status TEXT NOT NULL,
        result_json TEXT,
        error TEXT,
        worker_token TEXT,
        worker_pid INTEGER,
        created REAL NOT NULL,
        updated REAL NOT NULL,
        UNIQUE(task, request_hash))""")
    con.execute("""CREATE TABLE IF NOT EXISTS active_reviews (
        task TEXT PRIMARY KEY,
        review_id TEXT NOT NULL UNIQUE)""")
    return con


@contextmanager
def database():
    con = connect()
    try:
        yield con
    finally:
        con.close()


def read_packet(path):
    with Path(path).open("rb") as stream:
        data = stream.read(MAX_PACKET_BYTES + 1)
    if len(data) > MAX_PACKET_BYTES:
        raise BridgeError("Packet exceeds 64 KiB.")
    try:
        packet = json.loads(data.decode("utf-8-sig"))
    except (UnicodeError, ValueError) as exc:
        raise BridgeError("Packet must be valid UTF-8 JSON.") from exc
    return validate_packet(packet)


def validate_packet(packet):
    if not isinstance(packet, dict) or set(packet) - PACKET_FIELDS:
        raise BridgeError("Packet must be an object with goal, evidence, question and optional acceptance/constraints.")
    for name in ("goal", "evidence", "question"):
        if not isinstance(packet.get(name), str) or not packet[name].strip():
            raise BridgeError(f"Packet {name} must be a nonempty string.")
        # Whitespace is meaningful evidence; only use strip() to reject blank values.
    for name in ("acceptance", "constraints"):
        value = packet.get(name, [])
        if not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value):
            raise BridgeError(f"Packet {name} must be an array of nonempty strings.")
    if len(canonical_json(packet).encode("utf-8")) > MAX_PACKET_BYTES:
        raise BridgeError("Normalized packet exceeds 64 KiB.")
    return packet


def preview(task, packet, decision_kind, review_limit):
    if not TASK_ID.fullmatch(task):
        raise BridgeError("Use the existing gate ID from Codex hook context.")
    if not GATE.is_file():
        raise BridgeError("Installed review_gate.py is missing.")
    packet_bytes = canonical_json(packet).encode("utf-8")
    with tempfile.NamedTemporaryFile(mode="wb", prefix=".async-review-preview-", suffix=".json",
                                     dir=ROOT, delete=False) as stream:
        stream.write(packet_bytes)
        packet_path = Path(stream.name)
    try:
        command = [sys.executable, "-X", "utf8", str(GATE), "review", task, "plan", "--packet-file", str(packet_path),
                   "--decision-kind", decision_kind, "--preview"]
        if review_limit is not None:
            command.extend(["--review-limit", str(review_limit)])
        try:
            result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                                    errors="replace", timeout=20, check=False, env=utf8_environment(),
                                    **no_window_kwargs())
        except subprocess.TimeoutExpired as exc:
            raise BridgeError("Local plan preview timed out; no provider request was started.") from exc
    finally:
        packet_path.unlink(missing_ok=True)
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()
        raise BridgeError(detail[:1000] or "Installed review_gate.py rejected the plan preview.")
    try:
        reply = json.loads(result.stdout)
    except ValueError as exc:
        raise BridgeError("Installed review_gate.py returned malformed preview data.") from exc
    if not isinstance(reply, dict) or reply.get("status") != "preview" or reply.get("revision") != "plan-0":
        raise BridgeError("Installed review_gate.py did not confirm the existing plan revision.")
    if reply.get("task_id", task) != task:
        raise BridgeError("Installed review_gate.py preview returned a different task ID.")
    if not isinstance(reply.get("packet"), str):
        raise BridgeError("Installed review_gate.py preview did not return the captured packet identity.")
    if "live_requests" in reply and reply["live_requests"] != 0:
        raise BridgeError("Plan preview unexpectedly reports a provider request.")
    route = reply.get("routing") if isinstance(reply.get("routing"), dict) else {}
    mode = route.get("mode")
    if mode not in ("fixed", "tiered", "counsel"):
        try:
            with sqlite3.connect(ROOT / "tasks.sqlite3") as con:
                saved = con.execute("SELECT config FROM task_routes WHERE task=?", (task,)).fetchone()
            config = json.loads(saved[0]) if saved else json.loads((ROOT / "settings.json").read_text(encoding="utf-8"))
            mode = config.get("routing")
        except (OSError, sqlite3.Error, ValueError, TypeError):
            mode = None
    if (packet.get("acceptance", []) or packet.get("constraints", [])) and mode != "counsel":
        raise BridgeError("This reviewer binds packet acceptance and constraints only in counsel routing; select counsel or omit those fields.")
    effective_kind = route.get("decision_kind", decision_kind)
    if not isinstance(effective_kind, str) or effective_kind not in DECISION_KINDS:
        raise BridgeError("Plan preview did not preserve a recognized decision kind.")
    if decision_kind != "ordinary" and effective_kind != decision_kind:
        raise BridgeError("Plan preview changed the requested decision kind.")
    return {"revision": "plan-0", "effective_kind": effective_kind,
            "advisor_packet_sha256": digest(reply["packet"].encode("utf-8"))}


def fetch_job(review_id):
    with database() as con:
        return con.execute("SELECT * FROM reviews WHERE id=?", (review_id,)).fetchone()


def job_view(row):
    request = json.loads(row["request_json"])
    result = {
        "review_id": row["id"],
        "task_id": row["task"],
        "status": row["status"],
        "revision": row["revision"],
        "decision_kind": row["decision_kind"],
        "packet_id": digest(canonical_json(request["packet"]).encode("utf-8"))[:16],
        "request_hash": row["request_hash"],
    }
    if row["result_json"]:
        result["result"] = json.loads(row["result_json"])
    if row["error"]:
        result["error"] = row["error"]
    return result


def process_alive(pid):
    if not pid:
        return False
    if os.name == "nt":
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        open_process = kernel.OpenProcess
        open_process.argtypes = (ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong)
        open_process.restype = ctypes.c_void_p
        wait_for_single_object = kernel.WaitForSingleObject
        wait_for_single_object.argtypes = (ctypes.c_void_p, ctypes.c_ulong)
        wait_for_single_object.restype = ctypes.c_ulong
        close_handle = kernel.CloseHandle
        close_handle.argtypes = (ctypes.c_void_p,)
        close_handle.restype = ctypes.c_int
        # SYNCHRONIZE is sufficient for a zero-time wait and cannot terminate the process.
        handle = open_process(0x00100000, 0, int(pid))
        if not handle:
            # Access denied is not proof of exit. Keep the job active conservatively.
            return ctypes.get_last_error() == 5
        try:
            state = wait_for_single_object(handle, 0)
            if state == 0x00000000:  # WAIT_OBJECT_0
                return False
            if state == 0x00000102:  # WAIT_TIMEOUT
                return True
            return True
        finally:
            close_handle(handle)
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def quiet_popen(command):
    kwargs = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
              "stderr": subprocess.DEVNULL, "close_fds": True, "env": utf8_environment()}
    if os.name == "nt":
        kwargs.update(no_window_kwargs())
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen(command, **kwargs)


def ensure_started(review_id):
    token = uuid.uuid4().hex
    now = time.time()
    with database() as con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT status FROM reviews WHERE id=?", (review_id,)).fetchone()
        if not row or row["status"] != "queued":
            con.commit()
            return
        changed = con.execute("UPDATE reviews SET status='launching', worker_token=?, worker_pid=NULL, "
                              "error=NULL, updated=? WHERE id=? AND status='queued'",
                              (token, now, review_id)).rowcount
        con.commit()
    if not changed:
        return
    try:
        proc = quiet_popen([sys.executable, "-X", "utf8", str(SCRIPT), "_worker", review_id, token])
    except OSError as exc:
        with database() as con:
            con.execute("BEGIN IMMEDIATE")
            con.execute("UPDATE reviews SET status='queued', worker_token=NULL, worker_pid=NULL, "
                        "error=?, updated=? WHERE id=? AND status='launching' AND worker_token=?",
                        (f"Worker could not start: {exc}", time.time(), review_id, token))
            con.commit()
        return
    with database() as con:
        con.execute("UPDATE reviews SET worker_pid=?, updated=? WHERE id=? AND status='launching' "
                    "AND worker_token=?", (proc.pid, time.time(), review_id, token))


def mark_unknown(review_id, message):
    with database() as con:
        con.execute("BEGIN IMMEDIATE")
        con.execute("UPDATE reviews SET status='unknown', error=?, updated=? "
                    "WHERE id=? AND status IN ('launching','running')",
                    (message[:1000], time.time(), review_id))
        con.commit()


def read_new_attempts(task, offset):
    if offset is None:
        return None
    journal = ROOT / "sessions" / task / "session.json.attempts.jsonl"
    try:
        with journal.open("rb") as stream:
            stream.seek(0, os.SEEK_END)
            size = stream.tell()
            if offset > size or size - offset > 2 * 1024 * 1024:
                return None
            stream.seek(offset)
            data = stream.read()
    except FileNotFoundError:
        return []
    except OSError:
        return None
    events = []
    for line in data.splitlines(keepends=True):
        if not line.endswith(b"\n"):
            break
        try:
            event = json.loads(line)
        except (UnicodeError, ValueError):
            continue
        if isinstance(event, dict):
            events.append(event)
    return events


def route_bound_attempts(row, request, events):
    if events is None:
        return []
    matched = []
    for event in events:
        route = event.get("routing") if isinstance(event.get("routing"), dict) else {}
        if (event.get("task_id") == row["task"] and event.get("revision") == row["revision"]
                and route.get("decision_kind") == row["decision_kind"]
                and event.get("packet_sha256") == request["advisor_packet_sha256"]):
            matched.append(event)
    return matched


def safe_retry_event(event):
    return (event.get("event") == "finished" and event.get("status") != "invalid_advice"
            and ((event.get("dispatch_possible") is True and event.get("generation_outcome") == "not_generated")
                 or (event.get("dispatch_possible") is False and event.get("status") == "not_dispatched")))


def finish_invalid_advice(review_id, events):
    """Release a known failed generation only when its matching dispatch is settled."""
    if not events or events[-1].get("status") != "invalid_advice":
        return False
    final = events[-1]
    usage = final.get("usage")
    if (final.get("event") != "finished" or final.get("dispatch_possible") is not True
            or final.get("generation_outcome") == "not_generated"
            or not isinstance(usage, dict) or type(usage.get("output_tokens")) is not int
            or usage["output_tokens"] <= 0):
        return False
    dispatches = [e for e in events if e.get("event") == "dispatch"]
    if len(dispatches) != 1 or dispatches[0].get("dispatch_possible") is not True:
        return False
    for key in ("attempt_id", "consultation_id"):
        if not final.get(key) or dispatches[0].get(key) != final[key]:
            return False
    receipt = {key: final[key] for key in ("status", "attempt_id", "consultation_id", "usage")}
    finish(review_id, "failed", result=receipt,
           error="Advisor returned invalid advice. The generation is recorded. "
                 "Submit a corrected question or new evidence for a separate decision.")
    return True


def gate_module():
    import runpy
    return runpy.run_path(str(GATE))


def advisor_config(gate, task):
    con = gate["db"]()
    try:
        row = con.execute("SELECT config FROM task_routes WHERE task=?", (task,)).fetchone()
        return json.loads(row["config"]) if row else gate["settings"]()
    finally:
        con.close()


def session_consultations(task):
    path = ROOT / "sessions" / task / "session.json"
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        return []
    consultations = state.get("consultations") if isinstance(state, dict) else None
    return list(consultations.values()) if isinstance(consultations, dict) else []


def gate_receipt_for_request(gate, row, request, attempts):
    """Recover only a matching legacy receipt already persisted by review_gate.py."""
    if request["decision_kind"] != "ordinary" or attempts is None:
        return None
    fingerprint = gate["digest"]([request["packet"]["goal"], request["packet"]["evidence"],
                                  request["packet"]["question"]])
    con = gate["db"]()
    try:
        receipt = con.execute("SELECT receipt FROM reviews WHERE task=? AND revision=? AND fingerprint=?",
                              (row["task"], row["revision"], fingerprint)).fetchone()
    finally:
        con.close()
    if not receipt:
        return None
    event = next((item for item in attempts if item.get("event") in ("dispatch", "finished")
                  and item.get("consultation_id") == receipt["receipt"] and item.get("dispatch_possible") is True), None)
    if not event:
        return None
    return {"status": "already_reviewed", "stage": "plan", "revision": row["revision"],
            "consultation_id": receipt["receipt"], "receipt_only": True, "reconciled": True}


def reconciled_result(row, request, attempts):
    if attempts is None:
        return None
    dispatched = [event for event in attempts if event.get("event") in ("dispatch", "finished")
                  and event.get("dispatch_possible") is True]
    for event in reversed(dispatched):
        attempt_id = event.get("attempt_id")
        for cached in session_consultations(row["task"]):
            if (not isinstance(cached, dict) or cached.get("status") != "ok"
                    or cached.get("task_id") != row["task"] or cached.get("revision") != row["revision"]
                    or cached.get("original_attempt_id") != attempt_id
                    or cached.get("consultation_id") != event.get("consultation_id")
                    or not isinstance(cached.get("advice_fields"), dict)):
                continue
            gate = gate_module()
            config = advisor_config(gate, row["task"])
            attempt = dict(event)
            attempt.setdefault("status", "ok")
            reply = {**cached, "attempts": [attempt]}
            try:
                gate["validate_receipt"](
                    reply, row["task"], row["revision"], ROOT / "sessions" / row["task"],
                    kind=row["decision_kind"],
                    critical_model=("gpt-6.3-astra" if config.get("routing") == "counsel"
                                    else config.get("critical_model")),
                    counsel=config.get("routing") == "counsel",
                )
            except (ValueError, KeyError, TypeError):
                continue
            result = {key: cached[key] for key in ("advice", "advice_fields", "consultation_id", "model",
                                                    "request_id", "contract", "original_attempt_id")
                      if key in cached}
            result.update(status="ok", stage="plan", revision=row["revision"], reconciled=True)
            return result
    gate = gate_module()
    return gate_receipt_for_request(gate, row, request, attempts)


def reconcile_unknown(review_id):
    row = fetch_job(review_id)
    if not row or row["status"] != "unknown" or row["journal_offset"] is None:
        return
    try:
        request = json.loads(row["request_json"])
    except ValueError:
        return
    events = read_new_attempts(row["task"], row["journal_offset"])
    matched = route_bound_attempts(row, request, events)
    result = reconciled_result(row, request, matched)
    if result:
        finish(review_id, "complete", result=result)
        return
    if finish_invalid_advice(review_id, matched):
        return
    final = matched[-1] if matched else None
    if final and safe_retry_event(final):
        summary = {key: final[key] for key in ("attempt_id", "consultation_id", "task_id", "revision", "status",
                                               "generation_outcome", "usage") if key in final}
        summary["retry_safe"] = True
        finish(review_id, "retryable", result={"attempt": summary},
               error="Verified route-bound not_generated outcome; re-submit the same packet to retry safely.")
        return
    if matched:
        observed = [{key: event[key] for key in ("event", "attempt_id", "consultation_id", "status",
                                                 "dispatch_possible", "generation_outcome", "usage") if key in event}
                    for event in matched]
        finish(review_id, "unknown", result={"observed_attempts": observed},
               error="A matching attempt may have dispatched, but no validated decision was recovered. Do not replay it.")


def get_status(review_id):
    if not re.fullmatch(r"[0-9a-f]{32}", review_id):
        raise BridgeError("Use the 32-character review ID returned by submit.")
    row = fetch_job(review_id)
    if not row:
        raise BridgeError("Unknown review ID.")
    if row["status"] in ("launching", "running"):
        age = time.time() - row["updated"]
        if row["worker_pid"] and not process_alive(row["worker_pid"]):
            mark_unknown(review_id, "Worker exited before publishing a receipt; no retry was made to avoid duplicate charges.")
            row = fetch_job(review_id)
        elif row["status"] == "launching" and not row["worker_pid"] and age > LAUNCH_GRACE_SECONDS:
            mark_unknown(review_id, "Worker launch was not confirmed; no retry was made to avoid duplicate charges.")
            row = fetch_job(review_id)
    if row["status"] == "unknown":
        reconcile_unknown(review_id)
        row = fetch_job(review_id)
    return job_view(row)


def submit(task, packet_path, decision_kind, review_limit):
    return enqueue(task, read_packet(packet_path), decision_kind, review_limit)


def enqueue(task, packet, decision_kind, review_limit):
    if not TASK_ID.fullmatch(task):
        raise BridgeError("Use the existing gate ID from Codex hook context.")
    if decision_kind not in DECISION_KINDS:
        raise BridgeError("Unsupported decision kind.")
    gate_digest = digest(GATE.read_bytes()) if GATE.is_file() else ""
    packet_check = preview(task, packet, decision_kind, review_limit)
    if digest(GATE.read_bytes()) != gate_digest:
        raise BridgeError("Installed review_gate.py changed during plan preview; retry with the current gate.")
    request = {
        "task": task,
        "stage": "plan",
        "requested_decision_kind": decision_kind,
        "decision_kind": packet_check["effective_kind"],
        "revision": packet_check["revision"],
        "advisor_packet_sha256": packet_check["advisor_packet_sha256"],
        "packet": packet,
        "review_limit": review_limit,
        "gate_digest": gate_digest,
    }
    request_json = canonical_json(request)
    request_hash = digest(request_json.encode("utf-8"))
    with database() as con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT * FROM reviews WHERE task=? AND request_hash=?",
                          (task, request_hash)).fetchone()
        if not row:
            # A finished decision adds its verdict to the next preview. The caller's
            # exact retry still refers to that completed job, even across CLI forms.
            last = con.execute("SELECT * FROM reviews WHERE task=? ORDER BY rowid DESC LIMIT 1",
                               (task,)).fetchone()
            if last and last["status"] in ("complete", "failed"):
                saved = json.loads(last["request_json"])
                saved["advisor_packet_sha256"] = request["advisor_packet_sha256"]
                if saved == request:
                    con.commit()
                    return job_view(last)
        if row:
            review_id = row["id"]
            if row["status"] == "retryable":
                active = con.execute("SELECT review_id FROM active_reviews WHERE task=?", (task,)).fetchone()
                if active and active["review_id"] != review_id:
                    con.rollback()
                    raise BridgeError(f"Task already has active review {active['review_id']}; check its status first.")
                con.execute("UPDATE reviews SET status='queued', result_json=NULL, error=NULL, worker_token=NULL, "
                            "worker_pid=NULL, journal_offset=NULL, updated=? WHERE id=? AND status='retryable'",
                            (time.time(), review_id))
                con.execute("INSERT OR REPLACE INTO active_reviews(task,review_id) VALUES (?,?)", (task, review_id))
            con.commit()
            if row["status"] in ("queued", "retryable"):
                ensure_started(review_id)
            return get_status(review_id)
        active = con.execute("SELECT r.* FROM active_reviews a JOIN reviews r ON r.id=a.review_id "
                             "WHERE a.task=?", (task,)).fetchone()
        if active:
            con.rollback()
            raise BridgeError(f"Task already has active review {active['id']} ({active['status']}); check its status first.")
        review_id = uuid.uuid4().hex
        now = time.time()
        con.execute("INSERT INTO reviews(id,task,request_hash,request_json,gate_digest,revision,"
                    "decision_kind,status,created,updated) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (review_id, task, request_hash, request_json, gate_digest,
                     request["revision"], request["decision_kind"], "queued", now, now))
        con.execute("INSERT INTO active_reviews(task,review_id) VALUES (?,?)", (task, review_id))
        con.commit()
    ensure_started(review_id)
    return get_status(review_id)


def finish(review_id, status, *, result=None, error=None):
    now = time.time()
    result_json = canonical_json(result) if result is not None else None
    with database() as con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT task FROM reviews WHERE id=?", (review_id,)).fetchone()
        if row:
            con.execute("UPDATE reviews SET status=?, result_json=?, error=?, updated=? WHERE id=?",
                        (status, result_json, error[:1000] if error else None, now, review_id))
            if status in ("complete", "failed", "retryable"):
                con.execute("DELETE FROM active_reviews WHERE task=? AND review_id=?", (row["task"], review_id))
        con.commit()


def worker(review_id, token):
    with database() as con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT * FROM reviews WHERE id=?", (review_id,)).fetchone()
        if not row or row["status"] != "launching" or row["worker_token"] != token:
            con.rollback()
            return 2
        con.execute("UPDATE reviews SET status='running', worker_pid=?, updated=? WHERE id=?",
                    (os.getpid(), time.time(), review_id))
        con.commit()
    try:
        request_json = row["request_json"]
        if digest(request_json.encode("utf-8")) != row["request_hash"]:
            finish(review_id, "failed", error="Captured request integrity check failed before dispatch; submit again after repair.")
            return 1
        request = json.loads(request_json)
        if digest(GATE.read_bytes()) != row["gate_digest"]:
            finish(review_id, "failed", error="Installed review_gate.py changed before dispatch; submit again against the current gate.")
            return 1
        session_file = ROOT / "sessions" / request["task"] / "session.json"
        journal_file = session_file.with_name(session_file.name + ".attempts.jsonl")
        journal_offset = journal_file.stat().st_size if journal_file.exists() else 0
        with database() as con:
            con.execute("UPDATE reviews SET journal_offset=?, updated=? WHERE id=? AND status='running'",
                        (journal_offset, time.time(), review_id))
        packet_bytes = canonical_json(request["packet"]).encode("utf-8")
        with tempfile.NamedTemporaryFile(mode="wb", prefix=f".async-review-{review_id}-", suffix=".json",
                                         dir=ROOT, delete=False) as stream:
            stream.write(packet_bytes)
            packet_path = Path(stream.name)
        command = [sys.executable, "-X", "utf8", str(GATE), "review", request["task"], "plan", "--packet-file",
                   str(packet_path), "--decision-kind", request["requested_decision_kind"]]
        if request["review_limit"] is not None:
            command.extend(["--review-limit", str(request["review_limit"])])
        try:
            try:
                result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                                        errors="replace", check=False, env=utf8_environment(),
                                        **no_window_kwargs())
            except OSError as exc:
                finish(review_id, "retryable", error=f"Review process could not start before dispatch: {exc}")
                return 1
        finally:
            packet_path.unlink(missing_ok=True)
        journal_events = read_new_attempts(request["task"], journal_offset)
        matching_events = route_bound_attempts(row, request, journal_events)
        try:
            reply = json.loads(result.stdout)
        except ValueError:
            reply = None
        if (result.returncode == 0 and isinstance(reply, dict)
                and reply.get("status") in ("ok", "already_reviewed")
                and reply.get("revision") == row["revision"]
                and isinstance(reply.get("consultation_id"), str) and reply["consultation_id"]):
            route = reply.get("routing") if isinstance(reply.get("routing"), dict) else {}
            if route.get("decision_kind", row["decision_kind"]) == row["decision_kind"]:
                finish(review_id, "complete", result=reply)
                return 0
        if (isinstance(reply, dict) and reply.get("status") in ("local_review", "verification_stopped")
                and reply.get("live_requests") == 0):
            result_view = dict(reply, stage="plan", revision=row["revision"], dispatch_status="not_dispatched")
            finish(review_id, "complete", result=result_view)
            return 0
        if finish_invalid_advice(review_id, matching_events):
            return 1
        retry_proof = matching_events[-1] if matching_events and safe_retry_event(matching_events[-1]) else None
        if retry_proof:
            summary = {key: retry_proof[key] for key in ("attempt_id", "consultation_id", "task_id", "revision",
                                                          "status", "dispatch_possible", "generation_outcome", "usage")
                       if key in retry_proof}
            summary["retry_safe"] = True
            finish(review_id, "retryable", result={"attempt": summary},
                   error="Verified route-bound not_generated outcome; re-submit the same packet to retry safely.")
            return 1
        if (result.returncode != 0 and journal_events == []) or (
                isinstance(reply, dict) and reply.get("live_requests") == 0 and journal_events == []):
            finish(review_id, "retryable", error="Review was rejected before any Advisor attempt was recorded; "
                                                   "re-submit the same packet after fixing the local issue.")
            return 1
        excerpt = (result.stdout or result.stderr).strip()[:1000]
        detail = excerpt or "Review ended without a validated receipt."
        if journal_events:
            detail = "A provider attempt may have occurred. " + detail
        finish(review_id, "unknown", result=({"observed_attempts": [
            {key: event[key] for key in ("event", "attempt_id", "consultation_id", "status",
                                         "dispatch_possible", "generation_outcome", "usage") if key in event}
            for event in matching_events]} if matching_events else None),
               error=detail + " No retry was made to avoid duplicate charges.")
        return 1
    except BaseException as exc:
        finish(review_id, "unknown", error=f"Worker failed before receipt publication: {type(exc).__name__}. "
                                             "No retry was made to avoid duplicate charges.")
        return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    submit_parser = subs.add_parser("submit", help="Queue one immutable plan review and return its durable ID.")
    submit_parser.add_argument("task", help="Existing gate ID from Codex hook context.")
    submit_parser.add_argument("--packet-file", type=Path, required=True,
                               help="UTF-8 JSON packet with goal, evidence, question and optional acceptance/constraints.")
    submit_parser.add_argument("--decision-kind", choices=DECISION_KINDS, required=True)
    submit_parser.add_argument("--review-limit", type=int, choices=(5, 10, 15))
    split_parser = subs.add_parser("split", help="Ask Advisor for a bounded plan and integrated check.")
    split_parser.add_argument("task", help="Existing gate ID from Codex hook context.")
    split_parser.add_argument("--goal", required=True, help="Observable outcome and hard constraints.")
    split_parser.add_argument("--evidence", default="Only the stated goal is available so far.",
                              help="Relevant facts, including checks already performed.")
    status_parser = subs.add_parser("status", help="Recover the state and receipt for a submitted review.")
    status_parser.add_argument("review_id")
    reconcile_parser = subs.add_parser("reconcile", help="Read local receipt records for an unknown review; never dispatches.")
    reconcile_parser.add_argument("review_id")
    worker_parser = subs.add_parser("_worker", help=argparse.SUPPRESS)
    worker_parser.add_argument("review_id")
    worker_parser.add_argument("token")
    args = parser.parse_args()
    try:
        if args.command == "submit":
            output = submit(args.task, args.packet_file, args.decision_kind, args.review_limit)
        elif args.command == "split":
            packet = validate_packet({"goal": args.goal, "evidence": args.evidence,
                                      "question": SPLIT_QUESTION})
            output = enqueue(args.task, packet, "planning", None)
        elif args.command == "status":
            output = get_status(args.review_id)
        elif args.command == "reconcile":
            if not re.fullmatch(r"[0-9a-f]{32}", args.review_id):
                raise BridgeError("Use the 32-character review ID returned by submit.")
            row = fetch_job(args.review_id)
            if not row:
                raise BridgeError("Unknown review ID.")
            if row["status"] == "unknown":
                reconcile_unknown(args.review_id)
            output = job_view(fetch_job(args.review_id))
        else:
            return worker(args.review_id, args.token)
        # ASCII JSON stays portable even when the caller's redirected console uses a legacy code page.
        print(json.dumps(output, ensure_ascii=True))
        return 0
    except (BridgeError, OSError, sqlite3.Error) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
