"""Exercise grounded acceptance and idempotency through a freshly installed v3 CLI (one live request)."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    with TemporaryDirectory() as temp:
        folder = Path(temp)
        skill = folder / "advisor"
        subprocess.run([sys.executable, str(ROOT / "scripts/install_skill.py"), str(skill)], check=True)
        artifact = folder / "reports.py"
        artifact.write_text("import argparse\np=argparse.ArgumentParser()\n"
                            "p.add_argument('command',choices=['dump','export'])\np.parse_args()\n"
                            "print('saved reports')\n", encoding="utf-8")
        state = dict(task_id="quality-proof", revision="r1", phase="qa", goal="Accept CLI compatibility",
                     constraints=["Retain dump"], acceptance=["Old dump returns saved reports"], evidence=[])
        state_path = folder / "state.json"
        command = [sys.executable, "-B", str(skill / "scripts/ask_expert.py"), "--protocol", "v3",
                   "--state-file", str(state_path), "--session-file", str(folder / "session.json"),
                   "--decision-kind", "acceptance", "--question", "Can we accept CLI compatibility?"]

        def consult():
            state_path.write_text(json.dumps(state), encoding="utf-8")
            process = subprocess.run(command, capture_output=True, text=True, timeout=85)
            result = json.loads(process.stdout)
            print(json.dumps({k: result.get(k) for k in ("status", "disposition", "consultation_id",
                                                         "live_requests", "task_round", "contract", "error")}))
            return result

        assert consult()["status"] == "local_review"
        check = subprocess.run([sys.executable, str(artifact), "dump"], capture_output=True, text=True, check=True)
        assert check.stdout == "saved reports\n"
        log = folder / "check.jsonl"
        log.write_text(json.dumps(dict(criterion="compat", revision="r1", status="pass",
                                       observation="dump exited 0, stdout: " + check.stdout.strip())), encoding="utf-8")
        state["criteria"] = {"compat": dict(text=state["acceptance"][0], kind="objective",
                                            ref=dict(source="log", first=1, last=1))}
        state["evidence_sources"] = {"log": dict(path=log.name, revision="r1", sha256=digest(log),
                                                 artifact_path=artifact.name, artifact_sha256=digest(artifact))}
        reviewed = consult()
        assert reviewed["status"] == "ok" and reviewed["advice_fields"]["decision"] == "ACCEPT"
        retry = consult()
        assert retry["live_requests"] == 0 and retry["consultation_id"] == reviewed["consultation_id"]
        artifact.write_text("print('broken')", encoding="utf-8")
        assert consult()["status"] == "local_review"


if __name__ == "__main__":
    main()
