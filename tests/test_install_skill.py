"""Tests for the Spot Advisor skill installer."""

import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.install_skill import install


def _make_source(root):
    source = root / "source" / "advisor"
    (source / "scripts").mkdir(parents=True)
    (source / "references").mkdir()
    (source / "SKILL.md").write_text("# advisor\n", encoding="utf-8")
    (source / "scripts" / "ask_expert.py").write_text(
        "print('advisor')\n", encoding="utf-8"
    )
    (source / "references" / "notes.md").write_text("notes\n", encoding="utf-8")
    (source / "__pycache__").mkdir()
    (source / "__pycache__" / "ask_expert.pyc").write_bytes(b"\x00")
    return source


def _spy_on_writes(monkeypatch):
    calls = []
    original_copytree = shutil.copytree
    original_rename = Path.rename

    def spy_copytree(*args, **kwargs):
        calls.append("copytree")
        return original_copytree(*args, **kwargs)

    def spy_rename(self, target):
        calls.append("rename")
        return original_rename(self, target)

    monkeypatch.setattr(shutil, "copytree", spy_copytree)
    monkeypatch.setattr(Path, "rename", spy_rename)
    return calls


def test_fresh_unchanged_and_changed_installs(tmp_path, monkeypatch):
    source = _make_source(tmp_path)
    destination = tmp_path / "skills" / "advisor"

    fresh = install(destination, source)
    assert fresh["previous"] is None
    assert Path(fresh["installed"]) == destination
    assert (destination / "SKILL.md").read_text(encoding="utf-8") == "# advisor\n"
    assert (destination / "references" / "notes.md").is_file()
    assert not (destination / "__pycache__").exists()

    calls = _spy_on_writes(monkeypatch)
    unchanged = install(destination, source)
    assert calls == []
    assert unchanged["previous"] is None
    assert not (tmp_path / "advisor-backups").exists()
    assert list(destination.parent.glob(".install-advisor-*")) == []

    (destination / "SKILL.md").write_text("# edited\n", encoding="utf-8")
    (destination / "extra.md").write_text("extra\n", encoding="utf-8")
    changed = install(destination, source)
    assert "copytree" in calls
    assert "rename" in calls
    backup = Path(changed["previous"])
    assert backup.is_dir()
    assert (backup / "SKILL.md").read_text(encoding="utf-8") == "# edited\n"
    assert (backup / "extra.md").is_file()
    assert (destination / "SKILL.md").read_text(encoding="utf-8") == "# advisor\n"
    assert not (destination / "extra.md").exists()


def test_symlinked_entry_falls_back_to_a_normal_install(tmp_path, monkeypatch):
    source = _make_source(tmp_path)
    destination = tmp_path / "skills" / "advisor"
    install(destination, source)
    link = destination / "scripts" / "linked.py"
    try:
        link.symlink_to(source / "SKILL.md")
    except OSError as error:
        pytest.skip(f"symlinks unavailable: {error}")

    calls = _spy_on_writes(monkeypatch)
    result = install(destination, source)
    assert "copytree" in calls
    assert result["previous"] is not None
    assert not link.exists()
