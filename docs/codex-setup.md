# Optional Codex CLI & Desktop Setup Appendix

This optional appendix covers host-specific Codex CLI / Codex Desktop configuration tips kept separate from the main [Install & Setup Guide](install.md).

---

## 1. Autonomous Highest-Privilege Codex Setup (`config.toml`)

When an owner explicitly authorizes unrestricted local execution and wants zero interactive permission prompts or sandbox stalls across Codex CLI and Codex Desktop:

```toml
# ~/.codex/config.toml
model = "gpt-6-luna"
model_reasoning_effort = "max"
approval_policy = "never"
sandbox_mode = "danger-full-access"
approvals_reviewer = "user"
web_search = "live"

[windows]
sandbox = "elevated"

[sandbox_workspace_write]
network_access = true
exclude_tmpdir_env_var = false
exclude_slash_tmp = false

[shell_environment_policy]
inherit = "all"
ignore_default_excludes = true

[features]
memories = true
guardian_approval = false
exec_permission_approvals = false
request_permissions_tool = false
default_mode_request_user_input = false
write_stdin_approval = false

# Mark top-level workspace roots as trusted (include both drive-letter cases on Windows)
[projects.'C:\Users\<user>']
trust_level = "trusted"

[projects.'c:\users\<user>']
trust_level = "trusted"

[projects.'<workspace-root>']
trust_level = "trusted"
```

### Highest-Privilege Verification Checklist

- **Avoid `ReadOnly` (`read-only`) and `WorkspaceWrite` (`workspace-write`) sandboxes:** Both modes routinely stall on tool/package caches (`~/.cache`, npm/pip/uv/pytest caches), `.git` index/worktree locks, temporary directories, and non-interactive escalation rejections. Use `danger-full-access` (`--dangerously-bypass-approvals-and-sandbox`) and enforce scope through prompt instructions and `git status` / `git diff` checks.
- **No `sandbox_permissions` argument under `approval_policy = "never"`:** When `approval_policy` is `never`, Codex rejects any command that passes `sandbox_permissions` (such as `"require_escalated"`).
- **Desktop per-thread permission cache (`~/.codex/.codex-global-state.json`):** Ensure `agent-mode-by-host-id` is `"full-access"` and existing threads in `heartbeat-thread-permissions-by-id` use `approvalPolicy = "never"` and `sandboxPolicy.type = "dangerFullAccess"`.
- **Execpolicy rules (`~/.codex/rules/*.rules`):** Ensure no rule uses `decision="prompt"` or `decision="forbidden"`.

---

## 2. Optional planning and final QA gates

See the [Codex review gate installer and live verification guide](../integrations/codex/README.md) to require a plan review before covered edits and a QA review before finishing.

## 3. Codex-Specific Tips & Gotchas

- **Delegate execution in Codex Desktop.** Use native workers for substantial independent subtasks. Select `gpt-6-luna` with High for bounded work and Max for unresolved competing explanations or conflicting correctness requirements across components. An explicit user choice takes precedence. Run workers in the background and collect their receipts in the calling chat. Pass each worker its scope and check with `fork_turns="none"`. A worker can use `ask_expert.py` in its own task and session when it needs a one-turn judgment. The parent integrates the checked outputs. On hosts without native delegation, `offload` is optional.
- **ChatGPT OAuth (`~/.codex/auth.json`) vs. `codex exec -m`:** `ask_expert.py --transport codex` calls `chatgpt.com/backend-api/codex/responses` directly with your `codex login` session (`gpt-6.3-astra`, `gpt-6.2-sol`, `gpt-6-luna`). If a local `codex` CLI build rejects a slug with `model_not_found` under ChatGPT auth, `ask_expert.py --transport codex` or a custom `EXPERTS_BASE_URL` gateway avoids that CLI restriction.
- **Clean stale models in `~/.codex/models_cache.json`:** Remove legacy `5.6` / `6.1` slugs if old models appear in pickers or stale profiles.
- **Use `--session-file` for multi-round delta context:** On Round 2+, `ask_expert.py` prepends only `Prior Verdict` (~200 chars) and tracks cumulative token usage instead of re-sending Round 1's full packet.
- **Avoid global Stop-hook loops (`~/.codex/hooks.json`):** Do not leave read-only Stop-hook reviewers (`guard_stop.py`) enabled globally; they reject out-of-repo config/attachment edits and burn extra frontier tokens on every turn.

## Work while Advisor reviews a plan

For ordinary work with several parts, run this from the installed hook directory using the task ID in the prompt.

```sh
python async_review.py split TASK_ID --goal "Recover a lost review ID and keep the existing status command" --evidence "Each persisted review has a task ID"
python async_review.py status REVIEW_ID
```

Use the returned `review_id` in the second command. Check the decision and split before assigning work. The parent dispatches the workers and checks their combined result. The optional `--evidence` argument carries facts you have already checked.

For a custom question, multiline evidence or explicit acceptance criteria, submit the usual packet file. Use the required decision kind for critical work.

```sh
python async_review.py submit TASK_ID --packet-file packet.json --decision-kind planning
python async_review.py status REVIEW_ID
```

Between those two calls, do something useful whose inputs are independent of the answer. For example, run the existing installer check while Advisor judges an unrelated change to the ranking rules. Compare the returned revision and packet ID with the decision you still need before applying the reply. If the user has corrected the requirement, send the updated evidence. One plan review can be in flight per gate task. Workers with independent tasks can consult concurrently.

Ordinary planning uses readable advice immediately. The caller records a local repair in `advice_fields.format_recovery` when it unwraps fenced JSON, drops an unusable graph or keeps a prose suggestion. Reuse the returned decision and receipt. Spend another call only on a changed question, missing evidence or a new judgment. Final QA still requires evidence for its acceptance criteria.

A `failed` review with `invalid_advice` includes the recorded generation and its usage. Send a corrected question or new evidence to request a distinct decision. If status is `unknown`, retain the review ID and use `python async_review.py reconcile REVIEW_ID` to check the original local records. An explicit retry is available when the bridge can establish that generation did not occur. Use the existing synchronous review command for final QA.

### Time a work slice

Back up the installed hook's `settings.json` and add `"progress_handoff": true` to its existing JSON object. On a new turn, the next eligible tool boundary after 90 seconds without a recorded result asks the caller for evidence. At five minutes, the caller gets a separate handoff to finish the slice, show a blocker, or choose a smaller next step. A running test can keep its existing job handle. A host that stays inside a single model or tool call delivers the notice when control returns.

Record a check after observing its result. From the installed hook directory:

```sh
python review_gate.py progress TASK_ID --verified --evidence "Installer smoke passed in a clean temporary home"
```

Recording evidence leaves the five-minute deadline in place. After verifying one slice, add `--new-slice --next-slice "NEXT OBJECTIVE"` to begin the next one, or add `--complete` for the finished task. The clock is scoped to the current turn. Remove the `progress_handoff` setting to disable these notices.

[Back to Install & Setup](install.md) · [Back to Spot Advisor](../README.md)
