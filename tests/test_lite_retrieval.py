import json
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(not shutil.which("lite-skill"), reason="requires Lite Skill CLI")
def test_advisor_retrieval_is_scoped_and_checked(tmp_path):
    source = Path(__file__).resolve().parents[1] / "skills" / "advisor"
    target = tmp_path / "advisor"
    shutil.copytree(source / "knowledge", target / "knowledge")
    for directory in ("references", "examples"):
        shutil.copytree(source / directory, target / directory)
    for name in ("SKILL.md", "lite-skill.yaml"):
        shutil.copyfile(source / name, target / name)
    manifest = (target / "lite-skill.yaml").read_text(encoding="utf-8")
    ids = [line.split()[-1] for line in manifest.splitlines() if line.strip().startswith("- id:")]
    assert {"plan", "qa", "delegate", "recovery"} <= set(ids)
    command = ["lite-skill", "run", str(target), "--evidence"]
    for topic in ids:
        packet = json.loads(subprocess.check_output([*command, topic], timeout=15))
        assert packet["preflight"] == packet["completion"] == "passed"
        assert packet["evidence"]
        if topic == "plan":
            assert "--preview" in packet["evidence"]
            assert "gateway-accounting" not in packet["evidence"]
    (target / "knowledge" / "plan.md").write_text("changed", encoding="utf-8")
    assert subprocess.run([*command, "plan"], capture_output=True, timeout=15).returncode
