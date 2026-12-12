import io
import json
import os
import zipfile

import pytest

from eval.codex_server import CodexError, CodexServer, cli_command, pinned_cli
from eval.luna85 import exposure, protocol, runtime


def test_pin_preparation_never_launches_and_rejects_drift(tmp_path, monkeypatch):
    binary = tmp_path / "codex.exe"
    binary.write_bytes(b"synthetic cli")
    digest = protocol.sha(binary)
    monkeypatch.setattr(runtime.subprocess, "Popen", lambda *a, **kw: pytest.fail("no process in dry run"))
    monkeypatch.setattr(runtime.native, "_startup_args", lambda: ["--disable", "apps"])
    pin = runtime.describe(binary, digest, "0.177.1")
    assert pin["argv"][0] == str(binary.resolve())
    assert pin["argv"][1:] == ["app-server", "--disable", "apps", "--listen", "stdio://"]
    path = tmp_path / "pin.json"
    protocol.save(path, pin)
    monkeypatch.setattr(runtime.native, "_startup_args", lambda: [])
    with pytest.raises(ValueError, match="settings"):
        with runtime.selected(path):
            pytest.fail()
    binary.write_bytes(b"changed")
    with pytest.raises(CodexError):
        runtime.describe(binary, digest, "0.177.1")


def test_pin_is_local_and_rechecked_on_launch(tmp_path):
    original = os.environ.get("PATH")
    file = tmp_path / "codex"
    file.write_bytes(b"one")
    with pinned_cli(file, protocol.sha(file)):
        assert cli_command() == [str(file)]
        file.write_bytes(b"two")
        with pytest.raises(CodexError, match="changed"):
            cli_command()
    assert os.environ.get("PATH") == original


