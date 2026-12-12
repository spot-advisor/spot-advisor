"""Offline fake app-server protocol fixtures for the native adapter."""
from __future__ import annotations

import queue

import pytest

from eval.luna85 import native


PARENT, CHILD = "parent-thread", "child-thread"
USAGE = {"inputTokens": 10, "outputTokens": 4, "cachedInputTokens": 0,
         "cacheWriteInputTokens": 0, "reasoningOutputTokens": 2}


class FakeServer:
    scenario = "ok"
    instance = None

    def __init__(self, cwd, startup_args=None):
        self.events = queue.Queue()
        self.calls = []
        self.started = False
        type(self).instance = self

    def subscription(self):
        return None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def call(self, method, params=None, timeout=25):
        self.calls.append((method, params or {}))
        if method == "thread/start":
            return {"thread": {"id": PARENT, "forkedFromId": None, "model": "gpt-6-luna",
                                "reasoningEffort": "high"}}
        if method == "turn/start":
            self._events()
            return {"turn": {"id": "parent-turn"}}
        if method == "thread/read":
            tid = (params or {}).get("threadId")
            turns = [{"effort": "high", "items": [{"type": "userMessage", "content": [
                {"type": "text", "text": "exact brief"}]}]}] if tid == CHILD else []
            child_model = "gpt-6-astra" if self.scenario == "rerouted" else "gpt-6.2-sol"
            return {"thread": {"id": tid, "model": child_model if tid == CHILD else "gpt-6-luna",
                                "reasoningEffort": "low" if self.scenario == "rerouted" and tid == CHILD else
                                                   "medium" if tid == CHILD else "high",
                                "forkedFromId": None, "turns": turns}}
        return {}

    def _events(self):
        if self.scenario == "timeout":
            return
        child_ids = [CHILD, "second-child"] if self.scenario == "extra" else [CHILD]
        items = [
            {"method": "thread/started", "params": {"thread": {"id": CHILD, "forkedFromId": None}}},
            {"method": "item/started", "params": {"threadId": PARENT, "item": {
                "id": "spawn-call", "type": "collabAgentToolCall", "senderThreadId": PARENT,
                "receiverThreadIds": [], "tool": "spawnAgent", "status": "inProgress"}}},
            {"method": "item/started", "params": {"threadId": CHILD, "item": {
                "id": "dynamic-call", "type": "dynamicToolCall", "tool": "lookup", "status": "inProgress"}}},
            {"method": "item/completed", "params": {"threadId": PARENT, "item": {
                "id": "spawn-call", "type": "collabAgentToolCall", "senderThreadId": PARENT,
                "receiverThreadIds": child_ids,
                "tool": "spawnAgent", "status": "completed", "prompt": "exact brief",
                "model": "gpt-6.2-sol", "reasoningEffort": "medium"}}},
        ]
        if self.scenario == "failed":
            items[3]["params"]["item"]["status"] = "failed"
        if self.scenario == "extra":
            items.append({"method": "item/completed", "params": {"threadId": PARENT, "item": {
                "id": "spawn-second", "type": "collabAgentToolCall", "senderThreadId": PARENT,
                "receiverThreadIds": ["second-child"], "tool": "spawnAgent", "status": "completed",
                "prompt": "exact brief", "model": "gpt-6.2-sol", "reasoningEffort": "medium"}}})
        else:
            items.append({"method": "item/completed", "params": {"threadId": PARENT, "item": {
                "id": "wait-call", "type": "collabAgentToolCall", "senderThreadId": PARENT,
                "receiverThreadIds": [CHILD], "tool": "wait", "status": "completed"}}})
        if self.scenario == "blocked":
            items.append({"method": "item/tool/call", "id": 55, "params": {
                "threadId": PARENT, "tool": "lookup", "arguments": {"key": "x"}}})
        else:
            items.extend([
                {"method": "item/tool/call", "id": 55, "params": {
                    "threadId": CHILD, "callId": "call-1", "tool": "lookup", "arguments": {"key": "x"}}},
                {"method": "rawResponse/completed", "params": {
                    "threadId": PARENT, "responseId": "resp-p", "usage": USAGE}},
                {"method": "rawResponse/completed", "params": {
                    "threadId": CHILD, "responseId": "resp-c", "usage": None if self.scenario == "missing" else USAGE}},
                *[{"method": "thread/tokenUsage/updated", "params": {"threadId": tid, "tokenUsage": {
                    "total": {"inputTokens": 10, "outputTokens": 4, "cachedInputTokens": 0,
                              "cacheWriteInputTokens": 0, "reasoningOutputTokens": 2,
                              "totalTokens": 14}}}}
                  for tid in (PARENT, CHILD)],
                {"method": "turn/completed", "params": {"threadId": CHILD, "turn": {"status": "completed"}}},
                {"method": "turn/completed", "params": {"threadId": PARENT, "turn": {"status": "completed"}}},
            ])
        for item in items:
            self.events.put(item)

    def _receive(self, deadline):
        try:
            return self.events.get(timeout=max(0, deadline - __import__("time").monotonic()))
        except queue.Empty as exc:
            raise TimeoutError("timeout fixture") from exc

    def _send(self, message):
        self.calls.append(("response", message))


