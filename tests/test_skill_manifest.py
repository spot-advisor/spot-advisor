"""Checks for the advisor skill manifest and the Student workflow text."""
import hashlib
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "advisor"
MANIFEST = SKILL / "lite-skill.yaml"
REGISTRY_README = ROOT.parent / "agents-md" / "README.md"


def _manifest_text():
    return MANIFEST.read_text(encoding="utf-8")


def _sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_manifest_hashes_match_skill_files():
    entries = re.findall(r"\n    ((?:knowledge/)?[A-Za-z0-9_./-]+\.md): ([0-9a-f]{64})", _manifest_text())
    assert entries
    for relative, digest in entries:
        target = SKILL / relative
        assert target.is_file(), relative
        assert _sha256(target) == digest, relative


def test_manifest_evidence_ranges_are_inside_their_files():
    blocks = re.findall(
        r"- id: ([A-Za-z0-9_-]+)\n    path: ([A-Za-z0-9_./-]+)\n    start_line: (\d+)\n    end_line: (\d+)",
        _manifest_text(),
    )
    assert blocks
    for evidence_id, relative, start, end in blocks:
        lines = (SKILL / relative).read_text(encoding="utf-8").split("\n")
        assert 1 <= int(start) <= int(end) <= len(lines), evidence_id


def test_manifest_and_topics_agree_on_student_workflow_range():
    manifest = re.search(
        r"- id: student-workflow\n    path: knowledge/guide\.md\n    start_line: (\d+)\n    end_line: (\d+)",
        _manifest_text(),
    )
    assert manifest
    topics = (SKILL / "knowledge" / "index.md").read_text(encoding="utf-8")
    assert "student-workflow" in topics
    assert "%s\u2013%s" % (manifest.group(1), manifest.group(2)) in topics


def test_student_workflow_section_is_present_in_the_guide():
    guide = (SKILL / "knowledge" / "guide.md").read_text(encoding="utf-8")
    assert "### Student workflow hosts" in guide
    for phrase in (
        "Only Luna or Terra orchestrates",
        "Luna tier for three slots",
        "fresh native Luna high worker only when the user authorized it",
        "named native Astra is the teacher and the final reviewer",
        "Terra and Sol work as specialists only where the host allows them",
        "do not substitute another model and do not duplicate the work",
        "Keep every review and safety gate",
        "`agents-md`",
        "`lite-skill`",
        "Second Brain",
        "Codex Orchestrator",
        "Offload",
    ):
        assert phrase in guide, phrase


def test_public_readme_labels_the_student_diagram_as_an_external_workflow():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "## Student workflow on a coding workstation" in readme
    assert "external user workflow" in readme
    assert "not** the internal Spot Advisor identity" in readme
    diagram = re.search(r"```text\n(.*?)```\n", readme[readme.index("## Student workflow on a coding workstation") :], re.S)
    assert diagram
    block = diagram.group(1)
    assert "Astra 6.3" in block
    assert "Student Memory" in block
    assert "Luna / Terra \u2014 Orchestrator" in block


def test_public_readme_diagram_matches_the_registry_copy():
    if not REGISTRY_README.is_file():
        pytest.skip("agents-md registry checkout is not available")
    source = REGISTRY_README.read_text(encoding="utf-8")
    canonical = re.search(r"## Student .*?\n\n```text\n(.*?)```\n", source, re.S)
    assert canonical
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    published = re.search(
        r"```text\n(.*?)```\n", readme[readme.index("## Student workflow on a coding workstation") :], re.S
    )
    assert published
    assert published.group(1) == canonical.group(1)
