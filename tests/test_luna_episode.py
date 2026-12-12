"""Use a scripted child at the native boundary. No live turns or advice requests."""

import shutil
import subprocess

import pytest

from eval.luna85 import child_cases, episode, native, protocol


@pytest.mark.parametrize("case", ["expiry-boundary", "resume-export"])
def test_scripted_worker_cannot_earn_a_model_result(tmp_path, monkeypatch, case):
    if not shutil.which("docker") or subprocess.run(
            ["docker", "image", "inspect", child_cases.CASES[case].image], capture_output=True).returncode:
        pytest.skip("Offline Docker fixture image unavailable")
    cell = next(c for c in protocol.schedule("pilot") if c["family"] == case and c["arm"] == "spot_advisor")
    cell["revision"] = "simulation"
    monkeypatch.setattr(episode, "require_budget", lambda: None)

    def no_turn(host, brief, model, effort, specs, tools, guard, timeout):
        assert {s["name"] for s in specs} == {"workspace", "advisor_guide", "spot_advisor"}
        assert "Spot Advisor" in tools("advisor_guide", {})
        assert "grader" not in brief
        commands = (["python -B export.py", "python -B export.py"] if case == "resume-export"
                    else ["cat > core.py <<'PY'\n" + child_cases._EXPIRY_REFERENCE + "\nPY", "python -B check.py"])
        for command in commands:
            result = tools("workspace", {"command": command})
            assert result.startswith("Exit 0"), result
        return {"parent_id": "fake-p", "child_id": "fake-c", "attempt_ids": [], "receipts": [],
                "completed": True, "reconciled": False}

    monkeypatch.setattr(native, "run_native", no_turn)
    result = episode.run_cell(cell, child_cases.CASES[case], tmp_path)
    assert result["accepted"] and not result["reconciled"]
    assert not result["advice_usable"] and not result["receipts"]
    assert len(result["events"]) == 3
