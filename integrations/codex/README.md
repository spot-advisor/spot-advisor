# Optional Codex review hooks

Calling the Advisor skill directly from Codex, Claude Code or another host requires **zero hooks**. For automatic decision reminders in Codex, the counsel adapter registers **three command handlers**, one for each event. The handlers read local state. The calling agent makes the model request explicitly.

| Event | Name in Codex | What the caller receives |
| --- | --- | --- |
| `UserPromptSubmit` | Spot Advisor consultation context | Instructions to bring the actual problem to Advisor before a material decision, with a command scoped to the current task. |
| `PreToolUse` | Spot Advisor plan review | Supplies the current gate ID on request and tracks matching tool calls for plan and revision checks. |
| `Stop` | Spot Advisor final QA | Reports a pending review when applicable. Codex retains control of stopping and permissions. |

### Install and check the three hooks

Install the [skill and text transport](../../docs/install.md) first. From the repository root, use this command on a workstation dedicated to these hooks:

```sh
python integrations/codex/install.py --advisor-only
```

This replaces every registration in the user-level `hooks.json` with the three entries above and selects counsel routing. Existing configuration affected by cleanup is saved under `hooks/spot_advisor/backups/before-advisor-only-*` in the selected Codex home. The installer prints the backup path. Repeating an unchanged installation keeps the same three entries.

For a shared Codex home where other user hooks should remain, install with:

~~~sh
python integrations/codex/install.py --routing counsel
~~~

Supply the actual goal, evidence and question. Use `--packet-file PATH` in place of the three positional arguments to preserve quotes and multiline text. The UTF-8 JSON object contains string fields `goal`, `evidence` and `question`, with optional `acceptance` and `constraints` string arrays. Repeat --criterion and --constraint for distinct user requirements. Plan defaults to planning, QA to acceptance. Select a critical kind for a high-impact decision; the adapter carries it into final QA. QA binds to HEAD and changes visible to Git status. Use --qa-evidence to name any relevant ignored, skip-worktree or generated input explicitly. In a Git checkout the manifest and Git snapshot are both checked. Outside Git, the listed manifest files define the review scope. For rollback restore the saved settings, skill and adapter together.

Use `--advisor PATH` for another installed caller or `--codex-home DIR` for an isolated home. Open `/hooks` in Codex and inspect the source, command and event for each of the three entries. Enable and trust each reviewed entry, then start a fresh session in the target project and check all three again. Removing an earlier registration can change a handler's index and require fresh trust. If a project contributes additional hooks, disable those entries in that project's `/hooks` view. Other sources are configured separately from user-level `hooks.json`.

For a smoke check, ask Luna to choose a new export command while retaining compatibility with existing scripts. The prompt hook supplies consultation context; an actual planning receipt comes from invoking the Advisor. A routine version lookup should yield the version with zero consultations.

## Quiet reviews

Run the installed script's `context` command for the current gate ID. From a standalone shell command, replace the example values with the user's goal, the evidence you checked and your decision question.

~~~sh
python '/absolute/path/to/review_gate.py' review GATE_ID qa 'Find the current notice' 'Two dated indexes disagree' 'Which source should I open?' --decision-kind source_conflict
~~~

Use `routine_verified` when the answer has already been checked. At an unresolved search term, source or tool choice, ask once and verify the returned action. `gather_evidence` asks the executor for a local check. `continue_locally` returns control after an ordinary failure. The underlying CLI status and exit code remain available in the result. Repeated requests with the same evidence reuse their original consultation.

For a release, study authorization or irreversible high-impact action, pass the corresponding trusted `--decision-kind`. The executor must require an affirmative review from the configured critical model before acting. The hook can report a pending critical review as a status notice. If hook context is unavailable, the adapter returns `critical_disposition: hold_critical`. A host that needs a human can add `--needs-user permission`, `information` or `decision`. Report actual resolution with `--user-resolved` on the same decision. The stored hold survives repeated hook calls and reconnects to that turn. Safe reads and review commands remain available.

