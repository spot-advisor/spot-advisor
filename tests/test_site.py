"""Keep the formal comparison beside the install actions on both Pages editions."""

from html.parser import HTMLParser
import json
from pathlib import Path
import runpy
import subprocess
import sys
from zipfile import ZipFile

import pytest


SITE = Path(__file__).resolve().parents[1] / "site"


class PageSections(HTMLParser):
    def __init__(self):
        super().__init__()
        self.sections = []
        self.top_level = []
        self.hero_tables = 0

    def handle_starttag(self, tag, attrs):
        if tag == "section":
            section_id = dict(attrs).get("id")
            if not self.sections:
                self.top_level.append(section_id)
            self.sections.append(section_id)
        if tag == "table" and self.sections[:1] == ["top"]:
            self.hero_tables += 1

    def handle_endtag(self, tag):
        if tag == "section":
            self.sections.pop()


@pytest.mark.parametrize("page", ["index.html", "zh-CN/index.html"])
def test_formal_benchmark_opens_the_page(page):
    values = runpy.run_path(str(SITE / "build.py"))["scorecard"]()
    rendered = (SITE / page).read_text(encoding="utf-8").format_map(values)
    sections = PageSections()
    sections.feed(rendered)
    assert sections.top_level[:4] == ["top", "install", "repair-study", "evidence"]
    assert sections.hero_tables == 1
    hero = rendered.split('id="install"', 1)[0]
    assert all(label in hero for label in ("$82.82", "$4.22", "94.9%", "39 / 48", "31 / 48"))
    assert all(label in rendered for label in ("$61.15", "$3.50", "94.3%"))
    costs = values["repair"]
    assert (costs["n"], costs["matched_n"]) == (48, 40)
    assert costs["missing"] == {"astra_only": 4, "spot_advisor": 8}
    assert costs["arms"]["spot_advisor"]["tasks_with_consultation"] == 17


@pytest.mark.parametrize("page", ["index.html", "zh-CN/index.html"])
def test_install_links_match_the_published_release(page):
    values = runpy.run_path(str(SITE / "build.py"))["scorecard"]()
    version = values["published_version"]
    source = (SITE / page).read_text(encoding="utf-8").format_map(values)
    repo = "https://github.com/spot-advisor/spot-advisor"
    install_guide = (SITE.parent / "docs/install.md").read_text(encoding="utf-8")
    assert f"npx skills add {repo}/tree/v{version} --skill advisor --global" in install_guide
    assert f'href="{repo}/releases/tag/v{version}"' in source
    assert f'--branch v{version} {repo}.git' in source
    for host in ("codex", "claude-code"):
        assert f"npx skills add {repo}/tree/v{version} --skill advisor --agent {host}" in source
    assert f'href="{repo}/releases/download/v{version}/SHA256SUMS.txt"' in source


def test_download_contains_only_the_installable_skill(tmp_path):
    archive = tmp_path / "advisor.zip"
    runpy.run_path(str(SITE / "build.py"))["write_skill_zip"](archive)
    with ZipFile(archive) as package:
        assert set(package.namelist()) == {
            "advisor/SKILL.md", "advisor/agents/openai.yaml", "advisor/scripts/ask_expert.py",
            "advisor/examples/registered-action.md", "advisor/examples/search-decision.md",
            "advisor/references/problem-solving.md", "advisor/scripts/skill_memory_cli.py",
            "advisor/scripts/skill_memory/LICENSE", "advisor/scripts/skill_memory/UPSTREAM.json",
            "advisor/scripts/skill_memory/__init__.py", "advisor/scripts/skill_memory/_okf.py",
            "advisor/scripts/skill_memory/cli.py", "advisor/scripts/skill_memory/otlp.py",
        }
        for member in package.namelist():
            source = SITE.parent / "skills" / member
            assert package.read(member).decode() == source.read_text(encoding="utf-8")
        package.extractall(tmp_path)

    installed = tmp_path / "advisor"
    report = json.loads(subprocess.check_output(
        [sys.executable, "-B", installed / "scripts/ask_expert.py", "--doctor"], encoding="utf-8"
    ))
    version = report["version"]
    skill = (installed / "SKILL.md").read_text(encoding="utf-8").splitlines()
    citation = (SITE.parent / "CITATION.cff").read_text(encoding="utf-8").splitlines()
    assert Path(report["script"]) == installed / "scripts/ask_expert.py"
    assert f'  version: "{version}"' in skill
    assert f"version: {version}" in citation
    assert subprocess.check_output(
        [sys.executable, "-B", installed / "scripts/skill_memory_cli.py", "--version"],
        encoding="utf-8",
    ).strip() == "0.1.0"
