"""Run the pinned upstream verifier in a fresh container and retain named test counts."""

import ast
import json
import subprocess


def grade_repair(task, folder, patch):
    from sandbox import Sandbox, checked
    from suites import SWE_REVISION

    with Sandbox(task.image, startup_timeout=240) as box:
        box.initial(task, folder)
        if patch and box.exec("git apply --binary -", data=patch).returncode:
            return False, "patch_rejected"
        archive = subprocess.check_output(
            [
                "git",
                "-C",
                str(task.upstream.parents[2]),
                "-c",
                "core.autocrlf=false",
                "-c",
                "core.eol=lf",
                "archive",
                "--format=tar",
                SWE_REVISION,
                f"v2/tasks/{task.id}/tests",
            ]
        )
        checked(
            box.exec(
                "mkdir -p /tests /logs/verifier && tar -xf - --strip-components=4 -C /tests",
                data=archive,
            )
        )
        check = box.exec(
            "/bin/bash /tests/test.sh > /tmp/spot-verifier.log 2>&1",
            timeout=task.timeout,
        )
        reward = box.exec("cat /logs/verifier/reward.txt")
        summary = box.exec(
            "grep -E '^(Required tests:|Passed tests:|Required tests that passed:|RESULT:|ERROR:)' "
            "/tmp/spot-verifier.log | head -c 3000"
        )
        (folder / "verifier.log").write_bytes(summary.stdout)
        # The pinned upstream script grades /tmp/output.json and only copies it to logs on a best-effort basis.
        test_report = box.exec("cat /tmp/output.json || cat /logs/verifier/output.json")
        tests = (
            json.loads(test_report.stdout).get("tests", [])
            if test_report.returncode == 0
            else []
        )
        # Read the hidden upstream assertions only in the judge. The executor receives no test names.
        config = json.loads(checked(box.exec("cat /tests/config.json")))

        def names(key):
            value = config.get(key, [])
            return set(ast.literal_eval(value) if isinstance(value, str) else value)

        passed = {t["name"] for t in tests if t.get("status") == "PASSED"}
        failures = {t["name"] for t in tests if t.get("status") in {"FAILED", "ERROR"}}
        failed = {}
        for key in ("fail_to_pass", "pass_to_pass"):
            required = names(key)
            failed[key] = {
                "assigned": len(required),
                "passed": len(passed & required),
                "failed": len(failures & required),
            }
        counts = {
            "exit": check.returncode,
            "reward": reward.stdout.strip().decode(errors="replace"),
            "upstream_results": len(tests),
            "matched_tests": failed,
        }
        (folder / "verifier-counts.json").write_text(
            json.dumps(counts, indent=2) + "\n", encoding="utf-8"
        )
        if not tests or not names("fail_to_pass").intersection(passed | failures):
            detail = box.exec(
                "tail -c 4800 /logs/verifier/run-script-stdout.txt; "
                "tail -c 1600 /logs/verifier/run-script-stderr.txt"
            )
            (folder / "verifier-diagnostic.log").write_bytes(detail.stdout)
            return False, "verifier_no_test_results"
        ok = (
            check.returncode == 0
            and counts["reward"] in {"1", "1.0"}
            and bool(names("fail_to_pass"))
            and all(v["passed"] == v["assigned"] for v in failed.values())
        )
        return ok, "passed" if ok else "verifier_failed"
