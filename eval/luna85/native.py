"""Bounded native Codex App Server parent-to-child handoff."""
from __future__ import annotations

import re
import sys
import time
from collections import deque
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from eval.codex_server import CodexServer, host_overrides  # noqa: E402
from eval.luna85 import charges  # noqa: E402


_SAFE_ERROR = re.compile(r"[^a-zA-Z0-9_.:-]+")


def _safe_error(exc: BaseException) -> str:
    """Keep exception class and a short code, never its potentially private message."""
    return _SAFE_ERROR.sub("_", type(exc).__name__)[:80] or "error"


def _usage(raw: dict) -> dict | None:
    """Translate app-server's camelCase token receipt to charges.py's strict schema."""
    if not isinstance(raw, dict):
        return None
    names = {
        "input_tokens": "inputTokens", "output_tokens": "outputTokens",
        "cached_input_tokens": "cachedInputTokens", "reasoning_output_tokens": "reasoningOutputTokens",
        "cache_write_input_tokens": "cacheWriteInputTokens",
    }
    result = {key: raw.get(value) for key, value in names.items()}
    result["cache_write_30m_tokens"] = raw.get("cacheWrite30mTokens")
    result["cache_write_12h_tokens"] = raw.get("cacheWrite12hTokens")
    # Current app-server counters expose total writes but not their TTL split. Do not
    # invent a split: a positive cache write therefore remains unpriceable.
    if result["cache_write_input_tokens"] == 0:
        result["cache_write_30m_tokens"] = 0
        result["cache_write_12h_tokens"] = 0
    return result


def _tool_specs(tools: list[dict]) -> list[dict]:
    specs = []
    for tool in tools:
        if not isinstance(tool, dict) or not all(isinstance(tool.get(k), str) for k in ("name", "description")):
            raise ValueError("invalid dynamic tool")
        if "inputSchema" not in tool:
            raise ValueError("dynamic tool requires inputSchema")
        specs.append({"type": "function", "name": tool["name"], "description": tool["description"],
                      "inputSchema": tool["inputSchema"]})
    if len({spec["name"] for spec in specs}) != len(specs):
        raise ValueError("duplicate dynamic tool")
    return specs


def _startup_args() -> list[str]:
    """Apply host isolation flags while enabling only explicit native delegation."""
    original = host_overrides()
    startup = []
    i = 0
    while i < len(original):
        if original[i] == "--disable" and i + 1 < len(original) and original[i + 1] == "multi_agent":
            i += 2
            continue
        startup.append(original[i])
        i += 1
    startup += ["--config", 'features.multi_agent=true', "--config", 'features.multi_agent_v2=false',
                "--config", 'model="gpt-6-luna"', "--config", 'model_reasoning_effort="high"',
                "--config", 'web_search="disabled"', "--config", "project_doc_max_bytes=0"]
    return startup


def _prompt(brief: str, model: str, effort: str) -> str:
    return ("You are a one-use forwarding parent. Spawn exactly one fresh, non-forked child with model "
            + model + " and reasoning effort " + effort + " using the default service tier (Fast off). "
            "Set the child's prompt to exactly the task text "
            "between the markers, without additions or edits. Do no task work and do not coach the child. "
            "Then use wait for that child only, and return only the child's final answer. Do not call any other "
            "tool and do not create another child. The child may use only the supplied dynamic tools.\n<task>\n"
            + brief + "\n</task>")


