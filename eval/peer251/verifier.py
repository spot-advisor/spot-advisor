"""Run the pinned upstream verifier in a fresh container and retain named test counts."""

import ast
import json
import subprocess


def assess_results(tests, required, exit_code, reward):
    """Require an explicit terminal result for every named upstream test."""
    passed = {
        t["name"]
        for t in tests
        if isinstance(t, dict)
        and isinstance(t.get("name"), str)
        and t.get("status") == "PASSED"
    }
    failures = {
        t["name"]
        for t in tests
        if isinstance(t, dict)
        and isinstance(t.get("name"), str)
        and t.get("status") in {"FAILED", "ERROR"}
    }
    observed = passed | failures
    matched = {
        name: {
            "assigned": len(expected),
            "passed": len(expected & passed),
            "failed": len(expected & failures),
            "missing": len(expected - observed),
        }
        for name, expected in required.items()
    }
    complete = (
        bool(required["fail_to_pass"])
        and not (passed & failures)
        and all(count["missing"] == 0 for count in matched.values())
    )
    all_passed = complete and all(count["failed"] == 0 for count in matched.values())
    if all_passed and exit_code == 0 and reward in {"1", "1.0"}:
        return matched, "passed"
    if complete and not all_passed and exit_code != 0 and reward in {"0", "0.0"}:
        return matched, "verifier_failed"
    return matched, "verifier_no_test_results"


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
        try:
            payload = (
                json.loads(test_report.stdout) if test_report.returncode == 0 else {}
            )
            tests = payload.get("tests", []) if isinstance(payload, dict) else []
            if not isinstance(tests, list):
                tests = []
        except (UnicodeDecodeError, json.JSONDecodeError):
            tests = []
        # Read the hidden upstream assertions only in the judge. The executor receives no test names.
        config = json.loads(checked(box.exec("cat /tests/config.json")))

        def names(key):
            value = config.get(key, [])
            return set(ast.literal_eval(value) if isinstance(value, str) else value)

        required = {key: names(key) for key in ("fail_to_pass", "pass_to_pass")}
        reward_value = reward.stdout.strip().decode(errors="replace")
        matched, verdict = assess_results(
            tests, required, check.returncode, reward_value
        )
        counts = {
            "exit": check.returncode,
            "reward": reward_value,
            "upstream_results": len(tests),
            "matched_tests": matched,
        }
        (folder / "verifier-counts.json").write_text(
            json.dumps(counts, indent=2) + "\n", encoding="utf-8"
        )
        if verdict == "verifier_no_test_results":
            detail = box.exec(
                "tail -c 4800 /logs/verifier/run-script-stdout.txt; "
                "tail -c 1600 /logs/verifier/run-script-stderr.txt"
            )
            (folder / "verifier-diagnostic.log").write_bytes(detail.stdout)
        return verdict == "passed", verdict