def run(monkeypatch, tmp_path, scenario="ok", gate=None):
    FakeServer.scenario = scenario
    monkeypatch.setattr(native, "CodexServer", FakeServer)
    seen = []

    def before():
        seen.append("gate")
        if gate:
            gate()

    result = native.run_native(tmp_path, "exact brief", "gpt-6.2-sol", "medium",
        [{"name": "lookup", "description": "look up fixture", "inputSchema": {"type": "object"}}],
        lambda name, args: '{"value":"fixture"}', before, 0.2)
    return result, seen


def test_native_success_reconciles_parent_child_receipts_and_runs_gate(monkeypatch, tmp_path):
    result, seen = run(monkeypatch, tmp_path)
    assert result["completed"] is True
    assert result["reconciled"] is True
    assert result["parent_id"] == PARENT and result["child_id"] == CHILD
    assert {row["role"] for row in result["receipts"]} == {"parent", "child"}
    assert len(result["attempt_ids"]) == 2
    assert len(seen) == 4  # parent dispatch, spawn, child tool, and wait
    thread_start = next(p for method, p in FakeServer.instance.calls if method == "thread/start")
    turn_start = next(p for method, p in FakeServer.instance.calls if method == "turn/start")
    assert thread_start["model"] == "gpt-6-luna"
    assert turn_start["model"] == "gpt-6-luna" and turn_start["effort"] == "high"
    assert "gpt-6.2-sol" in turn_start["input"][0]["text"]
    assert 'model_reasoning_effort="high"' in native._startup_args()


def test_native_blocks_parent_tool_call_and_returns_without_completion(monkeypatch, tmp_path):
    result, _ = run(monkeypatch, tmp_path, "blocked")
    assert result["completed"] is False
    assert "tool_called_by_nonchild" in result["errors"]
    assert result["reconciled"] is False


def test_native_extra_child_fails_closed(monkeypatch, tmp_path):
    result, _ = run(monkeypatch, tmp_path, "extra")
    assert result["completed"] is False
    assert "extra_child" in result["errors"]


def test_native_timeout_is_redacted_and_unreconciled(monkeypatch, tmp_path):
    result, _ = run(monkeypatch, tmp_path, "timeout")
    assert result["completed"] is False
    assert result["reconciled"] is False
    assert result["errors"] == ["TimeoutError"]


def test_native_missing_usage_remains_unknown(monkeypatch, tmp_path):
    result, _ = run(monkeypatch, tmp_path, "missing")
    assert result["completed"] is False
    assert result["reconciled"] is False
    assert "usage_unreconciled" in result["errors"]


def test_native_failed_delegation_fails_closed(monkeypatch, tmp_path):
    result, _ = run(monkeypatch, tmp_path, "failed")
    assert result["completed"] is False
    assert result["reconciled"] is False
    assert "parent_tool_or_delegation_failed" in result["errors"]


def test_native_rejects_actual_child_model_and_effort_mismatch(monkeypatch, tmp_path):
    result, _ = run(monkeypatch, tmp_path, "rerouted")
    assert result["completed"] is False
    assert result["reconciled"] is False
    assert "thread_model_mismatch" in result["errors"]
    assert "thread_effort_mismatch" in result["errors"]


def test_native_dispatch_gate_failure_is_redacted(monkeypatch, tmp_path):
    calls = []

    def fail_on_second():
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("private child args")

    result, seen = run(monkeypatch, tmp_path, gate=fail_on_second)
    assert result["completed"] is False
    assert "before_dispatch:RuntimeError" in result["errors"]
    assert "response_ids_missing" in result["errors"]
    assert "private" not in str(result)
    assert seen == ["gate", "gate"]


def test_native_gate_failure_prevents_model_turn(monkeypatch, tmp_path):
    def fail():
        raise RuntimeError("private path, prompt, and token payload")

    result, seen = run(monkeypatch, tmp_path, gate=fail)
    assert result["completed"] is False
    assert result["errors"] == ["RuntimeError"]
    assert "private" not in str(result)
    assert seen == ["gate"]
