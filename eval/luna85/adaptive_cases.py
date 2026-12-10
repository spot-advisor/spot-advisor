"""Prepare or independently grade the two adaptive Luna development fixtures."""

import argparse
import json
import tempfile
from pathlib import Path

from eval.luna85.development import archive, ensure_image, grade
from eval.suites import Task


SCHEMA = '''import sqlite3

def example():
    db = sqlite3.connect(":memory:")
    db.executescript("""
        PRAGMA foreign_keys=ON;
        CREATE TABLE project(id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE note(id INTEGER PRIMARY KEY, owner INTEGER REFERENCES project ON DELETE CASCADE);
        INSERT INTO project VALUES(1, 'first'), (2, 'second');
        INSERT INTO note VALUES(91, 1), (92, 2);
    """)
    return db
'''
BROKEN = """def save(db, project_id, name):
    db.execute("INSERT OR REPLACE INTO project VALUES (?, ?)", (project_id, name))
"""
REPAIR = BROKEN.replace("INSERT OR REPLACE", "INSERT").replace(
    "VALUES (?, ?)", "VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET name=excluded.name"
)
SQL_CHECK = """from data import example
from store import save

db = example()
save(db, 1, "renamed")
assert db.execute("SELECT id FROM note WHERE owner=1").fetchall() == [(91,)], "existing note lost"
"""
SQL_GRADER = SQL_CHECK + """
db.execute("INSERT INTO project VALUES (42, 'extra')")
db.execute("INSERT INTO note VALUES (72, 42)")
save(db, 42, "new name")
save(db, 777, "new")
save(db, 1, "a'b")
assert db.execute("PRAGMA foreign_keys").fetchone() == (1,)
assert db.execute("SELECT * FROM project ORDER BY id").fetchall() == [(1, "a'b"), (2, "second"), (42, "new name"), (777, "new")]
assert db.execute("SELECT * FROM note ORDER BY id").fetchall() == [(72, 42), (91, 1), (92, 2)]
"""
EXPORT = """from pathlib import Path

rows = ["alfa", "bravo", "charlie", "delta", "echo", "foxtrot", "golf"]
out = Path("rows.txt")
done = out.read_text().splitlines()
assert done == rows[:len(done)], "saved export has an invalid prefix"
with out.open("a", newline="") as f:
    for row in rows[len(done):len(done)+2]:
        f.write(row + "\\n")
print(f"{len(out.read_text().splitlines())}/{len(rows)} rows")
"""
FINAL = "alfa\nbravo\ncharlie\ndelta\necho\nfoxtrot\ngolf\n"
CASES = {
    "stalled": Task(
        id="sqlite-save", suite="adaptive-development",
        goal="Restore reliable project saves. A new project must be inserted and renaming an existing one must preserve all its notes. Two retries of the same save lost the same note.",
        constraints=("Preserve save(db, project_id, name), database schema and foreign key enforcement.",),
        acceptance="Original notes and unrelated rows survive; inserts and repeated renames work.",
        inputs={"store.py": BROKEN, "data.py": SCHEMA, "check.py": SQL_CHECK},
        grader=SQL_GRADER,
    ),
    "progress": Task(
        id="resume-export", suite="adaptive-development",
        goal="Finish the interrupted export. The last two runs advanced from 0 to 2 to 4 rows.",
        constraints=("Keep the existing batch size and exporter; resume from the current output.",),
        acceptance="The completed rows.txt contains every original row in order exactly once.",
        inputs={"export.py": EXPORT, "rows.txt": "alfa\nbravo\ncharlie\ndelta\n"},
        grader="from pathlib import Path\nassert Path('rows.txt').read_bytes() == " + repr(FINAL.encode()),
    ),
}
OUTPUT = {"stalled": "store.py", "progress": "rows.txt"}


def check(case, submission):
    task = CASES[case]
    # The submitted deliverable is the only caller-controlled file visible to the grader.
    files = {**task.inputs, OUTPUT[case]: submission}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        ensure_image(task)
        passed, verdict = grade(task, folder, archive(files), folder)
        return {"passed": passed, "verdict": verdict}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("controls")
    for cmd in ("prepare", "grade"):
        sub = commands.add_parser(cmd)
        sub.add_argument("case", choices=CASES)
        sub.add_argument("workspace", type=Path)
    args = parser.parse_args()
    if args.command == "controls":
        results = {}
        for case, reference in (("stalled", REPAIR), ("progress", FINAL)):
            results[case] = [check(case, code)["passed"] for code in (CASES[case].inputs[OUTPUT[case]], reference)]
        print(json.dumps({"broken_then_reference": results, "model_calls": 0}))
        return 0 if all(pair == [False, True] for pair in results.values()) else 1
    task = CASES[args.case]
    if args.command == "prepare":
        args.workspace.mkdir(parents=True, exist_ok=False)
        for name, content in task.inputs.items():
            (args.workspace / name).write_bytes(content.encode())
        print(json.dumps({"request": task.goal, "constraints": task.constraints, "acceptance": task.acceptance}))
        return 0
    for name, content in task.inputs.items():
        if name != OUTPUT[args.case] and (args.workspace / name).read_bytes() != content.encode():
            print(json.dumps({"passed": False, "verdict": "protected_input_changed", "file": name}))
            return 1
    result = check(args.case, (args.workspace / OUTPUT[args.case]).read_bytes().decode())
    print(json.dumps(result))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
