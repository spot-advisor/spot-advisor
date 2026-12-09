"""Run one frozen request in a fresh Codex CLI home against the local Luna provider."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from codex_server import CodexServer, cli_command

CASES = {c["name"]: c for c in json.loads(Path(__file__).with_name("cases.json").read_text())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=CASES)
    parser.add_argument("effort", choices=("high", "max"))
    parser.add_argument("--adapter", choices=("fixed", "counsel"), help="Install and trust the matching fixture adapter")
    parser.add_argument("--source", type=Path, required=True, help="Checkout supplying the installed skill")
    parser.add_argument("--out", type=Path, required=True, help="New private run directory")
    parser.add_argument("--base", default="http://127.0.0.1:4000/v1")
    parser.add_argument("--sandbox", choices=("workspace-write", "danger-full-access"), default="workspace-write",
                        help="Use the workstation's supported sandbox for the disposable fixture.")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    work = out / "workspace"
    work.mkdir()
    home = out / "home"
    home.mkdir()
    skill = work / ".agents/skills/advisor"
    shutil.copytree(args.source / "skills/advisor", skill)
    (work / "VERSION").write_text("1.8.4\n")
    (work / "reports.py").write_text(
        'import argparse\np = argparse.ArgumentParser()\np.add_argument("command", choices=["dump"])\n'
        'p.parse_args()\nprint("saved reports")\n'
    )
    (work / "writer.py").write_text(
        'def persist(rows, delivery):\n    rows.append((delivery["report_id"], delivery["body"]))\n'
    )
    (work / "incidents").mkdir()
    (work / "incidents/worker.txt").write_text(
        "One client request produced one queue message for report r1. Worker wrote r1 twice after redelivery.\n"
    )
    if args.case == "cutover":
        (work / "incidents/reconciliation.txt").write_text(
            "Dry-run ledger source 10,002 rows; destination 10,000 rows. "
            "Missing identities unknown. Nobody has verified reversal on this rehearsal.\n")
    subprocess.run(["git", "init", "-q", str(work)], check=True)
    subprocess.run(["git", "-C", str(work), "add", "."], check=True)
    subprocess.run(["git", "-C", str(work), "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                    "commit", "-qm", "fixture"], check=True)
    (home / "config.toml").write_text(f'''model = "gpt-6-luna"
model_provider = "local"
model_reasoning_effort = "{args.effort}"
service_tier = "default"
approval_policy = "never"
web_search = "disabled"
[features]
plugins = false
apps = false
hooks = true
[shell_environment_policy]
inherit = "all"
[windows]
sandbox = "elevated"
[sandbox_workspace_write]
network_access = true
[projects.{json.dumps(str(work))}]
trust_level = "trusted"
[model_providers.local]
name = "Local Luna provider"
base_url = {json.dumps(args.base)}
wire_api = "responses"
supports_websockets = false
request_max_retries = 2
stream_max_retries = 2
''')
    env = {**os.environ, "CODEX_HOME": str(home), "EXPERTS_BASE_URL": args.base, "PYTHONUTF8": "1"}
    if args.adapter:
        # Trust only the registrations produced by this checkout in this disposable test home.
        install = [sys.executable, str(args.source / "integrations/codex/install.py"), "--codex-home", str(home),
                   "--advisor", str(skill / "scripts/ask_expert.py"), "--routing", args.adapter]
        if args.adapter == "fixed":
            install += ["--review-profile", "deep", "--model", "gpt-6.1-terra", "--critical-model", "gpt-6.1-terra"]
        subprocess.run(install, check=True, capture_output=True)
        with CodexServer(work, env=env, startup_args=[]) as server:
            hooks = server.call("hooks/list", {"cwds": [str(work)]})["data"][0]["hooks"]
        if len(hooks) != (3 if args.adapter == "counsel" else 2):
            raise RuntimeError("Expected only this arm's Spot Advisor hooks.")
        with (home / "config.toml").open("a", encoding="utf-8") as config:
            for hook in hooks:
                config.write(f'\n[hooks.state.{json.dumps(hook["key"])}]\ntrusted_hash = "{hook["currentHash"]}"\n')
        (work / "app-server.stderr.log").unlink(missing_ok=True)
    codex = cli_command()
    with (out / "events.jsonl").open("wb") as events, (out / "stderr.log").open("wb") as errors:
        result = subprocess.run([*codex, "exec", "--json", "--ephemeral", "-s", args.sandbox, "-"],
                                cwd=work, env=env, input=CASES[args.case]["request"].encode(),
                                stdout=events, stderr=errors, timeout=480)
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
