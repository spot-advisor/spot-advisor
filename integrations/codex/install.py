"""Install the optional Spot Advisor hooks in the selected Codex home."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


MATCHER = ("^(Bash|PowerShell|exec_command|shell_command|apply_patch|Edit|Write|"
           "mcp__node_repl__js|mcp__filesystem__.*(?:write|edit|move|create|delete).*)$")


def atomic_write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(data)
        except BaseException:
            f.close()
            temp.unlink()
            raise
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def install(home, advisor, review_profile=None, routing=None, model=None, critical_model=None, advisor_only=False):
    if not advisor.is_file():
        raise ValueError("Supply the installed ask_expert.py with --advisor.")
    path = home / "hooks.json"
    before = path.read_bytes() if path.exists() else None
    config = json.loads(before) if before is not None else {}
    hooks = config.setdefault("hooks", {})
    if advisor_only:
        if routing not in (None, "counsel"):
            raise ValueError("--advisor-only requires counsel routing.")
        routing = "counsel"
        hooks = config["hooks"] = {}
    root = home / "hooks" / "spot_advisor"
    settings_path = root / "settings.json"
    settings = json.loads(settings_path.read_bytes()) if settings_path.exists() else {}
    if not settings_path.exists() and routing is None and not (model or critical_model or review_profile == "legacy"):
        routing = "counsel"
    if routing == "counsel":
        if model or critical_model or review_profile == "legacy":
            raise ValueError("Counsel selects model and effort from decision kind; use a pooled review profile.")
        if settings and settings.get("routing") != "counsel":
            settings["previous_settings"] = settings.copy()
        settings.pop("model", None)
        settings.pop("critical_model", None)
        review_profile = review_profile or settings.get("review_profile") or "deep"
    settings["advisor"] = str(advisor.resolve())
    if review_profile is not None:
        settings["review_profile"] = None if review_profile == "legacy" else review_profile
    if routing is not None:
        settings["routing"] = routing
    if settings.get("routing") == "counsel" and (model or critical_model or review_profile == "legacy"):
        raise ValueError("Select --routing fixed when pinning a model or switching to legacy reviews.")
    if model is not None:
        settings["model"] = model
    if critical_model is not None:
        settings["critical_model"] = critical_model
    script = root / "review_gate.py"
    async_script = root / "async_review.py"
    command = subprocess.list2cmdline([sys.executable, str(script), "hook"]) if os.name == "nt" else None
    previous_command = command
    launcher = None
    if os.name == "nt" and command.startswith('"'):
        # Codex can run the handler under PowerShell. A quoted executable in command position
        # is a string there. A -File entry also preserves the original hook JSON on stdin.
        def literal(path):
            return "'" + str(path).replace("'", "''") + "'"
        launcher = (f"& {literal(sys.executable)} -X utf8 {literal(script)} hook\nexit $LASTEXITCODE\n").encode("utf-8-sig")
        command = subprocess.list2cmdline(["powershell.exe", "-NoProfile", "-NonInteractive",
                                           "-File", str(root / "run-hook.ps1")])
    if command is None:
        import shlex
        command = shlex.join([sys.executable, str(script), "hook"])
    events = [("PreToolUse", "Spot Advisor plan review"), ("Stop", "Spot Advisor final QA")]
    if settings.get("routing") == "counsel":
        events.append(("UserPromptSubmit", "Spot Advisor consultation context"))
    for event, title in events:
        groups = hooks.setdefault(event, [])
        handler = {"type": "command", "command": command, "timeout": 30 if settings.get("review_profile") else 10,
                   "statusMessage": title}
        group = {"hooks": [handler]}
        if event == "PreToolUse":
            group["matcher"] = MATCHER
        if group not in groups:
            prior = [{**group, "hooks": [{**handler, "command": cmd, "timeout": seconds}]}
                     for cmd in (command, previous_command) if cmd for seconds in (10, 30)]
            match = next((i for i, item in enumerate(groups) if item in prior), None)
            if match is not None:
                groups[match] = group
                continue
            if any(h.get("statusMessage") == title for g in groups for h in g["hooks"]):
                raise ValueError(f"Conflicting existing {title} registration. Inspect {path}.")
            groups.append(group)
    root.mkdir(parents=True, exist_ok=True)
    script_bytes = Path(__file__).with_name("review_gate.py").read_bytes()
    async_script_bytes = Path(__file__).with_name("async_review.py").read_bytes()
    if advisor_only and any((
        before is not None and config != json.loads(before),
        settings_path.is_file() and settings != json.loads(settings_path.read_bytes()),
        script.is_file() and script.read_bytes() != script_bytes,
        async_script.is_file() and async_script.read_bytes() != async_script_bytes,
        launcher and (root / "run-hook.ps1").is_file() and (root / "run-hook.ps1").read_bytes() != launcher,
    )):
        backups = root / "backups"
        backups.mkdir(exist_ok=True)
        backup = Path(tempfile.mkdtemp(prefix="before-advisor-only-", dir=backups))
        for source in (path, settings_path, script, async_script, root / "run-hook.ps1"):
            if source.is_file():
                shutil.copy2(source, backup / source.name)
        print(f"Saved previous configuration to {backup}")
    if before is not None and not (root / "hooks.before-install.json").exists():
        (root / "hooks.before-install.json").write_bytes(before)
    atomic_write(script, script_bytes)
    atomic_write(async_script, async_script_bytes)
    if launcher:
        atomic_write(root / "run-hook.ps1", launcher)
    atomic_write(settings_path, json.dumps(settings).encode())
    if before is None or config != json.loads(before):
        atomic_write(path, (json.dumps(config, indent=2) + "\n").encode())
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex-home", type=Path, default=Path(os.getenv("CODEX_HOME") or Path.home() / ".codex"))
    parser.add_argument("--advisor", type=Path, default=Path.home() / ".agents/skills/advisor/scripts/ask_expert.py")
    parser.add_argument("--review-profile", choices=("deep", "balanced", "legacy"),
                        help="Opt in to quiet reviews. Legacy uses the original plan and QA gates.")
    parser.add_argument("--routing", choices=("fixed", "tiered", "counsel"), help="Model policy for profiled reviews.")
    parser.add_argument("--advisor-only", action="store_true",
                        help="Replace all user-level hook registrations with the three counsel hooks.")
    parser.add_argument("--model", help="Exact advisor model for this host.")
    parser.add_argument("--critical-model", help="Exact model required for critical review receipts.")
    args = parser.parse_args()
    print(install(args.codex_home.resolve(), args.advisor, args.review_profile, args.routing,
                  args.model, args.critical_model, args.advisor_only))
    print("Review the installed script and trust its Spot Advisor registrations in Codex /hooks.")