def start_parent(server, cwd, specs, timeout):
    """Open one empty parent thread. This function never submits a prompt or starts a turn."""
    parent_model, parent_effort = "gpt-6-luna", "high"
    parent = server.call("thread/start", {
        "cwd": str(cwd), "runtimeWorkspaceRoots": [str(cwd)], "ephemeral": True,
        "model": parent_model, "serviceTier": "default", "dynamicTools": specs,
        "experimentalRawEvents": True,
        "developerInstructions": "As parent, call spawnAgent exactly once with the required model and "
            "effort and the task verbatim, then wait only for that child and return its result. Do no task "
            "work or coaching. Do not call dynamic tools or any other tools. The child has only the supplied "
            "dynamic tools; shell, browser, memory, hooks, MCP and other tools are disabled.",
        "config": {"features": {"multi_agent": True, "multi_agent_v2": False,
                                  "shell_tool": False, "unified_exec": False, "hooks": False,
                                  "memories": False, "apps": False, "plugins": False},
                   "mcp_servers": {}, "web_search": "disabled", "project_doc_max_bytes": 0,
                   "approval_policy": "never", "sandbox_mode": "read-only",
                   "model": parent_model, "model_reasoning_effort": parent_effort},
        "approvalPolicy": "never", "allowProviderModelFallback": False,
        "sandbox": "read-only",
    }, timeout=min(timeout, 30))
    thread = parent.get("thread") or {}
    parent_id = thread.get("id")
    if not isinstance(parent_id, str) or not parent_id:
        raise ValueError("parent thread id missing")
    if parent.get("serviceTier") not in (None, "default"):
        raise ValueError("unexpected parent service tier")
    if thread.get("forkedFromId"):
        raise ValueError("parent unexpectedly forked")
    if thread.get("model") != parent_model:
        raise ValueError("parent model mismatch")
    if thread.get("reasoningEffort") != parent_effort:
        raise ValueError("parent effort mismatch")
    return parent_id


