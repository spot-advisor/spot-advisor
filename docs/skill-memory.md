# Give Spot Advisor a recovery it can reuse

Second Brain for Agent Skills lets an installed copy of Spot Advisor learn from a verified recovery. The first recovery handles a busy local session lock before any advisor request starts.

## Try it from a clean checkout

**Caller and request.** Ask an agent to show that Spot Advisor can recover from a busy local session using a lesson it learned in an earlier process. Give it these instructions and the checkout. Python 3.10+ and a loopback socket are sufficient for the skill. Install the optional OpenTelemetry dependency to run the full demo.

    python -m pip install "opentelemetry-proto>=1.41,<2"
    python -B demo/skill_memory_smoke.py

**Expected result.** The demo installs Spot Advisor in a temporary directory and uses the installed CLI, real interprocess locks, a simulated advisor endpoint, and a loopback OTLP receiver. The baseline stops with session_busy and zero provider dispatches. The training invocation waits once, completes normally, and records a lesson. A fresh process using a different session file recovers without the training flag. The output includes the same lesson ID, both run IDs, local durations, and dispatch counts of 0, 1, and 1. The demo exits nonzero if any check fails and deletes its temporary files on exit.

The demo also verifies that a different workspace, a stale handler revision, an unavailable or disabled store, a disabled lesson, and a lock held past the retry window cannot reuse the action. A simulated provider timeout occurs after a real loopback dispatch, so the fixture can count requests and check the standard journal. It verifies unknown usage and receives correlated OpenTelemetry data only after an explicit export. The results describe this simulated provider workflow.

## Enable memory for your workspace

Install the current checkout using the [normal installer](install.md), or work from its skills/advisor directory. Set SKILL_MEMORY_DIR for the processes that should share a workspace's history. Choose a local directory outside source control. The following commands are for PowerShell and use the checkout's skill directory. Substitute your installed advisor directory if applicable.

    $env:SKILL_MEMORY_DIR = Join-Path $env:LOCALAPPDATA 'spot-advisor\my-workspace'
    python skills/advisor/scripts/skill_memory_cli.py --version

Run the usual advisor command. When you want to allow the skill to try learning from real lock contention, add --learn-recovery and use its usual --session-file. The action only runs after a verified lock contention and only while time remains under the original deadline. After a trial passes, the next invocation can recover automatically in the same workspace. Check the skill_memory object in the normal result for the run ID, lesson ID, and recovery outcome.

    python skills/advisor/scripts/skill_memory_cli.py report
    python skills/advisor/scripts/skill_memory_cli.py recall --error session_busy
    python skills/advisor/scripts/skill_memory_cli.py disable LESSON_ID
    Remove-Item Env:SKILL_MEMORY_DIR

Disabling a lesson persists for its handler revision. Unsetting the environment variable turns off memory for subsequent commands in that shell. The files remain available for inspection. If the store fails to open, verify the original advisor result and try the CLI with a writable directory. Check a busy session independently via the usual --status command. When the journal says the previous request may have reached the provider, follow the existing receipt-recovery workflow.

Windows uses the same session-lock implementation as its existing caller. Linux and macOS use the existing POSIX lock path. The demo requires no host hooks or live provider credentials.

## Send a selected telemetry batch

    python skills/advisor/scripts/skill_memory_cli.py export-otlp --limit 20 --endpoint http://127.0.0.1:4318

Use the optional dependency shown above and an OTLP/HTTP receiver. Use HTTPS for a remote endpoint. Run IDs correlate spans with error records, and the local report links training and reuse through the lesson ID. Metrics cover the selected batch. Re-exporting a batch can count its delta metrics again. Keep failures visible in the report and use their run IDs to choose a regression case for the next skill change. [Embed Skill Memory in another skill](https://github.com/stancsz/second-brain/blob/main/docs/skill-memory.md)
