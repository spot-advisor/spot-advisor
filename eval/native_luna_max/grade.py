"""Independent black-box grade for a candidate checkout; use --controls with the pinned base."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

def grade(root):
    entry = root / "integrations/codex/install.py"
    with tempfile.TemporaryDirectory() as temp:
        home = Path(temp) / "codex home"
        home.mkdir()
        advisor = Path(temp) / "advisor.py"
        advisor.write_text("# installer dependency fixture\n", encoding="utf8")
        def run(*options, dependency=advisor):
            return subprocess.run([sys.executable, "-B", str(entry), "--codex-home", str(home),
                                   "--advisor", str(dependency), *options], capture_output=True,
                                  text=True, timeout=20)
        for _ in range(2):
            result = run("--json")
            assert result.returncode == 0, result.stderr[-300:]
            receipt = json.loads(result.stdout)
            assert receipt["status"] == "installed"
            path = Path(receipt["hooks_path"])
            assert path.is_absolute() and path == home / "hooks.json", "wrong installed config path"
            hooks = json.loads(path.read_bytes())["hooks"]
            assert all(len(hooks[k]) == 1 for k in ("UserPromptSubmit", "PreToolUse", "Stop"))
            gate = home / "hooks/spot_advisor/review_gate.py"
            assert gate.read_bytes() == entry.with_name("review_gate.py").read_bytes()
        human = run()
        assert human.returncode == 0 and str(path) in human.stdout and "trust" in human.stdout.lower()
        failed = run("--json", dependency=Path(temp)/"absent.py")
        assert failed.returncode != 0 and '"installed"' not in failed.stdout
        docs = (root/"docs/codex-setup.md").read_text(encoding="utf8")
        assert "--json" in docs and "hooks_path" in docs

def controls(repo):
    with tempfile.TemporaryDirectory() as temp:
        target = Path(temp)
        script = target / "integrations/codex/install.py"
        script.parent.mkdir(parents=True)
        for name in ("install.py", "review_gate.py"):
            blob = subprocess.check_output(["git", "-C", str(repo), "show",
                                            "23108917:integrations/codex/" + name])
            script.with_name(name).write_bytes(blob)
        doc = target/"docs/codex-setup.md"
        doc.parent.mkdir()
        doc.write_text("Use --json and inspect hooks_path.", encoding="utf8")
        source = script.read_text(encoding="utf8")
        source = source.replace("    args = parser.parse_args()", '    parser.add_argument("--json", action="store_true")\n    args = parser.parse_args()')
        source = source[:source.index("    print(install(args.codex_home")] + '''    result = install(args.codex_home.resolve(), args.advisor, args.review_profile, args.routing,
                     args.model, args.critical_model, args.advisor_only)
    if args.json:
        print(json.dumps(dict(status="installed", hooks_path=str(result))))
    else:
        print(result)
        print("Review the installed script and trust its Spot Advisor registrations in Codex /hooks.")
'''
        script.write_text(source, encoding="utf8")
        grade(target)
        script.write_text(source.replace("hooks_path=str(result)", "hooks_path=str(result.parent)"), encoding="utf8")
        try:
            grade(target)
        except AssertionError as exc:
            if str(exc) != "wrong installed config path":
                raise
        else:
            raise ValueError("invalid control passed")
        print("known-good passed; wrong receipt path rejected")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--controls", action="store_true")
    args = parser.parse_args()
    if args.controls:
        controls(args.root)
    else:
        grade(args.root)
        print("passed")

