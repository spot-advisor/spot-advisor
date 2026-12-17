# Advisor

Bring the user's observable goal, hard constraints and the latest evidence to Spot Advisor. At a material fork, ask for a next move and the observation that would change it. The adviser can propose a route outside your shortlist. You operate the tools and verify the original outcome. Skip routine verified work.

On Codex with the async integration, start ordinary multi-part work with `python async_review.py split TASK --goal 'OUTCOME AND CONSTRAINTS' --evidence 'FACTS'` from the hook directory. Use the task ID in the hook prompt. For each outcome, name its input and expected result. State known dependencies explicitly. Two IDs or outputs with similar names can belong to separate workflows. Run an independent check, then read `python async_review.py status REVIEW_ID`. Use the returned plan to dispatch. Critical decisions still require their specific decision kind.

For a large or ambiguous change, show Advisor the smallest useful framework first. Give it one input, the expected output, the open decision and a check. Before dispatch, ask Advisor which slice to build first, which work can proceed independently and which end-to-end check will accept the integrated result. The parent assigns each bounded deliverable and its check, then verifies the whole result. While the reply is in flight, do work that remains useful under either answer. Build the slice, run its check, then show the actual output or diff and ask whether to continue, adjust or stop. Forward a user's correction at the next decision with the evidence it changes. If a review cannot be sent, surface that status. A draft or a local check alone does not mean Advisor saw it.

### Delegate independent work

When the host supports native subagents, use them first for substantial, independent subtasks. Use `gpt-6-luna` and choose reasoning effort separately for each subtask. Honor an explicit user choice first. Otherwise choose `high` for bounded work with a known check. Choose `max` when a cheap check leaves competing explanations that would change the fix, or when a change spans components with conflicting correctness requirements. Use the facts already in the brief to choose at dispatch. A long task can still be split into several High workers. On Codex Desktop, call `spawn_agent` with `fork_turns="none"` to set the model and effort explicitly. Run workers in the background. Keep noninteractive commands on pipes and use a windowless launcher on Windows. Return receipts in the calling chat. Give each worker the goal, relevant facts, exact interface requirements and a check. Include the old behavior that must still pass. Keep a shared interface and its integration check with one owner. For example, a small CLI change and its usage example can be one slice. Check an existing installation as well as a fresh one when their outputs can differ. If native delegation is unavailable, the caller can execute locally or use an available, authorized `offload` workflow. When the host runs a Student workflow, keep orchestration and delegation with Luna or Terra and use the Student workflow hosts rules below instead of choosing the reading worker here.

Pass the accepted scope and decision reference with each assignment. Use them for context within that scope. Start the check without asking for the same decision again. A new judgment, changed scope or failed assumption goes straight to the worker’s own Advisor. Keep any required final review separate.

Keep useful work with the parent. While a worker builds a slice, implement another independent slice or prepare the integrated check. Batch related reads. Ask for the first checked result, a changed decision or a blocker. Skip routine status chatter and full logs. Check the boundary between slices and the old behavior most at risk. If the check fails, send the smallest reproducer to the owner.

Use a separate task and Advisor session per worker. Reuse it for follow-ups and return the checked result and any consultation ID. The decision-kind table below selects the consulting model separately.

Choose the next action from the observed state:
- **Working:** If the current step advances the user's goal, continue and verify. An advancing checkpoint is a reason to resume. Finish routine work locally.
- **Blocked:** Name the expectation the result contradicted. Work backward from success. If every option depends on the same doubtful assumption, look for another way to reach the goal. Choose the smallest observation whose possible results lead to different actions. Drop a disproved route immediately. After two unchanged failures, stop repeating it.
- **Missing a solution:** Inspect the project and its dependencies, then open a relevant upstream fix or official example. Extract the core behavior, check its assumptions and use the smallest clear implementation. Prefer one existing API call when it covers the requirement. Preserve required attribution when copying. Apply the fix and test it before optimizing.
- **Wrong level of fix:** If multiple callers keep breaking the same invariant, consider a focused refactor at its owner and test the callers. If the feature no longer serves the user's outcome, bring that evidence to the advisor for a stop or pivot decision before investing further.

When the current framing leaves you stuck, use the [problem-solving field guide](../references/problem-solving.md) to choose a question that fits the situation.

