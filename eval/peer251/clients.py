"""Use each pinned product's supported entry point with an isolated home and a metered Subroute base."""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from .meter import ASTRA, ROOT

VENDOR = ROOT / "eval/runs/peer251"
PINS = {
    "oracle": "0a064e7b604df933f84e64f0b5a69f1b178dee78",
    "pal": "7afc7c1cc96e23992c8f105f960132c657883bb1",
    "second-opinion": "d73fea96a33821bfc75e097d832eeb421057545c",
}


def check_peer(name):
    source = VENDOR / name
    head = subprocess.check_output(
        ["git", "-C", str(source), "rev-parse", "HEAD"], text=True
    ).strip()
    dirty = subprocess.check_output(
        ["git", "-C", str(source), "status", "--porcelain", "--untracked-files=no"]
    )
    if head != PINS[name] or dirty:
        raise ValueError(f"Expected a clean pinned {name} checkout")
    return source


def child_env():
    keep = {
        "PATH",
        "PATHEXT",
        "SYSTEMROOT",
        "COMSPEC",
        "TEMP",
        "TMP",
        "WINDIR",
        "APPDATA",
        "LOCALAPPDATA",
        "USERPROFILE",
        "HOME",
        "LANG",
        "TERM",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "SYSTEMDRIVE",
    }
    return {
        **{k: v for k, v in os.environ.items() if k.upper() in keep},
        "PYTHONUTF8": "1",
        "EXPERTS_API_KEY": "",
        "NO_COLOR": "1",
        "CI": "1",
    }