def test_wire_guard_rejects_turns_even_with_valid_models(tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr(CodexServer, "_send", lambda self, message: sent.append(message["method"]))
    server = runtime.MetadataServer(tmp_path)
    request = {"method": "thread/start", "params": {"model": protocol.LUNA, "ephemeral": True,
                                                    "allowProviderModelFallback": False}}
    server._send(request)
    for method in ("turn/start", "thread/start", "thread/fork", "thread/resume", "item/tool/call", None):
        with pytest.raises(PermissionError):
            server._send(dict(request, method=method))
    assert sent == ["thread/start"]


def test_unadvertised_effort_and_privacy():
    class Fake:
        def subscription(self):
            pass

        def call(self, method, params=None):
            if method.startswith("account/"):
                return {"rateLimits": {"primary": {"usedPercent": 4, "resetsAt": 9999999999},
                                       "credits": {"hasCredits": False, "unlimited": False,
                                                   "balance": "DO_NOT_COPY"}, "spendControlReached": False}}
            if not params["cursor"]:
                return {"data": [{"model": protocol.LUNA, "supportedReasoningEfforts": [
                    {"reasoningEffort": "high"}]}], "nextCursor": "next"}
            return {"data": [{"model": protocol.ASTRA, "supportedReasoningEfforts": [
                {"reasoningEffort": "low"}]}]}

    result = protocol.inspect_account(Fake())
    assert not result["eligible"] and result["missing_routes"] == [[protocol.ASTRA, "medium"]]
    assert "DO_NOT_COPY" not in json.dumps(result)


def test_structured_history_reads_archives_and_directory_names(tmp_path):
    sample = "instance_repo__project-" + "b" * 40
    zipped = "instance_repo__project-" + "c" * 40
    plain = "instance_repo__project-" + "d" * 40
    secrets = "instance_repo__project-" + "a" * 40
    (tmp_path / sample).mkdir()
    (tmp_path / "records.jsonl").write_text(plain)
    (tmp_path / "auth.json").write_text(secrets)
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr("evidence.jsonl", json.dumps({"id": zipped}))
    (tmp_path / "archive.zip").write_bytes(data.getvalue())
    known = {sample, zipped, plain, secrets}
    found, summary = exposure.private_history({tmp_path}, known)
    assert found == {sample, zipped, plain}
    assert not summary["gaps"] and not any(t in json.dumps(summary) for t in known)
    (tmp_path / "records.jsonl").write_text("changed")
    _, updated = exposure.private_history({tmp_path}, known)
    assert updated["corpus_sha256"] != summary["corpus_sha256"]


def test_missing_and_broken_corpus_is_inconclusive(tmp_path):
    (tmp_path / "broken.zip").write_bytes(b"not a zip")
    _, summary = exposure.private_history({tmp_path, tmp_path / "absent"}, set())
    assert summary["gaps"] == {"missing_or_redirected_root": 1, "unreadable_file": 1, "missing_task_history": 1}


def test_family_and_same_base_are_checked_across_and_within_splits():
    old = "instance_repo__project-" + "a" * 40
    sibling = old + "-v1"
    near = "instance_repo__project-" + "b" * 40
    tasks = {old: {"tokens": {"x"}, "family": "one"},
             sibling: {"tokens": {"y"}, "family": "two"},
             near: {"tokens": {"x"}, "family": "three"}}
    assert exposure.compare([sibling, near], {old}, tasks) == {"prior_same_base": 1, "prior_similar": 1}
    assert exposure.compare([old, sibling], set(), tasks) == {"within_same_base": 1}
    assert exposure.compare([old], {old}, tasks) == {"prior_exact": 1}


def test_only_verified_corpus_is_exempt_and_siblings_still_count(tmp_path, monkeypatch):
    keys = ["instance_repo__project-" + c * 40 for c in "abc"]
    base = tmp_path / "swe-bench-pro-source"
    (base / ".git").mkdir(parents=True)
    v2 = base / "v2"
    (v2 / "tasks" / keys[0]).mkdir(parents=True)
    (v2 / "SHA256SUMS").write_text("fake")
    (v2 / "hard51_ids.txt").write_text("fake")
    (v2 / "assignments.json").write_text(keys[1])
    (tmp_path / "tasks" / keys[2]).mkdir(parents=True)
    monkeypatch.setattr(exposure.roster, "verify_source", lambda *_: {"task_count": 0})
    found, _ = exposure.private_history({tmp_path}, set(keys))
    assert found == set(keys)
    monkeypatch.setattr(exposure.roster, "verify_source", lambda *_: {"task_count": 642})
    monkeypatch.setattr(exposure.roster, "_load_tasks", lambda *_: [{}] * 642)
    monkeypatch.setattr(exposure, "_directory_manifest", lambda m: {m / "v2" / "tasks" / keys[0]})
    found, report = exposure.private_history({tmp_path}, set(keys))
    assert found == set(keys[1:]) and report["counts"]["verified_source_mirrors"] == 1
    (v2 / "tasks" / keys[0] / "result.json").write_text(keys[0])
    with_result, _ = exposure.private_history({tmp_path}, set(keys))
    assert with_result == set(keys)


def test_observed_history_requires_resolution_before_real_tasks():
    from eval.luna85.study import require_history

    audit = {"private_roster_sha256": "private", "checked_families": 156,
             "source_revision": exposure.roster.SOURCE_REVISION, "rules_sha256": exposure.rules_digest(),
             "private_history": {"corpus_sha256": "history", "unique_task_count": 15, "gaps": {}},
             "public_count": 15, "workload_collisions": {}, "status": "no_overlap_in_observed_history",
             "title_inventory": {"possible_exposure_unresolved": False}}
    require_history({"exposure": audit}, "private")
    for change in ({"status": "inconclusive"}, {"title_inventory": {"possible_exposure_unresolved": True}},
                   {"private_roster_sha256": "different"}, {"rules_sha256": "other"},
                   {"workload_collisions": {"prior_same_base": 1}}, {"private_history": {}}):
        with pytest.raises(ValueError):
            require_history({"exposure": {**audit, **change}}, "private")
