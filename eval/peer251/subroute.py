"""One metered loopback bridge for the native peer clients. Only redacted receipts leave the runner."""

from __future__ import annotations

import base64
import json
import re
import sqlite3
import subprocess
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from .meter import ADVISOR_MODELS, CARD, LUNA, Ledger

UPSTREAM = "127.0.0.1:4000"
CAP = 8192
LUNA_CAP = 32768
ALLOWED = {"/v1/responses", "/v1/chat/completions", "/v1/messages"}
RAW_ID = re.compile(r"resp_[0-9a-f]{20,96}\Z")
GATEWAY_CONTAINER = "subroute-gateway-1"


def provider_id(value):
    for _ in range(4):
        if not isinstance(value, str) or not value.startswith("resp_"):
            break
        if RAW_ID.fullmatch(value):
            return value
        try:
            decoded = base64.b64decode(value[5:] + "==", validate=False).decode()
        except (ValueError, UnicodeError):
            break
        if not decoded.startswith("litellm:") or ";response_id:" not in decoded:
            break
        value = decoded.rsplit(";response_id:", 1)[1]
    raise ValueError("Missing upstream response ID")


def native_rows(since, container=GATEWAY_CONTAINER):
    # Log lines contain an allowlist of numeric metadata, never inputs or answers.
    proc = subprocess.run(
        ["docker", "logs", "--since", since, container],
        capture_output=True,
        timeout=25,
    )
    if proc.returncode:
        raise RuntimeError("Could not read the local gateway receipt log")
    for line in (proc.stdout + proc.stderr).splitlines():
        if b"SUBROUTE_RECEIPT {" not in line:
            continue
        yield json.loads(line.split(b"SUBROUTE_RECEIPT ", 1)[1])


def settle_native(ledger_path, row, allowed=None):
    """Settle only a matching native receipt; never infer usage from a response."""
    ledger = Ledger(ledger_path)
    try:
        tag = row.get("tag")
        if allowed is not None and tag not in allowed:
            return False
        attempt = ledger.db.execute(
            "SELECT * FROM attempts WHERE id=?", (tag,)
        ).fetchone()
        if not attempt or row.get("model") != attempt["model"]:
            return False
        receipt = {
            "provider_id": provider_id(row["id"]),
            "model": row["model"],
            "effort": row.get("effort"),
            "usage": row.get("usage"),
            "status": row.get("status"),
            "output_cap": row.get("max_output_tokens"),
        }
        ledger.settle(tag, receipt)
        return True
    finally:
        ledger.db.close()


def reconcile(ledger_path, since, container=GATEWAY_CONTAINER):
    for row in native_rows(since, container):
        settle_native(ledger_path, row)


class ReceiptFollower:
    """Persist completed receipts while an episode runs, including across container replacement."""

    def __init__(self, ledger_path, since, audit, container=GATEWAY_CONTAINER):
        self.ledger_path = ledger_path
        self.since = since
        self.audit = audit
        self.container = container
        self.stopping = threading.Event()
        self.ready = threading.Event()
        self.process = None
        self.errors = []
        self.thread = threading.Thread(target=self._follow, daemon=True)

    def start(self):
        self.thread.start()
        if not self.ready.wait(10):
            self.close()
            raise RuntimeError("Could not start gateway receipt capture")

    def available(self):
        proc = self.process
        return (
            not self.errors
            and self.ready.is_set()
            and proc is not None
            and proc.poll() is None
        )

    def _follow(self):
        while not self.stopping.is_set():
            try:
                proc = subprocess.Popen(
                    ["docker", "logs", "--follow", "--since", self.since, self.container],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                )
                self.process = proc
                if self.stopping.is_set():
                    proc.terminate()
                else:
                    self.ready.set()
                for line in proc.stdout:
                    if b"SUBROUTE_RECEIPT {" not in line:
                        continue
                    try:
                        row = json.loads(line.split(b"SUBROUTE_RECEIPT ", 1)[1])
                        allowed = {x["tag"] for x in self.audit if "tag" in x}
                        settle_native(self.ledger_path, row, allowed)
                    except (ValueError, KeyError, TypeError, AttributeError, sqlite3.Error) as exc:
                        self.errors.append(type(exc).__name__ + ": " + str(exc))
                proc.wait()
            except OSError as exc:
                self.errors.append(type(exc).__name__ + ": " + str(exc))
            finally:
                self.ready.clear()
                self.process = None
            self.stopping.wait(0.2)

    def close(self):
        self.stopping.set()
        proc = self.process
        if proc is not None and proc.poll() is None:
            proc.terminate()
        self.thread.join(timeout=10)
        if self.thread.is_alive():
            raise RuntimeError("Gateway receipt capture did not stop")
        if self.errors:
            raise RuntimeError("Gateway receipt capture failed: " + self.errors[0])