class TerminalResponseError(RuntimeError):
    """A terminal failed or incomplete response must never execute partial output."""

    def __init__(self, status, reason=None, provider_id=None):
        self.status = status
        self.reason = reason if isinstance(reason, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", reason) else None
        self.provider_id = provider_id if isinstance(provider_id, str) and re.fullmatch(r"resp_[0-9a-f]{20,96}", provider_id) else None
        detail = f" ({self.reason})" if self.reason else ""
        super().__init__(f"Response {status}{detail}; no partial action was executed")


def responses(base, model, text, instruction, *, timeout=75, tools=None):
    body = {
        "model": model,
        "reasoning": {"effort": "max" if model == "gpt-6-luna" else "high"},
        "store": False,
        "stream": True,
        "input": text,
        "instructions": instruction,
    }
    if tools:
        body.update(tools=tools, tool_choice="required", parallel_tool_calls=False)
    req = urllib.request.Request(
        base + "/responses",
        data=json.dumps(body).encode(),
        headers={"content-type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as batch:
        visible = []
        for line in batch:
            if not line.startswith(b"data: {"):
                continue
            event = json.loads(line[6:])
            if event.get("type") == "response.output_text.delta":
                visible.append(event["delta"])
            if event.get("type") in {"response.incomplete", "response.failed"}:
                final = event.get("response") if isinstance(event.get("response"), dict) else {}
                status = "incomplete" if event["type"] == "response.incomplete" else "failed"
                detail = final.get("incomplete_details") if status == "incomplete" else final.get("error")
                detail = detail if isinstance(detail, dict) else {}
                raise TerminalResponseError(status, detail.get("reason") or detail.get("code"), final.get("id"))
            if event.get("type") == "response.completed":
                final = event["response"]
                if tools:
                    calls = [
                        item
                        for item in final["output"]
                        if item.get("type") == "function_call"
                    ]
                    if len(calls) != 1:
                        raise ValueError("Executor must select exactly one native tool")
                    args = json.loads(calls[0]["arguments"])
                    return json.dumps(
                        {**args, "action": calls[0]["name"]}, ensure_ascii=False
                    )
                parts = [
                    p["text"]
                    for o in final["output"]
                    if o["type"] == "message"
                    for p in o["content"]
                    if p.get("type") == "output_text"
                ]
                return "".join(parts) or "".join(visible)
    raise RuntimeError("Subroute stream did not complete")


def run(cmd, env, cwd, timeout, stdin=None):
    proc = subprocess.run(
        cmd,
        input=stdin,
        env=env,
        cwd=cwd,
        capture_output=True,
        timeout=max(1, timeout),
        encoding="utf-8",
        errors="replace",
        text=True,
    )
    if proc.returncode:
        raise RuntimeError((proc.stderr or proc.stdout)[-1200:])
    return proc.stdout


def is_review(text):
    if not isinstance(text, str) or not text.strip():
        return False
    lower = text.strip().casefold()
    if lower.startswith(
        (
            "not logged in",
            "authentication failed",
            "unable to access",
            "could not access",
        )
    ):
        return False
    return bool(
        re.search(
            r"\b(verdict|finding|findings)\b|^\s*\d+[.)]\s|\bno\s+(?:significant|major|critical)\s+(?:issues|findings)\b",
            text,
            re.IGNORECASE | re.MULTILINE,
        )
    )


def consult(
    peer,
    prompt,
    base,
    folder,
    model=ASTRA,
    *,
    deadline=None,
    workspace=None,
    decision_kind=None,
    revision=1,
):
    deadline = deadline or time.monotonic() + 95
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)

    def remaining():
        return max(0.1, deadline - time.monotonic())

    env = child_env()
    if peer == "history":
        return responses(
            base,
            model,
            prompt,
            "Review the full supplied history. Give one action and a check.",
            timeout=remaining(),
        )
    if peer == "spot":
        state = {
            "task_id": folder.name,
            "revision": str(revision),
            "goal": prompt,
            "phase": "planning",
            "constraints": ["Use only the assigned information."],
            "acceptance": ["Return a checkable next action."],
            "evidence": [],
            "decision_kind": decision_kind or "tool_choice",
        }
        path = folder / "state.json"
        path.write_text(json.dumps(state), encoding="utf-8")
        cmd = [
            sys.executable,
            str(ROOT / "skills/advisor/scripts/ask_expert.py"),
            "--question",
            "Which next action will resolve the evidence gap, and what will verify it?",
            "--state-file",
            str(path),
            "--session-file",
            str(folder / "session.json"),
            "--review-profile",
            "deep",
            *(
                [
                    "--routing",
                    "tiered",
                    "--decision-kind",
                    decision_kind,
                    "--model",
                    model,
                ]
                if decision_kind
                else ["--routing", "fixed", "--model", model]
            ),
            "--transport",
            "gateway",
            "--effort",
            "high",
            "--base-url",
            base,
            "--timeout-seconds",
            str(min(75, remaining())),
        ]
        result = json.loads(run(cmd, env, folder, remaining()))
        (folder / "client.json").write_text(
            json.dumps(result, ensure_ascii=False), encoding="utf-8"
        )
        if result.get("status") != "ok" or not result.get("advice"):
            raise RuntimeError(
                f"Spot ended with {result.get('status')}: {result.get('reason', '')}"
            )
        return result["advice"]
    source = check_peer(peer)
    if peer == "oracle":
        package = VENDOR / "vendor/node_modules/@steipete/oracle"
        if json.loads((package / "package.json").read_bytes())["version"] != "0.23.1":
            raise ValueError("Expected Oracle 0.23.1")
        home = folder / "oracle-home"
        home.mkdir(exist_ok=True)
        env.update(
            ORACLE_HOME_DIR=str(home),
            OPENAI_API_KEY="loopback-only",
            OPENAI_BASE_URL=base,
        )
        profile = "gpt-5.6"
        (home / "config.json").write_text(
            json.dumps(
                {
                    "apiBaseUrl": base,
                    "modelOverrides": {
                        profile: {"apiModel": model, "reasoning": {"effort": "high"}}
                    },
                }
            ),
            encoding="utf-8",
        )
        cmd = [
            "node",
            str(package / "dist/bin/oracle-cli.js"),
            "--engine",
            "api",
            "--model",
            profile,
            "--base-url",
            base,
            "--reasoning-effort",
            "high",
            "--search",
            "off",
            "--max-output",
            "8192",
            "--prompt",
            prompt,
        ]
        (folder / "preview.txt").write_text(
            run([*cmd, "--dry-run", "full"], env, folder, remaining()), encoding="utf-8"
        )
        answer = folder / "answer.txt"
        run([*cmd, "--wait", "--write-output", str(answer)], env, folder, remaining())
        return answer.read_text(encoding="utf-8").strip()
    if peer == "pal":
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        config = folder / "models.json"
        config.write_text(
            json.dumps(
                {
                    "models": [
                        {
                            "model_name": model,
                            "aliases": [],
                            "context_window": 128000,
                            "max_output_tokens": 8192,
                            "supports_temperature": False,
                            "default_reasoning_effort": "high",
                            "supports_function_calling": False,
                        }
                    ]
                }
            )
        )
        env.update(
            CUSTOM_API_URL=base,
            CUSTOM_API_KEY="loopback-only",
            CUSTOM_MODELS_CONFIG_PATH=str(config),
            DEFAULT_MODEL=model,
            PAL_MCP_FORCE_ENV_OVERRIDE="false",
        )

        async def ask():
            pal_python = (
                VENDOR
                / "pal-venv"
                / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            )
            params = StdioServerParameters(
                command=str(pal_python),
                args=[str(source / "server.py")],
                cwd=str(folder),
                env=env,
            )
            with (folder / "server.log").open("w", encoding="utf-8") as log:
                async with stdio_client(params, errlog=log) as (rx, tx):
                    async with ClientSession(rx, tx) as client:
                        await client.initialize()
                        result = await client.call_tool(
                            "chat",
                            {
                                "model": model,
                                "prompt": prompt,
                                "working_directory_absolute_path": str(folder),
                            },
                        )
                        if result.model_dump(by_alias=True).get("isError", False):
                            raise RuntimeError("PAL chat rejected the request")
                        return "\n".join(
                            p.text for p in result.content if hasattr(p, "text")
                        )

        return asyncio.run(asyncio.wait_for(ask(), timeout=remaining()))
    claude = shutil.which("claude.cmd") or shutil.which("claude")
    if not claude or workspace is None:
        raise ValueError(
            "second-opinion needs the Claude Code client and a public repair checkout"
        )
    auth_home = folder / "claude-home"
    auth_home.mkdir(exist_ok=True)
    env.update(
        ANTHROPIC_BASE_URL=base.removesuffix("/v1"),
        ANTHROPIC_AUTH_TOKEN="loopback-only",
        ANTHROPIC_MODEL=model,
        CLAUDE_CONFIG_DIR=str(auth_home),
        CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
        DISABLE_AUTOUPDATER="1",
        DISABLE_TELEMETRY="1",
        API_TIMEOUT_MS=str(int(remaining() * 1000)),
    )
    cmd = [
        claude,
        "-p",
        "--model",
        model,
        "--effort",
        "high",
        "--no-session-persistence",
        "--output-format",
        "json",
        "--setting-sources",
        "local",
        "--tools",
        "Read,Grep,Glob,Bash",
        "--allowedTools",
        "Read,Grep,Glob,Bash(git diff:*),Bash(git log:*),Bash(git show:*),"
        "Bash(git status:*),Bash(git branch:*),Bash(git merge-base:*)",
        "--disable-slash-commands",
        "--strict-mcp-config",
    ]
    value = json.loads(run(cmd, env, workspace, remaining(), prompt))
    if value.get("is_error") or not is_review(value.get("result")):
        raise RuntimeError("Claude Code returned no review")
    return value["result"]