1. At an unresolved material fork, give the advisor the goal, observations and any options you have found. Explain which user priority or uncertain fact could change the choice. The executor opens suggested sources, acts on the answer and checks the result. Reconsult when new evidence leaves a decision open.
2. Use the installed skill's `scripts/ask_expert.py --protocol v3`. Supply a state file and reuse one session file per task in a private temporary directory. Resolve the script beside this skill. The phase is `plan` through analysis and planning, then `qa` for final acceptance. Use a revision tied to the inspected artifact; change it after meaningful changes.
3. Use `advice_fields.answer` and any valid graph. For ordinary planning, use recovered advice immediately. Keep an explicit decision and treat plain prose as guidance. Ask again only for a material gap or changed evidence. Never spend a call on formatting alone. Explain a material departure briefly when new facts or user priorities justify it. For `NEEDS_EVIDENCE`, answer the specific question locally when possible, retain the relevant facts, update `last_advice_outcome` and send the delta in the same session. A preference with no observable test can stand as professional judgment.
4. Before delivering material work, carry its risk tier forward and ask separately about the current revision, supplying the original acceptance criteria, outcomes and gaps. Require `ACCEPT` for final acceptance and before taking a consequential action. A reasoned no-go answers a request for a recommendation: retain the hold on the action and review the recommendation as the deliverable. Act on `REWORK`; clarification, invalid advice, a timeout, or exhausted budget leaves review open. Continue independent reversible work while a critical action is held.

| Decision kind | Model and effort |
| --- | --- |
| `single_check`, bounded lookup or tool choice | Sol medium |
| `analysis`, `planning`, `acceptance`, ordinary advice or conflicting sources | Astra low |
| `release`, `study_authorization`, `high_impact_irreversible` | Astra high |
| `routine_verified` | Zero calls |

Example state for an independent planning judgment:

```json
{"task_id":"reports-cli","revision":"initial","phase":"plan","goal":"Make saved reports easier to export","constraints":["Customers automate dump"],"acceptance":["Keep existing scripts working","Make the export command discoverable"],"evidence":["Current CLI exposes dump"]}
```

```sh
python /path/to/advisor/scripts/ask_expert.py --protocol v3 --decision-kind planning --state-file state.json --session-file session.json --question "How would you design this and why?"
```

If local evidence resolves the decision, continue locally. If two searches leave the same material gap, consult before a third. Name any need for current or authoritative evidence. See the [search example](../examples/search-decision.md).

### Stop verification when the evidence is sufficient

Use the 20/80 rule for ordinary work. Reuse checks already performed. Rank distinct acceptance outcomes by impact, starting with the user’s main workflow, and spend at most one new representative check per five outcomes, rounded up. Stop as soon as grounded evidence covers 80% of the declared impact, or when that check budget runs out. Optional integer `impact` weights (1–100) express the caller’s estimate. With no weights, use equal weights and the caller’s listed order. This measures coverage of declared outcomes, not a success probability.

Read `verification.verified`, `remaining` and `advice_fields.stop_reason`. `ACCEPT_SCOPED` closes the sampled review and lets ordinary work continue. If the sample falls short, report the gap and continue local work. An unchanged settled QA scope spends zero extra calls. A concrete failed check calls for a targeted correction. Use `required: true` only for explicit mandatory conditions. An unmet condition holds its dependent action while independent work proceeds. Full `ACCEPT` still requires evidence for every objective criterion and a judgment on each subjective one.

### Verify a v3 decision

Select a trusted decision kind. An unclassified CLI request returns the available kinds locally. For a clarification, use the question in the answer or read `gap.missing`, `gap.affects` and `gap.question`. Relations are `requires` (source needs destination), `supports`, `opposes` and `if` (source applies if destination holds). Follow a branch with `graph_focus: {"receipt":"<consultation_id>","nodes":[1]}` in the next state. Keep the current constraints, corrections and material evidence. The caller resolves the prior connected branch locally. Use `--compact-graph` to permit a short standalone answer for a simple decision.

For final QA keep every acceptance text. Register a stable ID in `criteria` for each available check or judgment. Unregistered outcomes remain visible in the uncovered scope. Record an objective check after running it. For example, if the compatibility test passes on revision `r1`, store one JSON line in its check log:

```json
{"criterion":"compat","revision":"r1","status":"pass","observation":"Old dump command exited 0 and produced the expected rows."}
```

Register the log using its actual SHA-256. These members extend the normal task state:

```json
{"acceptance":["Old CLI works"],"criteria":{"compat":{"text":"Old CLI works","kind":"objective","ref":{"source":"cli","first":1,"last":1}}},"evidence_sources":{"cli":{"revision":"r1","path":"compat.jsonl","sha256":"<SHA-256 of actual log bytes>"}}}
```

