"""Pin a caller-selected Codex executable and qualify an empty parent without inference."""

import argparse
import json
import re
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

from eval.codex_server import CodexServer, cli_command, pinned_cli
from eval.luna85 import native
from eval.luna85.episode import ASK, COMMAND, GUIDE
from eval.luna85.protocol import LUNA, inspect_account, load, save, sha


def describe(executable, expected_hash, version):
    """Dry preparation only. Never execute an unverified CLI to discover its identity."""
    if not executable.is_absolute() or not re.fullmatch(r"\d+\.\d+\.\d+(?:[-.][\w.-]+)?", version):
        raise ValueError("Supply an absolute CLI path and expected version")
    path = executable.resolve(strict=True)
    if path.name.lower() not in ("codex", "codex.exe"):
        raise ValueError("Use a direct Codex executable, not a package manager shim")
    with pinned_cli(path, expected_hash):
        command = cli_command()
    return {"executable": str(path), "sha256": expected_hash, "version": version,
            "argv": [*command, "app-server", *native._startup_args(), "--listen", "stdio://"]}


@contextmanager
def selected(pin):
    """Read only a trusted local pin, and never execute arguments copied out of its file."""
    expected = load(pin)
    path = Path(expected["executable"])
    if describe(path, expected["sha256"], expected["version"]) != expected:
        raise ValueError("Launcher settings changed since pinning")
    with pinned_cli(path, expected["sha256"]):
        version = subprocess.check_output([*cli_command(), "--version"], timeout=10, text=True).strip()
        if version != "codex-cli " + expected["version"]:
            raise ValueError("Codex version mismatch")
        yield expected


class MetadataServer(CodexServer):
    """Enforce the terminal boundary on the wire, including for later refactors."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.methods = []

    def _send(self, message):
        method = message.get("method")
        if method not in {"initialize", "initialized", "config/read", "account/read",
                          "account/rateLimits/read", "model/list", "thread/start"}:
            raise PermissionError("Only startup and metadata RPCs are permitted")
        if method == "thread/start":
            p = message.get("params") or {}
            if ("thread/start" in self.methods or p.get("ephemeral") is not True
                    or p.get("model") != LUNA or p.get("allowProviderModelFallback") is not False):
                raise PermissionError("Only one fresh ephemeral parent is permitted")
        self.methods.append(method)
        super()._send(message)

    def call(self, method, params=None, timeout=25):
        reply = super().call(method, params, timeout)
        if method == "thread/start":
            if reply.get("thread", {}).get("ephemeral") is not True or reply.get("serviceTier") != "default":
                raise ValueError("Could not confirm ephemeral thread and default tier")
        return reply


def check(pin):
    with selected(pin) as runtime, tempfile.TemporaryDirectory() as tmp:
        with MetadataServer(Path(tmp), startup_args=native._startup_args()) as server:
            state = inspect_account(server)
            opened = False
            if not state["missing_routes"]:
                specs = native._tool_specs([COMMAND, GUIDE, ASK])
                native.start_parent(server, Path(tmp), specs, 30)
                opened = True
            return {**state, "version": runtime["version"], "executable_sha256": runtime["sha256"],
                    "runtime_pin_sha256": sha(pin), "methods": server.methods, "empty_parent_verified": opened,
                    "scope": "metadata_only", "turns_started": 0, "children_started": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    pin = sub.add_parser("pin", help="Write private launch settings without starting Codex")
    pin.add_argument("output", type=Path)
    pin.add_argument("--executable", type=Path, required=True)
    pin.add_argument("--sha256", required=True)
    pin.add_argument("--version", required=True)
    sub.add_parser("check").add_argument("pin", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "pin":
            save(args.output, describe(args.executable, args.sha256.lower(), args.version))
            result = {"runtime_pin_sha256": sha(args.output), "processes_started": 0}
        else:
            result = check(args.pin)
    except (ValueError, KeyError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        parser.exit(2, f"Runtime check stopped ({type(exc).__name__}). Verify local pin and CLI.\n")
    print(json.dumps(result, indent=2))
    return 0 if result.get("eligible", True) else 2


if __name__ == "__main__":
    raise SystemExit(main())
