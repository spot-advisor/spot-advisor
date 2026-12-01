# Optional Codex review gates

Install these two user-level hooks when you want Codex to consult at a material decision and check critical reviews. For fewer interruptions, choose quiet handling with five reviews per pool. A fresh installation without a profile uses mandatory plan and QA gates.

Install the [advisor skill](../../docs/install.md), then run this from the checkout:

~~~sh
python integrations/codex/install.py --review-profile deep --routing fixed --model gpt-6.1-terra --critical-model gpt-6.2-astra
~~~

The installer appends a PreToolUse registration and a Stop registration to the user's Codex hooks.json. Existing handlers, including Second Brain, retain their positions. Reinstalling the same configuration is safe. Use --advisor PATH or --codex-home DIR for another installation. Open /hooks in Codex, inspect the two Spot Advisor entries, and trust their definitions. Start a fresh session to verify the effective configuration.

## Quiet reviews

Run the installed script's `context` command for the current gate ID. From a standalone shell command, replace the example values with the user's goal, the evidence you checked and your decision question.

~~~sh
python '/absolute/path/to/review_gate.py' review GATE_ID qa 'Find the current notice' 'Two dated indexes disagree' 'Which source should I open?' --decision-kind source_conflict
~~~

Use `routine_verified` when the answer has already been checked. At an unresolved search term, source or tool choice, ask once and verify the returned action. `gather_evidence` asks the executor for a local check. `continue_locally` returns control after an ordinary failure. The underlying CLI status and exit code remain available in the result. Repeated requests with the same evidence reuse their original consultation.

For a release, study authorization or irreversible high-impact action, pass the corresponding trusted `--decision-kind`. The executor must require an affirmative review from the configured critical model before acting. The hook also checks the stored hold on covered mutations. If hook context is unavailable, the adapter returns `critical_disposition: hold_critical`. A host that needs a human can add `--needs-user permission`, `information` or `decision`. Report actual resolution with `--user-resolved` on the same decision. The stored hold survives repeated hook calls and reconnects to that turn. Safe reads and review commands remain available.

Use the installer option `--review-profile balanced` for a three-call pool with the last slot reserved for critical work. A shorter host deadline can be passed on a review with `--remaining-seconds N`. [Study and rollout decision](../../docs/plans/spot-advisor-2.5-balanced-defaults.md)

For fixed Terra advice with Astra for trusted critical decisions, install with `--routing fixed --model gpt-6.1-terra --critical-model gpt-6.2-astra`. The adapter selects the critical model before dispatch for those decisions; critical receipts must match it exactly. Set both flags to the same model to pin all reviews to one model.

## Original plan and QA gates

Choose `--review-profile legacy` at installation for mandatory planning and final QA. Upgrades of installations predating profiles preserve this workflow.

1. Gather context. To start a review proactively, run the standalone shell command below, replacing the script path with the absolute installed path under your Codex home. The pre-tool hook returns the current gate ID. The first blocked edit also prints the exact invocation.
2. Preview the planning packet. Supply the intended outcome, proposed approach and evidence, and one question whose answer could change the approach. Read the preview, then run the same command without --preview. Read the returned advice before editing.
3. Finish the change and run the acceptance checks. Use the same command with qa in place of plan, giving the actual change and observed test results. Ask what evidence is missing or what would warrant rework. Follow up locally. A later covered edit invalidates that QA review.
4. Attempt to finish. Stop requests missing QA once per revision. If QA has already failed or exhausted its absolute budget, Stop reports it as incomplete. Later Stop events for that revision leave other handlers free to run. Report any missing review when finishing. A later covered edit makes a fresh QA review due.

~~~sh
python '/absolute/path/to/review_gate.py' context
python '/absolute/path/to/review_gate.py' review GATE_ID plan 'Goal' 'Proposed plan and observed evidence' 'Which assumption should I test first?' --preview
~~~

Use the printed path and single quotes around each text argument, including on PowerShell. Rephrase embedded apostrophes. Only include evidence suitable for the configured advisor. A successful review records a consultation. The executor owns fixes and verification.

### Follow-up reviews

Planning has one budget per Codex turn. Each QA revision has its own budget. Both default to **5** provider dispatches. Stop once the decision is clear. When complexity warrants another question, include the unresolved decision in the evidence and append `--review-limit 10` to the preview and review commands. After ten dispatches, an exceptional unresolved issue can use `--review-limit 15`. The sixteenth dispatch is blocked. A new QA revision starts at five even if its predecessor used all fifteen.

Ask a different question or give new evidence for a follow-up. Repeating a successful goal, evidence and question for the same stage and revision reuses its receipt. Previews, reminders and local rejections spend no rounds. A call that may have reached the provider counts even if its answer is unusable. Update both the skill and the hook adapter when upgrading. Existing sessions with a fixed budget keep their original limit.

## Coverage and storage

The edit gate covers apply_patch, shell execution, the local Node REPL, and matching filesystem MCP changes. Short standalone reads such as git status, Get-Content, Test-Path and rg --files can run before planning. Other shell commands, including compound commands, are treated as potentially mutating and invalidate QA. Run tests before final QA and wait for background writes to finish. Supported standalone Second Brain checkpoint commands can follow QA.

Records are scoped to Codex session and turn IDs. A new user turn requires fresh reviews. The adapter stores a local SQLite record and advisor session journals under the installed hooks/spot_advisor directory. It tracks covered tool calls. External programs, previously started jobs, remote editors and tools outside the matcher can change artifacts independently. This is a workflow check for local Codex, not an OS write barrier.

To remove the gates, remove just the two Spot Advisor handlers from hooks.json. The installer retains the pre-install hooks.json in hooks/spot_advisor/hooks.before-install.json when one existed. Preserve any unrelated configuration added since installation.

## Verification

Run the offline adapter and protocol tests:

~~~sh
python -m pytest -q tests/test_codex_review_gates.py tests/test_advisor.py
~~~

To verify legacy gates, start a fresh trusted Codex session in a disposable directory. Attempt a shell file write and an apply_patch before planning. Verify both are denied and the target is absent. Preview and send a plan, make the change, and read it back. Attempt to finish before QA and verify Stop requests a continuation. Preview and send QA for the actual result and finish. Check that a later edit requires fresh QA and that a new turn cannot reuse the old receipt.