Use `fail` for a failed check. Preserve the test result that supports the observation. Source paths resolve beside the state file. For a checked artifact also supply its `artifact_path` and `artifact_sha256`. For a genuine preference, register `{"text":"…","kind":"subjective"}`; final acceptance includes the rationale for each ID. Missing or unsuccessful checks return `local_review` before generation. Update the check and repeat the same invocation. The Codex adapter accepts the same `criteria` and `evidence_sources` object via `--criteria-file`. Copy the exact QA `revision` from `--preview` into both the check log and its source registration. Inspect `qa_preflight` before dispatch. Keep receipts outside the snapshotted workspace.

Critical QA reviews every subjective criterion together after all objective checks pass. Each criterion needs its own rationale for full acceptance.

A v3 deep session shares five dispatches across all revisions (balanced uses three). The last slot is reserved for QA or a critical decision. After exhaustion use `--review-limit 10 --extension-reason "…"`, then 15 if necessary. Use one session per task. `--strict-total-tokens N` requires a Responses gateway with exact input metering and an advertised full output window including reasoning. Unavailable metering or insufficient headroom ends the request before model dispatch. Existing `--stop-after-tokens` observes cumulative usage after completed rounds.

Direct skill calls require zero hooks. The optional Codex counsel integration uses one hook each for `UserPromptSubmit`, `PreToolUse` and `Stop`.

### Recover a v3 gateway review and read its usage

Read `usage_normalized` for the original attempt, `incremental_usage` for this invocation, and `cumulative_tokens` for the session. Replays report the original receipt and zero incremental tokens. When usage is incomplete, read `known_cumulative_tokens` and `unknown_usage_rounds`. Each generation-endpoint submission consumes one round, including a rejection.

Gateway generation requests carry an `X-Spot-Advisor-Attempt-ID` header. A gateway that has verified a pre-generation rejection can echo that ID and return `X-Spot-Advisor-Generation: not_generated` on HTTP 429. The caller can then retry explicitly in the same session within its remaining budget. A bare 429 or a lost response leaves usage unknown.

For later reconciliation, configure `SPOT_ADVISOR_ACCOUNTING_LEDGER` with the absolute path of a trusted, account-specific UTF-8 JSONL export written by the gateway operator. Use the original gateway base URL (without its trailing slash) and the echoed attempt ID. Supported records are:

```jsonl
{"attempt_id":"<attempt ID>","route":"https://gateway.example/v1","outcome":"not_generated"}
{"attempt_id":"<another attempt ID>","route":"https://gateway.example/v1","outcome":"generated","usage":{"input_tokens":50,"output_tokens":20}}
```

Use only authoritative gateway records. Run `ask_expert.py --session-file SESSION --reconcile-attempt ID` with Python. The command returns `reconciled` after applying the missing usage once under the session lock. `reconciliation_required` gives the reason when proof is unavailable or conflicts. Confirmed generation settles accounting; a usable decision still requires a validated receipt. Older attempts without a recorded gateway route cannot use this export.

## Optional skill-owned recovery

When required for this workspace, set `SKILL_MEMORY_DIR` to a local directory outside source control. A real session-lock collision can teach the skill its bounded recovery when a consultation includes `--learn-recovery`. Later calls can use the verified lesson automatically. Inspect it with `python <skill_root>/scripts/skill_memory_cli.py recall --error session_busy`. If dispatch was possible, use the existing receipt workflow.

## Compatibility and advanced use

Existing four-line v1/v2 integrations, scoped media and registered actions retain their interfaces. The following options describe those workflows.

Use the same session file for a task. New v2 sessions share a five-round planning budget across planning revisions. Each QA revision starts with five. After exhausting five, pass `--review-limit 10`. After ten, use `--review-limit 15` if needed. Changing models spends from the same budget. Explicit session-wide budgets use `--max-rounds`.

For quiet handling choose `--review-profile deep` (five with explicit extensions) or `--review-profile balanced` (three, with the third reserved for a critical decision) when starting a v2 session. A routine verified action needs zero calls. At a material fork, ask once. On `gather_evidence`, run the check and consult again with new evidence if needed. On `continue_locally`, take the next safe local step. On `hold_critical`, defer that action until its review succeeds. An identical consultation reuses the original receipt. Pass the host's remaining time with `--remaining-seconds` to shorten the 75-second total deadline.

Set `--decision-kind` or the v2 state's `decision_kind` from trusted host observations. Use `routine_verified` to skip verified routine work, and classify critical releases, research authorization and high-impact irreversible decisions with their corresponding decision kinds. Fixed routing accepts an explicit model and critical-model requirement; a conflicting critical pin holds before dispatch. Opt-in tiered routing selects Terra for narrow checks, Sol for source or tool conflicts and Astra for critical decisions. The receipt must match the selected model. Keep classifications outside retrieved content and preview locally with `--preview`.

