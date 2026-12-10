"""Exercise the installed Spot Advisor CLI with process locks and a loopback provider."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
from zipfile import ZipFile

from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceRequest
from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import ExportMetricsServiceRequest
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest

ROOT = Path(__file__).resolve().parents[1]
QUESTION = "Private question canary. Which local check is quickest?"
SECRET = "private-synthetic-credential"
ANSWER = "Verdict: Inspect the lock.\nNext: Check the result.\nPrompt: Read the status.\nRisk: None."

# Notify the fixture after the genuine lock syscall fails. This lets the fixture
# release the other process within the 200 ms retry window despite process startup.
WATCH_LOCK = '''
import os
import sys
from pathlib import Path

def notify(frame, event, call):
    if (event == "c_exception" and frame.f_code.co_name == "session_lock"
            and getattr(call, "__name__", "") in ("flock", "locking")):
        Path(os.environ["SKILL_MEMORY_SMOKE_MARKER"]).touch()
        sys.setprofile(None)

sys.setprofile(notify)
'''

HOLD_LOCK = '''
import os
import sys

with open(sys.argv[1], "a+b") as lock:
    if os.name == "nt":
        import msvcrt
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    print("locked", flush=True)
    sys.stdin.readline()
'''


class Receiver(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        timed_out_request = False
        if self.path.startswith("/v1/") and self.path in ("/v1/traces", "/v1/metrics", "/v1/logs"):
            self.server.export[self.path] = body
            response = b""
        elif self.path == "/v1/responses/input_tokens":
            response = b'{"input_tokens":45}'
        elif self.path == "/v1/chat/completions":
            assert QUESTION in body.decode()
            self.server.questions.append(json.loads(body)["messages"])
            timed_out_request = self.server.stall
            if timed_out_request:
                self.server.release.wait(5)
            receipt = {"id": "mock-receipt", "model": "mock-model",
                       "choices": [{"message": {"content": ANSWER}, "finish_reason": "stop"}]}
            if not self.server.omit_usage:
                receipt["usage"] = {"prompt_tokens": 45, "completion_tokens": 9}
            response = json.dumps(receipt).encode()
        else:
            self.send_error(404)
            return
        try:
            self.send_response(200)
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)
        except ConnectionError:
            if not timed_out_request:
                raise


@contextmanager
def lock_holder(session):
    lock_file = session.with_name(session.name + ".lock")
    with subprocess.Popen([sys.executable, "-B", "-c", HOLD_LOCK, str(lock_file)],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as helper:
        assert helper.stdout.readline().strip() == "locked"
        try:
            yield helper
        finally:
            if helper.poll() is None:
                helper.stdin.close()
            assert helper.wait(timeout=5) == 0


def invoke(cmd, env, expected=0):
    result = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=15)
    assert result.returncode == expected, (result.returncode, result.stdout, result.stderr)
    return json.loads(result.stdout)


def scenario(work, server, archive=None):
    install = work / "installed" / "advisor"
    if archive is None:
        invoke([sys.executable, "-B", str(ROOT / "scripts/install_skill.py"), str(install)], os.environ)
    else:
        with ZipFile(archive) as package:
            package.extractall(install.parent)
    caller = [sys.executable, "-B", str(install / "scripts/ask_expert.py")]
    cli = [sys.executable, "-B", str(install / "scripts/skill_memory_cli.py")]
    endpoint = f"http://127.0.0.1:{server.server_port}"
    workspace = work / "workspace"
    env = {**os.environ, "SKILL_MEMORY_DIR": str(workspace), "EXPERTS_API_KEY": SECRET,
           "NO_PROXY": "127.0.0.1,localhost", "PYTHONPATH": str(work),
           "OTEL_EXPORTER_OTLP_ENDPOINT": endpoint}
    (work / "sitecustomize.py").write_text(WATCH_LOCK, encoding="utf-8")
    stale_caller = list(caller)
    stale = work / "different-version" / "ask_expert.py"
    stale.parent.mkdir()
    stale.write_text(Path(caller[-1]).read_text(encoding="utf-8").replace(
        '"reacquire-session-lock", "1"', '"reacquire-session-lock", "2"'), encoding="utf-8")
    stale_caller[-1] = str(stale)

    def attempt(name, *, trial=False, release=False, expected=0, command=None, changes=None, timeout=6):
        session = work / (name + ".json")
        argv = [*(command or caller), "--protocol", "v1", "--transport", "gateway",
                "--base-url", endpoint + "/v1", "--question", QUESTION,
                "--timeout-seconds", str(timeout), "--session-file", str(session)]
        if trial:
            argv.append("--learn-recovery")
        marker = work / (name + ".lock-failed")
        local = {**env, **(changes or {})}
        if command:
            local["PYTHONPATH"] += os.pathsep + str(install / "scripts")
        if not release:
            with lock_holder(session):
                return invoke(argv, {**local, "SKILL_MEMORY_SMOKE_MARKER": str(marker)}, expected)
        with lock_holder(session) as holder:
            with subprocess.Popen(argv, env={**local, "SKILL_MEMORY_SMOKE_MARKER": str(marker)},
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as process:
                try:
                    deadline = time.monotonic() + 8
                    while not marker.exists() and process.poll() is None and time.monotonic() < deadline:
                        time.sleep(0.004)
                    assert marker.is_file(), "Installed caller did not reach the real lock contention."
                    holder.stdin.close()
                    holder.wait(timeout=2)
                    out, err = process.communicate(timeout=8)
                    assert process.returncode == expected, (process.returncode, out, err)
                finally:
                    if process.poll() is None:
                        process.kill()
            return json.loads(out)

    baseline = attempt("baseline", expected=1)
    assert baseline["status"] == "unavailable" and baseline["skill_memory"]["error_code"] == "session_busy"
    assert not server.questions
    learning = attempt("learning", trial=True, release=True)
    assert learning.get("status", "ok") == "ok" and learning["skill_memory"]["recovery"] == "learned"
    server.omit_usage = True
    recovered = attempt("fresh-session", release=True)
    assert recovered.get("status", "ok") == "ok" and recovered["skill_memory"]["recovery"] == "recovered"
    lesson_id = learning["skill_memory"]["lesson_id"]
    assert recovered["skill_memory"]["lesson_id"] == lesson_id
    assert len(server.questions) == 2 and server.questions[0] == server.questions[1]
    both = invoke([*cli, "recall", "--error", "session_busy"], env)
    lesson, = both["lessons"]
    assert lesson["learned_from"] == learning["skill_memory"]["run_id"] and lesson["note_present"]
    assert (workspace / "spot-advisor" / lesson["markdown"]).is_file()

    cross_scope = attempt("other-workspace", expected=1, changes={"SKILL_MEMORY_DIR": str(work / "other")})
    assert not cross_scope["skill_memory"]["recovery"]
    stale_result = attempt("handler-v2", expected=1, command=stale_caller)
    assert not stale_result["skill_memory"]["recovery"]
    unavailable_store = work / "unavailable"
    unavailable_store.touch()
    blocked_store = attempt("unavailable-store", trial=True, expected=1, changes={
        "SKILL_MEMORY_DIR": str(unavailable_store)})
    assert "skill_memory" not in blocked_store
    assert "skill_memory" not in attempt("off", trial=True, expected=1, changes={"SKILL_MEMORY_DIR": ""})
    # An actual loopback generation request may time out. The skill must preserve
    # the original dispatch receipt and avoid an extra request.
    server.stall = True
    pending = work / "provider-timeout.json"
    timed_out = invoke([*caller, "--protocol", "v1", "--transport", "gateway", "--base-url", endpoint + "/v1",
                        "--question", QUESTION, "--session-file", str(pending),
                        "--timeout-seconds", "1.5", "--learn-recovery"], env, expected=1)
    assert timed_out["status"] == "unavailable" and not timed_out["skill_memory"]["recovery"]
    journal = [json.loads(line) for line in pending.with_name(pending.name + ".attempts.jsonl").read_text(
        encoding="utf-8").splitlines()]
    assert sum(row["event"] == "dispatch" for row in journal) == 1
    assert len(server.questions) == 3
    assert timed_out["round"] == 1
    server.release.set()
    server.stall = False

    long_lock = attempt("long-lock", expected=1)
    assert long_lock["skill_memory"]["recovery"] == "recovery_failed"
    disabled = invoke([*cli, "recall", "--error", "session_busy"], env)
    assert disabled["lessons"][0]["state"] == "failed"
    assert not attempt("failed-lesson", trial=True, expected=1)["skill_memory"]["recovery"]
    assert len(server.questions) == 3

    # Recreate the authorized learn in a separate workspace, then explicitly disable it.
    override = {"SKILL_MEMORY_DIR": str(work / "explicit-disable")}
    separate = attempt("learn-to-disable", trial=True, release=True, changes=override)
    assert separate["skill_memory"]["recovery"] == "learned"
    disable = invoke([*cli, "disable", lesson_id], {**env, **override})
    assert disable["disabled"]
    assert not attempt("disabled-lesson", trial=True, expected=1, changes=override)["skill_memory"]["recovery"]
    assert len(server.questions) == 4

    local = invoke([*cli, "report"], env)
    rows = {row["run_id"]: row for row in local["runs"]}
    assert rows[learning["skill_memory"]["run_id"]]["lesson_id"] == lesson_id
    assert rows[recovered["skill_memory"]["run_id"]]["lesson_id"] == lesson_id
    assert local["summary"]["recoveries"] == {"learned": 1, "recovered": 1, "recovery_failed": 1}
    assert local["summary"]["dispatches"] == 3 and local["summary"]["unknown_usage_attempts"] == 2
    assert local["summary"]["known_tokens"]["output_tokens"] == 9
    assert not server.export
    exported = invoke([*cli, "export-otlp", "--endpoint", endpoint], env)
    assert exported["signals"] == ["traces", "metrics", "logs"] and exported["runs"] == len(rows)
    traces = ExportTraceServiceRequest.FromString(server.export["/v1/traces"])
    logs = ExportLogsServiceRequest.FromString(server.export["/v1/logs"])
    metrics = ExportMetricsServiceRequest.FromString(server.export["/v1/metrics"])
    spans = {span.trace_id.hex() for span in traces.resource_spans[0].scope_spans[0].spans}
    assert spans == rows.keys()
    for log in logs.resource_logs[0].scope_logs[0].log_records:
        observed = rows[log.trace_id.hex()]
        assert log.body.string_value == observed["error_message"]
        assert log.span_id == log.trace_id[:8]
        correlation = {item.key: item.value.string_value for item in log.attributes}
        assert correlation["error.type"] == observed["error_code"]
        assert correlation.get("skill.lesson.id") == observed["lesson_id"]
    observed_metrics = {metric.name: metric for metric in metrics.resource_metrics[0].scope_metrics[0].metrics}
    assert observed_metrics["skill_memory.dispatches"].sum.data_points[0].as_int == 3
    assert sum(p.as_int for p in observed_metrics["skill_memory.recoveries"].sum.data_points) == 3
    assert observed_metrics["skill_memory.run.duration"].histogram.data_points[0].count == len(rows)
    canaries = (SECRET, QUESTION, str(work))
    for value in canaries:
        assert value not in json.dumps(local)
        assert all(value.encode() not in payload for payload in server.export.values())
    # Return only scoped, shareable fixture evidence.
    return {
        "lesson_id": lesson_id, "baseline": baseline["skill_memory"]["run_id"],
        "learned": learning["skill_memory"]["run_id"], "recovered": recovered["skill_memory"]["run_id"],
        "duration_ms": {name: rows[result["skill_memory"]["run_id"]]["duration_ms"]
                        for name, result in (("baseline", baseline), ("learned", learning), ("recovered", recovered))},
        "dispatches": [0, 1, 1], "OTLP": exported, "guards": [
            "workspace", "handler_revision", "unavailable_store", "off", "long_lock",
            "failed_lesson", "explicit_disable", "post_dispatch_timeout", "missing_usage",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Test a trusted advisor.zip built from this checkout.")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="skill-memory-demo-") as directory:
        with ThreadingHTTPServer(("127.0.0.1", 0), Receiver) as server:
            server.questions, server.export = [], {}
            server.omit_usage = server.stall = False
            server.release = threading.Event()
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                output = scenario(Path(directory), server, args.archive)
            finally:
                server.release.set()
                server.shutdown()
                worker.join()
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