@contextmanager
def metered_client(
    ledger_path, bucket, client, model, *, output_cap=None, deadline=None
):
    """Give a single peer one loopback base URL. Each HTTP generation gets its own durable hold."""
    if model not in {LUNA, *ADVISOR_MODELS} or model not in CARD["models"]:
        raise ValueError("Unregistered model")
    output_cap = (LUNA_CAP if model == LUNA else CAP) if output_cap is None else output_cap
    if type(output_cap) is not int or output_cap <= 0:
        raise ValueError("Output ceiling must be a positive integer")
    if model == LUNA and output_cap != LUNA_CAP:
        raise ValueError("Luna Max requires its registered 32768-token output ceiling")
    effort = "max" if model == LUNA else "high"
    since = datetime.now(timezone.utc).isoformat()
    audit = []
    follower = ReceiptFollower(ledger_path, since, audit)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            if urlsplit(self.path).path != "/v1/models":
                return self.send_error(404)
            self.forward(None, None)

        def do_POST(self):
            import time

            path = urlsplit(self.path).path
            if path in {"/v1/responses/input_tokens", "/v1/messages/count_tokens"}:
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= 160_000:
                    return self.send_error(400)
                return self.forward(self.rfile.read(size), None)
            if path not in ALLOWED:
                return self.send_error(403)
            try:
                if deadline is not None and time.monotonic() >= deadline:
                    raise ValueError("Episode deadline reached before dispatch")
                if not follower.available():
                    raise ValueError("Gateway receipt capture unavailable before dispatch")
                size = int(self.headers["Content-Length"])
                if not 0 < size <= 160_000:
                    raise ValueError("Input size outside the study limit")
                body = json.loads(self.rfile.read(size))
                if body["model"] != model:
                    raise ValueError("Unregistered model")
                # Freeze routing where the upstream tool has no setting for an exact effort.
                if path.endswith("/responses"):
                    existing = body.setdefault("reasoning", {})
                    if existing.get("effort", effort) != effort:
                        raise ValueError("Conflicting reasoning effort")
                    existing["effort"] = effort
                    field = "max_output_tokens"
                elif path.endswith("/messages"):
                    config = body.setdefault("output_config", {})
                    if config.get("effort", effort) != effort:
                        raise ValueError("Conflicting Messages effort")
                    config["effort"] = effort
                    body["thinking"] = {"type": "adaptive"}
                    field = "max_tokens"
                else:
                    if body.get("reasoning_effort", effort) != effort:
                        raise ValueError("Conflicting Chat effort")
                    body["reasoning_effort"] = effort
                    field = "max_completion_tokens"
                requested = body.get(field)
                if path.endswith("/chat/completions") and "max_tokens" in body:
                    legacy = body.pop("max_tokens")
                    if requested is not None and requested != legacy:
                        raise ValueError("Conflicting output ceilings")
                    requested = legacy
                if requested is not None and (type(requested) is not int or requested <= 0):
                    raise ValueError("Output ceiling must be a positive integer")
                if model == LUNA and requested is not None and requested != output_cap:
                    raise ValueError("Luna Max requires its registered 32768-token output ceiling")
                limit = min(output_cap, requested) if requested is not None else output_cap
                body[field] = limit
                if path.endswith("/responses"):
                    body["store"] = False
                data = json.dumps(body, ensure_ascii=False).encode()

                # UTF-8 byte length bounds text tokenization. Add envelope/tool framing headroom.
                # Research traffic is text only. Remote or inline media have different accounting.
                def is_media(value):
                    if isinstance(value, list):
                        return any(is_media(v) for v in value)
                    if isinstance(value, dict):
                        kind = value.get("type")
                        return (
                            isinstance(kind, str)
                            and kind
                            in {
                                "image",
                                "image_url",
                                "input_image",
                                "audio",
                                "input_audio",
                                "document",
                                "input_file",
                            }
                        ) or any(is_media(v) for v in value.values())
                    return False

                if is_media(body):
                    raise ValueError("Unbudgeted attachment")
                ledger = Ledger(ledger_path)
                try:
                    key = ledger.reserve(
                        bucket, client, model, effort, len(data) + 4096, limit
                    )
                finally:
                    ledger.db.close()
            except (KeyError, TypeError, ValueError) as exc:
                audit.append({"rejected": str(exc)})
                return self.send_error(400, str(exc))
            audit.append(
                {
                    "tag": key,
                    "path": path,
                    "model": model,
                    "effort": effort,
                    "output_cap": limit,
                }
            )
            self.forward(data, key)

        def forward(self, data, key):
            import time

            seconds = max(0.1, deadline - time.monotonic()) if deadline else 100
            conn = HTTPConnection(UPSTREAM, timeout=seconds)
            try:
                headers = {
                    "content-type": "application/json",
                    "accept": self.headers.get("accept", "*/*"),
                }
                for name in ("anthropic-version", "anthropic-beta"):
                    if name in self.headers:
                        headers[name] = self.headers[name]
                if key:
                    headers["x-subroute-receipt"] = key
                conn.request(self.command, self.path, body=data, headers=headers)
                res = conn.getresponse()
                self.send_response(res.status)
                self.send_header(
                    "Content-Type", res.getheader("Content-Type", "application/json")
                )
                self.send_header("Connection", "close")
                self.end_headers()
                while chunk := res.read1(65536):
                    self.wfile.write(chunk)
                    self.wfile.flush()
            except (OSError, TimeoutError, HTTPException):
                self.close_connection = True
            finally:
                conn.close()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    try:
        follower.start()
    except BaseException:
        server.server_close()
        raise
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1", audit
    finally:
        server.shutdown()
        server.server_close()
        worker.join()
        try:
            follower.close()
        finally:
            reconcile(ledger_path, since)