Use the installer option `--review-profile balanced` for a three-call pool with the last slot reserved for critical work. A shorter host deadline can be passed on a review with `--remaining-seconds N`. [Study and rollout decision](../../docs/plans/spot-advisor-2.5-balanced-defaults.md)

For fixed Terra advice with Astra for trusted critical decisions, install with `--routing fixed --model gpt-6.1-terra --critical-model gpt-6.3-astra`. The adapter selects the critical model before dispatch for those decisions; critical receipts must match it exactly. Set both flags to the same model to pin all reviews to one model.

## Legacy plan and QA reminders

Choose `--review-profile legacy` for plan and final QA reminders. Upgrades of installations predating profiles retain this profile.

1. Run the standalone context command below using the installed script path. The pre-tool hook supplies the current gate ID in Codex context. The first covered tool call can also supply a plan reminder.
2. Preview the plan review with the current goal, evidence and question. Submit it by repeating the command without `--preview`.
3. Run your checks and submit a QA review with the actual changes and results. A later change can make a fresh QA review due.
4. On completion, the Stop hook can display a notice about missing QA or unresolved review feedback. Codex can finish the turn with outstanding review work.
~~~sh
python '/absolute/path/to/review_gate.py' context
python '/absolute/path/to/review_gate.py' review GATE_ID plan 'Goal' 'Proposed plan and observed evidence' 'Which assumption should I test first?' --preview
~~~

Use the printed path and single quotes around each text argument, including on PowerShell. Rephrase embedded apostrophes. Only include evidence suitable for the configured advisor. A successful review records a consultation. The executor owns fixes and verification.

