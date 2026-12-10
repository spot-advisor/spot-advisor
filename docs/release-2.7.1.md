# Spot Advisor v2.7.1

This stable release brings together the v3 problem-solving workflow and Second Brain for Agent Skills. Advisor can propose a different approach when a local check disproves an assumption. Spot Advisor can also learn a verified predispatch session-lock recovery and apply it on a later invocation. The [2.7.0 source notes](release-2.7.0.md) describe the earlier development pilot.

Skill Memory is opt-in per workspace. The existing session journal remains authoritative when a request may have reached the provider. The ZIP contains the skill, the pinned Memory package, its license and provenance, and the maintenance CLI. Telemetry stays local until explicitly exported. [Skill Memory quickstart](skill-memory.md)

## Install from this checkout

Use Git and Python 3.10 or newer. In PowerShell, install to the user skill folder your host discovers. The installer backs up an existing copy.

    $skill = Join-Path $env:USERPROFILE '.agents/skills/advisor'
    python scripts/install_skill.py $skill
    python (Join-Path $skill 'scripts/ask_expert.py') --doctor
    python (Join-Path $skill 'scripts/skill_memory_cli.py') --version

In a fresh session, expect the doctor report to identify the installed script, version 2.7.1 and the v3 default. Expect the memory CLI to print 0.1.0. If a different version appears, check the script path and the host's active skills directory. To roll back, rerun the installer with --restore-from and the printed backup path. [Other host paths](install.md#1-install-the-skill)

## Verify an offline ZIP

    python -B site/build.py
    python -m pip install "opentelemetry-proto>=1.41,<2"
    python -B demo/skill_memory_smoke.py --archive site/dist/advisor.zip

Use the trusted ZIP produced by the first command. The demo extracts it into a temporary directory, exercises the installed caller with real lock contention and a simulated provider, and verifies explicit OpenTelemetry export to loopback. The three dispatch counts should be 0, 1, and 1. The training and fresh recovery runs should share a lesson ID. An omitted package file or failed guard causes a nonzero exit.

Download [advisor.zip](https://github.com/spot-advisor/spot-advisor/releases/download/v2.7.1/advisor.zip) and verify its SHA-256 against [SHA256SUMS.txt](https://github.com/spot-advisor/spot-advisor/releases/download/v2.7.1/SHA256SUMS.txt). [GitHub release](https://github.com/spot-advisor/spot-advisor/releases/tag/v2.7.1)
