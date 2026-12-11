"""Supplemental checks added after source inspection, separate from the frozen grade."""
import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from grade import run, TASK, OTHER, OLD, UNRELATED


def probe(root):
    with tempfile.TemporaryDirectory(prefix="spot boundary ") as tmp:
        directory = Path(tmp)
        advisor = directory / "unused.py"
        advisor.write_text("raise SystemExit(1)\n", encoding="utf8")
        home = directory / "home"
        install = run(root / "integrations/codex/install.py", "--codex-home", home, "--advisor", advisor)
        assert install.returncode == 0
        cli = home / "hooks/spot_advisor/async_review.py"
        db = cli.with_name("async_reviews.sqlite3")
        run(cli, "status", OLD)
        with closing(sqlite3.connect(db)) as con, con:
            for rid, task in [(OLD, TASK), (UNRELATED, OTHER)]:
                con.execute("""INSERT INTO reviews (id, task, request_hash, request_json, gate_digest,
                    revision, decision_kind, status, created, updated) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                            (rid, task, rid, '{"packet":{}}', "fixture", "plan-0", "planning", "complete", 1, 1))
            con.execute("INSERT INTO active_reviews VALUES (?,?)", (TASK, OLD))
        assert run(cli, "status", "--task", TASK).returncode == 0
        empty = run(cli, "status", "", "--task", TASK)
        missing = run(cli, "status", OLD, "--task", "")
        with closing(sqlite3.connect(db)) as con, con:
            con.execute("UPDATE active_reviews SET review_id=? WHERE task=?", (UNRELATED, TASK))
        mismatch = run(cli, "status", "--task", TASK)
        return {key: bool(r.returncode and not r.stdout.strip())
                for key, r in [("empty_positional_and_task_rejected", empty),
                               ("review_and_empty_task_rejected", missing),
                               ("inconsistent_reservation_rejected", mismatch)]}


if __name__ == "__main__":
    import sys
    print(json.dumps(probe(Path(sys.argv[1]).resolve())))