For v3 QA, first preview the revision. Supply a private `--criteria-file` containing the criterion bindings and checked sources described in the [skill guide](../../skills/advisor/SKILL.md#verify-a-v3-decision). Keep it outside the reviewed Git workspace. Ordinary v3 QA reuses existing evidence and selects at most one new representative check per five outcomes. Supply optional criterion `impact` weights and mark explicit mandatory conditions `required`. Read the verified and remaining scope when the target or budget is reached. Unchanged findings stop locally. Pass the existing `--criterion` options when the caller has separately registered the user requirements.

### Resume an explicitly scoped QA review

To retain an approval across turns in the same Codex session and workspace, write a small JSON evidence manifest. Use paths relative to the workspace and record the observed state of any condition outside it.

~~~json
{
  "target": "Verify the fixture setup",
  "artifacts": ["artifact.txt"],
  "verification": ["Read artifact.txt and confirmed the expected value"],
  "caveats": ["MiniBot authenticated health remains unverified"]
}
~~~

Obtain the current gate ID and use the installed script from a standalone shell command:

~~~sh
python '/absolute/path/to/review_gate.py' review GATE_ID qa 'Verify setup' 'Fixture checks passed' 'Does the evidence support final QA?' --qa-evidence 'evidence.json'
~~~

Add `--preview` to see the packet before submitting. In a later turn, use the new gate ID and replace `--qa-evidence` with `--resume-qa` followed by the returned `qa_scope` ID. Reuse the same goal, evidence and question to retrieve the original consultation without dispatch. Updating a listed artifact or the manifest, including a changed caveat, opens a new revision. The gate checks local bytes and sends the declared observations and snapshot hash. It does not automatically check external facts. Keep the target, verification and caveats brief and suitable to send to the configured Advisor.

### Follow-up reviews

Planning has one budget per Codex turn. Each QA revision has its own budget. Both default to **5** provider dispatches. Stop once the decision is clear. When complexity warrants another question, include the unresolved decision in the evidence and append `--review-limit 10` to the preview and review commands. After ten dispatches, an exceptional unresolved issue can use `--review-limit 15`. The sixteenth dispatch is blocked. A new QA revision starts at five even if its predecessor used all fifteen.

Ask a different question or give new evidence for a follow-up. Repeating a successful goal, evidence and question for the same stage and revision reuses its receipt. Previews, reminders and local rejections spend no rounds. A call that may have reached the provider counts even if its answer is unusable. Update both the skill and the hook adapter when upgrading. Existing sessions with a fixed budget keep their original limit.

## Coverage and storage

The hooks track apply_patch, shell execution, the local Node REPL, and matching filesystem MCP changes. Short standalone reads such as git status, Get-Content, Test-Path and rg --files skip review bookkeeping. Legacy QA uses a bounded Git snapshot of the repository revision, index, and working files. If that snapshot is unavailable, covered activity is tracked conservatively within the turn. Use an explicit manifest to track selected ignored files, non-Git work, or external observations. An explicit scope checks the manifest and listed artifacts. Include every artifact and caveat the approval relies on.

Planning and quiet-profile records are scoped to the current Codex session and turn. Legacy QA carries over only by explicit resume. Existing SQLite records and Advisor journals remain under the installed hooks/spot_advisor directory. Run your checks before final QA and allow background writes to finish.

To uninstall counsel, remove the three named handlers in the table from the selected Codex home's `hooks.json`. To undo an Advisor-only cleanup, restore the backup's `hooks.json` to the Codex home and its saved adapter files to `hooks/spot_advisor/`. If the configuration has changed since cleanup, merge the desired entries from the backup. Review enabled and trusted status in a fresh session after restoring. The backup holds registrations and adapter files; project-level enablement choices made in `/hooks` are restored separately.

## Local verification and release checklist

Before pushing changes to the hook or Advisor, run the offline hook and protocol tests locally on the workstation:

~~~sh
python -B -m pytest -q -p no:cacheprovider tests/test_codex_review_gates.py tests/test_codex_qa_regressions.py tests/test_advisor.py
git diff --check
~~~

The negative control uses the local `v2.5.1-rc.3` Git tag. Run the full soak locally before pushing review gate or soak harness changes and before a release. Use Codex CLI on PATH and a fresh output directory:

~~~sh
python -B eval/balanced25/qa_soak.py --out eval/runs/advisory-hooks-soak
~~~

Require a passing native smoke, 80 passing installed-hook episodes, 18 passing native Codex episodes, and exact fixture dispatch counts. Check `summary.json` and `events.jsonl` under the ignored output directory. The runner uses script-controlled responses on loopback, with at most 45 seconds per episode and 20 minutes overall. It stops on a failed or missing episode. Run it from the exact release candidate and retain its summary with the local release evidence. This verifies actual Codex hook integration with synthetic responses.

### Gateway accounting and recovery

Counsel reviews expose `original_attempt_id`, `usage_normalized`, `incremental_usage`, cumulative token counts and the number of rounds with unknown usage. A cache hit has zero incremental tokens. Use the original attempt ID to reconcile a gateway receipt in the current hook task:

```sh
python /path/to/review_gate.py reconcile TASK_ID --reconcile-attempt ATTEMPT_ID
```

The command uses the advisor recorded for that task and its existing session. Configure the trusted gateway ledger as described in the [Advisor skill](../../skills/advisor/SKILL.md#recover-a-v3-gateway-review-and-read-its-usage). A successful reconciliation sends zero model requests.

## Student workflow delegation

A Codex host that runs the Student workflow delegates instead of reading. The orchestrator is Luna or Terra and it delegates the reading; it does not read the source material itself. Route that reading through the host's Offload CLI: the Luna tier for three slots, then a fresh native Luna high worker only when the user authorized it. A named native Astra teaches and performs the final review. Terra and Sol specialize only where the host allows them. When a role is unavailable or unauthorized, report the gap and hold the step; never substitute another model and never duplicate the work.

The hooks and this integration keep their review and safety gates: the decision-kind routing, the required reviews and the acceptance gates are unchanged by the Student workflow, and a student qualification never replaces a required review. The full rules and the related hosts (`agents-md`, `lite-skill`, Second Brain, Codex Orchestrator, Offload) are in the advisor skill guide under `student-workflow`.