def run_native(cwd: Path, brief: str, model: str, effort: str, tools: list[dict], handle,
               before_dispatch: Callable[[], None], timeout: float) -> dict:
    """Run one isolated native parent and accept exactly one delegated child.

    The function returns redacted errors. It never falls back to another provider.
    """
    result = {"parent_id": None, "child_id": None, "attempt_ids": [], "receipts": [],
              "completed": False, "reconciled": False, "errors": []}
    try:
        if not isinstance(brief, str) or not isinstance(model, str) or not isinstance(effort, str):
            raise ValueError("invalid request")
        deadline = time.monotonic() + timeout
        specs = _tool_specs(tools)
        requested_cwd = Path(cwd)
        if requested_cwd.is_symlink():
            raise ValueError("working directory must not be a symlink")
        cwd = requested_cwd.resolve()
        cwd.mkdir(parents=True, exist_ok=True)
        if cwd.is_symlink() or any(cwd.iterdir()):
            raise ValueError("working directory must be a fresh empty directory")
        startup = _startup_args()
        attempts: dict[str, dict] = {}
        usage_totals: dict[str, dict] = {}
        seen_raw: set[str] = set()
        child_ids: list[str] = []
        started_threads: set[str] = set()
        spawn_calls = 0
        tool_gates: set[str] = set()
        completed_collab: set[str] = set()
        errors = result["errors"]
        parent_model, parent_effort = "gpt-6-luna", "high"
        with CodexServer(cwd, startup_args=startup) as server:
            # CodexServer.call otherwise consumes notifications that race its RPC reply.
            pending = deque()
            server._event = pending.append
            server.subscription()
            parent_id = start_parent(server, cwd, specs, timeout)
            result["parent_id"] = parent_id
            before_dispatch()
            server.call("turn/start", {"threadId": parent_id, "cwd": str(cwd), "model": parent_model,
                "effort": parent_effort, "serviceTierForTurn": "default",
                "input": [{"type": "text", "text": _prompt(brief, model, effort)}]},
                timeout=min(timeout, 30))
            parent_done = False
            child_done = False
            while not parent_done or not child_done or len(child_ids) < 1:
                if time.monotonic() >= deadline:
                    raise TimeoutError("Native job budget expired")
                event = pending.popleft() if pending else server._receive(deadline)
                method = event.get("method", "")
                params = event.get("params") or {}
                if "id" in event and method != "item/tool/call":
                    errors.append("unexpected_server_request")
                    server._send({"id": event.get("id"),
                                  "error": {"code": -32601, "message": "request disabled"}})
                    server.call("turn/interrupt", {"threadId": parent_id}, timeout=5)
                    break
                if method in ("model/rerouted", "thread/model/rerouted", "error"):
                    errors.append("rerouted_or_unmetered_retry")
                    break
                if method in ("thread/tokenUsage/updated", "thread/tokenUsageUpdated"):
                    tid = params.get("threadId")
                    if tid in (parent_id, *child_ids):
                        usage_totals[tid] = params.get("tokenUsage", {}).get("total")
                    else:
                        errors.append("unexpected_usage_thread")
                elif method in ("rawResponse/completed", "thread/rawResponse/completed"):
                    tid = params.get("threadId")
                    rid = params.get("responseId")
                    if tid in (parent_id, *child_ids) and isinstance(rid, str) and rid not in seen_raw:
                        seen_raw.add(rid)
                        attempts[rid] = {"thread_id": tid, "usage": _usage(params.get("usage"))}
                    elif isinstance(rid, str) and rid in seen_raw:
                        errors.append("duplicate_response_id")
                    else:
                        errors.append("unexpected_response_thread")
                elif method in ("item/completed", "item/started"):
                    item = params.get("item") or {}
                    owner = params.get("threadId")
                    dynamic_name = item.get("tool") or item.get("name")
                    valid_child_dynamic = (owner in child_ids and item.get("type") == "dynamicToolCall"
                                           and dynamic_name in {s["name"] for s in specs})
                    if owner in (parent_id, *child_ids) and item.get("type") in {
                            "functionCall", "commandExecution", "mcpToolCall", "subAgentActivity"}:
                        errors.append("unexpected_native_tool")
                        server.call("turn/interrupt", {"threadId": owner}, timeout=5)
                        break
                    if (owner == parent_id and item.get("type") == "dynamicToolCall") or (
                            owner in child_ids and item.get("type") == "dynamicToolCall" and not valid_child_dynamic):
                        errors.append("unexpected_dynamic_tool")
                        server.call("turn/interrupt", {"threadId": owner}, timeout=5)
                        break
                    if item.get("type") == "collabAgentToolCall" and item.get("senderThreadId") != parent_id:
                        errors.append("child_delegated")
                        break
                    if item.get("type") == "collabAgentToolCall" and item.get("senderThreadId") == parent_id:
                        tool_id = item.get("id")
                        if not isinstance(tool_id, str) or not tool_id:
                            errors.append("collab_call_id_missing")
                            server.call("turn/interrupt", {"threadId": parent_id}, timeout=5)
                            break
                        if tool_id not in tool_gates:
                            try:
                                before_dispatch()
                                tool_gates.add(tool_id)
                            except Exception as exc:
                                errors.append("before_dispatch:" + _safe_error(exc))
                                server.call("turn/interrupt", {"threadId": parent_id}, timeout=5)
                                break
                        if method == "item/started":
                            continue
                        if tool_id in completed_collab:
                            continue
                        completed_collab.add(tool_id)
                        allowed_wait = (item.get("tool") == "wait" and child_ids
                                        and (item.get("receiverThreadIds") or []) == [child_ids[0]])
                        if (item.get("status") == "failed" or
                                (item.get("tool") != "spawnAgent" and not allowed_wait)):
                            errors.append("parent_tool_or_delegation_failed")
                            server.call("turn/interrupt", {"threadId": parent_id}, timeout=5)
                            break
                        receivers = item.get("receiverThreadIds") or []
                        bad_child_dispatch = False
                        if item.get("tool") == "spawnAgent":
                            spawn_calls += 1
                            if spawn_calls != 1:
                                errors.append("extra_child")
                            if (item.get("prompt") != brief or item.get("model") != model
                                    or item.get("reasoningEffort") != effort):
                                errors.append("child_dispatch_mismatch")
                                bad_child_dispatch = True
                        for receiver in receivers:
                            if receiver not in child_ids:
                                child_ids.append(receiver)
                        if len(child_ids) != 1:
                            errors.append("extra_child")
                            for receiver in receivers:
                                server.call("turn/interrupt", {"threadId": receiver}, timeout=5)
                            server.call("turn/interrupt", {"threadId": parent_id}, timeout=5)
                            break
                        if bad_child_dispatch or spawn_calls > 1:
                            for receiver in receivers:
                                server.call("turn/interrupt", {"threadId": receiver}, timeout=5)
                            server.call("turn/interrupt", {"threadId": parent_id}, timeout=5)
                            break
                elif method == "thread/started":
                    started = (params.get("thread") or {}).get("id")
                    if isinstance(started, str):
                        started_threads.add(started)
                elif method == "item/tool/call":
                    if not child_ids or params.get("threadId") != child_ids[0]:
                        errors.append("tool_called_by_nonchild")
                        break
                    try:
                        before_dispatch()
                        name, arguments = params.get("tool"), params.get("arguments")
                        if name not in {s["name"] for s in specs} or not isinstance(arguments, dict):
                            raise ValueError("tool mismatch")
                        output = handle(name, arguments)
                        if not isinstance(output, str):
                            raise ValueError("tool output invalid")
                        server._send({"id": event.get("id"), "result": {
                            "success": True, "contentItems": [{"type": "inputText", "text": output}]}})
                    except Exception as exc:
                        errors.append("tool_failed:" + _safe_error(exc))
                        server._send({"id": event.get("id"), "result": {
                            "success": False, "contentItems": [{"type": "inputText", "text": "tool failed"}]}})
                        break
                elif method in ("turn/completed",):
                    tid = params.get("threadId")
                    if tid == parent_id:
                        parent_done = (params.get("turn") or {}).get("status") == "completed"
                        if not parent_done:
                            errors.append("parent_turn_failed")
                            break
                    elif tid in child_ids:
                        if (params.get("turn") or {}).get("status") != "completed":
                            errors.append("child_turn_failed")
                            break
                        child_done = True
            if child_ids:
                result["child_id"] = child_ids[0]
                if started_threads - {parent_id} not in (set(), {child_ids[0]}):
                    errors.append("extra_thread")
                for tid in (parent_id, child_ids[0]):
                    try:
                        read = server.call("thread/read", {"threadId": tid, "includeTurns": True},
                                           timeout=max(1, min(timeout, 15)))
                        th = read.get("thread") or {}
                        expected_model = parent_model if tid == parent_id else model
                        if th.get("model") != expected_model:
                            errors.append("thread_model_mismatch")
                        expected_effort = parent_effort if tid == parent_id else effort
                        if th.get("reasoningEffort") != expected_effort:
                            errors.append("thread_effort_mismatch")
                        if tid == child_ids[0] and th.get("forkedFromId") is not None:
                            errors.append("child_was_forked")
                        if tid == child_ids[0]:
                            turns = th.get("turns") or []
                            texts = [part.get("text") for turn in turns for item in turn.get("items", [])
                                     if item.get("type") == "userMessage" for part in item.get("content", [])
                                     if part.get("type") == "text"]
                            if texts != [brief]:
                                errors.append("child_brief_mismatch")
                    except Exception as exc:
                        errors.append("thread_read_failed:" + _safe_error(exc))
        # Reconcile only attempts attributed to parent/child. A response lacking usage
        # remains an assigned attempt and therefore keeps the estimate unknown.
        assigned = []
        receipt_rows = []
        for response_id, row in attempts.items():
            role = "parent" if row["thread_id"] == result["parent_id"] else "child"
            assigned.append(response_id)
            receipt_rows.append({"attempt_id": response_id, "response_id": response_id, "role": role,
                "model": parent_model if role == "parent" else model,
                "requested_model": parent_model if role == "parent" else model,
                "usage": row["usage"]})
        result["attempt_ids"] = assigned
        result["receipts"] = receipt_rows
        try:
            if not assigned:
                errors.append("response_ids_missing")
            reconciled = charges.total(assigned, receipt_rows)
            if reconciled["missing"] or reconciled["api_equivalent_usd"] is None:
                errors.append("usage_unreconciled")
            else:
                # Compare summed response counters to authoritative thread counters when present.
                for tid in (result["parent_id"], result["child_id"]):
                    counts = usage_totals.get(tid)
                    matching = [r["usage"] for r in receipt_rows if attempts[r["attempt_id"]]["thread_id"] == tid]
                    if not isinstance(counts, dict) or not matching:
                        errors.append("thread_usage_mismatch")
                        continue
                    keys = (("input_tokens", "inputTokens"), ("output_tokens", "outputTokens"),
                            ("cached_input_tokens", "cachedInputTokens"),
                            ("cache_write_input_tokens", "cacheWriteInputTokens"),
                            ("reasoning_output_tokens", "reasoningOutputTokens"))
                    for output_key, thread_key in keys:
                        if (sum((u or {}).get(output_key, -1) for u in matching) != counts.get(thread_key)):
                            errors.append("thread_usage_mismatch")
                            break
                    if sum((u or {}).get("input_tokens", -1) + (u or {}).get("output_tokens", -1)
                           for u in matching) != counts.get("totalTokens"):
                        errors.append("thread_usage_mismatch")
                result["reconciled"] = not errors
        except Exception:
            errors.append("receipt_reconciliation_failed")
        result["completed"] = not errors and len(child_ids) == 1 and parent_done and child_done
        return result
    except Exception as exc:
        result["errors"].append(_safe_error(exc))
        return result
