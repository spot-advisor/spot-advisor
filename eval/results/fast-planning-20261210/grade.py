import argparse
from contextlib import closing
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
BASE = "f8c44835711f8df423596027a3a0e402abf86c59"
TASK = "31" * 16
OTHER = "41" * 16
OLD, ACTIVE, NEW, TIED, UNRELATED = [str(i) * 32 for i in range(1, 6)]


def run(path, *args, cwd=None):
    return subprocess.run([sys.executable, "-X", "utf8", str(path), *map(str, args)],
                          cwd=cwd, capture_output=True, encoding="utf8", timeout=10,
                          creationflags=CREATE_NO_WINDOW)


def ok(result):
    assert result.returncode == 0, (result.returncode, result.stderr)
    return json.loads(result.stdout)


def grade(root):
    root = root.resolve()
    with tempfile.TemporaryDirectory(prefix="spot paired grade ") as tmp:
        fixtures = Path(tmp)
        source = root / "integrations/codex"
        advisor = fixtures / "advisor.py"
        advisor.write_text("raise SystemExit('lookup must never call the provider')\n", encoding="utf8")
        installer = source / "install.py"
        home = fixtures / "relative home"
        common = ["--codex-home", home.name, "--advisor", advisor]
        first = ok(run(installer, *common, "--json", cwd=fixtures))
        assert first["status"] == "installed" and Path(first["hooks_path"]) == home / "hooks.json"
        previous = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "previous"}]}]}}
        hook = home / "hooks.json"
        hook.write_text(json.dumps(previous), encoding="utf8")
        second = ok(run(installer, *common, "--advisor-only", "--json", cwd=fixtures))
        assert second == first
        installed = home / "hooks/spot_advisor"
        assert any(json.loads(p.read_bytes()) == previous for p in (installed / "backups").glob("*/hooks.json"))
        human = run(installer, "--codex-home", home, "--advisor", advisor, cwd=fixtures)
        assert human.returncode == 0 and str(hook) in human.stdout and "trust" in human.stdout.lower()
        failure = run(installer, "--codex-home", home, "--advisor", fixtures / "absent.py", "--json")
        assert failure.returncode and not failure.stdout.strip()
        async_path = installed / "async_review.py"
        init = subprocess.run([sys.executable, "-X", "utf8", "-c",
                               "import runpy,sys; m=runpy.run_path(sys.argv[1]); m['connect']().close()",
                               str(async_path)], capture_output=True, encoding="utf8", timeout=10,
                              creationflags=CREATE_NO_WINDOW)
        assert init.returncode == 0, init.stderr
        db = installed / "async_reviews.sqlite3"
        with closing(sqlite3.connect(db)) as con, con:
            for rid, task, created, status in [(OLD,TASK,1,"complete"), (ACTIVE,TASK,2,"queued"),
                                               (NEW,TASK,3,"complete"), (TIED,TASK,3,"complete"),
                                               (UNRELATED,OTHER,4,"complete")]:
                con.execute("""INSERT INTO reviews (id, task, request_hash, request_json, gate_digest,
                    revision, decision_kind, status, created, updated) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (rid,task,rid,json.dumps({"packet":{} }),"fixture","plan-0","planning",status,created,created))
            con.execute("INSERT INTO active_reviews VALUES (?,?)",(TASK,ACTIVE))
        snapshot=db.read_bytes()
        direct=ok(run(async_path,"status",ACTIVE))
        active=ok(run(async_path,"status","--task",TASK))
        assert direct == active and active["status"] == "queued" and active["review_id"] == ACTIVE
        assert db.read_bytes()==snapshot
        with closing(sqlite3.connect(db)) as con, con:
            con.execute("DELETE FROM active_reviews WHERE task=?",(TASK,))
        newest=ok(run(async_path,"status","--task",TASK))
        assert newest == ok(run(async_path,"status",TIED)) and newest["review_id"] == TIED
        for args in [("--task","bad"),("--task","76"*16),(OLD,"--task",TASK)]:
            invalid=run(async_path,"status",*args)
            assert invalid.returncode and not invalid.stdout.strip()
    print("Installer and installed async lookup hard checks passed")


def reference_control(root):
    with tempfile.TemporaryDirectory(prefix="spot paired control ") as tmp:
        target=Path(tmp)
        adapter=target/"integrations/codex"
        adapter.mkdir(parents=True)
        for name in ("install.py","async_review.py","review_gate.py"):
            p=adapter/name
            r=subprocess.check_output(["git","-C",str(root),"show",BASE+":integrations/codex/"+name],
                                      creationflags=CREATE_NO_WINDOW)
            p.write_bytes(r)
        install=adapter/"install.py"
        s=install.read_text(encoding="utf8").replace("import argparse", "import argparse\nimport contextlib")
        start=s.index("    args = parser.parse_args()")
        s=s[:start]+'''    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.json:
        with contextlib.redirect_stdout(sys.stderr):
            path = install(args.codex_home.resolve(), args.advisor, args.review_profile,
                           args.routing, args.model, args.critical_model, args.advisor_only)
        print(json.dumps(dict(status="installed", hooks_path=str(path))))
    else:
        print(install(args.codex_home, args.advisor, args.review_profile,
                      args.routing, args.model, args.critical_model, args.advisor_only))
        print("Review and trust this hook.")
'''
        install.write_text(s,encoding="utf8")
        lookup=adapter/"async_review.py"
        s=lookup.read_text(encoding="utf8").replace('status_parser.add_argument("review_id")',
             'status_parser.add_argument("review_id", nargs="?")\n    status_parser.add_argument("--task")')
        s=s.replace("            output = get_status(args.review_id)",'''            if bool(args.task) == bool(args.review_id):
                raise BridgeError("Provide one lookup key.")
            if args.task:
                if not TASK_ID.fullmatch(args.task):
                    raise BridgeError("Invalid task.")
                with database() as con:
                    row = con.execute("SELECT review_id AS id FROM active_reviews WHERE task=?", (args.task,)).fetchone()
                    if not row:
                        row = con.execute(
                            "SELECT id FROM reviews WHERE task=? ORDER BY created DESC,id DESC LIMIT 1",
                            (args.task,)).fetchone()
                if not row:
                    raise BridgeError("Unknown task.")
                args.review_id = row["id"]
            output = get_status(args.review_id)''')
        lookup.write_text(s,encoding="utf8")
        grade(target)
        for path, source, defect in [(lookup,s,s.replace("created DESC,id DESC","created ASC,id ASC")),
                                     (install,install.read_text(encoding="utf8"),
                                      install.read_text(encoding="utf8").replace('redirect_stdout(sys.stderr)',
                                                                                'nullcontext()'))]:
            path.write_text(defect,encoding="utf8")
            rejected=False
            try:
                grade(target)
            except (AssertionError, ValueError):
                rejected=True
            assert rejected, path.name
            path.write_text(source,encoding="utf8")
        print("known-good passed; wrong newest selection and polluted JSON rejected")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--controls", action="store_true")
    args = parser.parse_args()
    if args.controls:
        reference_control(args.root)
    else:
        grade(args.root)