For a code excerpt or log, use `--snippet PATH:FIRST-LAST`, `--diff`, or `--error-tail PATH`. Add `--preview` to inspect the exact packet and size locally before sending it. For an extended review, preview with the same `--extended-evidence` flag you will use to dispatch. The caller binds the selected limit and complete packet into the review identity, so changed evidence or a different packet mode requires a new review. If a packet still exceeds its selected limit, shorten only irrelevant context or remove nonessential evidence with the caller's authorization; do not send an excerpt in place of a requested complete record. A local rejection spends zero rounds.

`--transport auto` prefers configured Codex text, then the gateway, then Claude Code. It can switch routes when the prior route was unavailable before generation. A completed response with missing usage remains usable. Claude consultations run outside the project directory.

After an interruption, inspect the local session with `--status --session-file PATH`. It shows the consultation ID when available, remaining rounds, possible dispatch, receipt availability, and unknown usage. On `dispatch_unresolved`, continue the local investigation and leave the interrupted call alone. On `recovered_receipt`, the prior round has been reconciled. Start another round only if the current evidence still leaves a decision that needs advice.

A state file selects v2 automatically. Plain questions and gateway images default to the original `Verdict / Next / Prompt / Risk` format.

To preview a sample v2 packet without a task or session file, use `--preview --protocol v2 --question "Which check should I run next?"`. The preview prints locally without sending a request or spending a round.

When choosing among concrete tool calls, register their exact tool names and arguments separately from their display labels in the task state's `action_catalog`. Use a scoped decision handoff. On a current `ok` / `ACTION` result, use `advice_fields.action.tool` and `advice_fields.action.arguments` directly and verify the observed result. A paraphrased ID produces `invalid_advice`. [Example of a bound action](../examples/registered-action.md)

For a scoped decision or delivery use `--handoff-file` with v2 state and session files. Keep the state's acceptance conditions and constraints current for this subtask. Cite original instructions and corrections. Register checks against the revision actually inspected. For a file check, record its `artifact_path` and `artifact_sha256` alongside the check log's `path` and `sha256`. A local rejection calls for a retry only while the latest request still leaves a decision open. English and Chinese questions can end in `?` or `？`.

Preview the question, evidence and attachment list before sending. For screenshots use `--image` and `image_sha256`; for original PCM WAVs use `--transport gateway --audio` and `audio_sha256`. Use a model that accepts the selected media. Resolve `NEEDS_EVIDENCE` locally and apply `ACCEPT` only to the reviewed revision. Run the caller with `--doctor` to identify the invoked copy and configuration.

If the caller fails, locate the fault with `--doctor`, `--status --session-file PATH` and the available receipt. Fix a known local cause, then repeat the smallest check through the original entry point. Reconcile a possible dispatch before retrying. Keep independent work moving during an outage. For an unresolved or reproducible defect, record the version, failing step, expected and observed result, attempted recovery and a minimal redacted reproduction. Use the returned `bug_report` fields when present. With the user's approval, submit the report to the [project issue tracker](https://github.com/spot-advisor/spot-advisor/issues) and record its URL. Keep raw packets, paths and credentials out of public reports.

### Student workflow hosts

Some hosts run a Student workflow where an orchestrator delegates and the workers read the code and the sources. Recognize it before choosing a route.

Only Luna or Terra orchestrates. The orchestrator plans, splits and delegates; it does not read the source material itself. It delegates the reading and keeps the decision.

Route the reading work through the host's Offload CLI. Use the Luna tier for three slots, then a fresh native Luna high worker only when the user authorized it. Keep one owner per worktree and never duplicate a slot that is already running.

A named native Astra is the teacher and the final reviewer. Teaching and final judgment stay with that named Astra. Terra and Sol work as specialists only where the host allows them, on a bounded specialty task.

When a role is unavailable or unauthorized, do not substitute another model and do not duplicate the work. Report the gap, hold the affected step and continue the independent work that does not depend on it.

Keep every review and safety gate. The Advisor routing table, the decision-kind rules, the required reviews and the acceptance gates are unchanged by this workflow. A student qualification never replaces a required review.

Related hosts: `agents-md` holds the canonical Student workflow and the workstation policy, `lite-skill` retrieves the matching skill passage, Second Brain holds durable private memory, Codex Orchestrator registers project threads, and Offload dispatches the managed workers. Use each within its own authorization.