# Matched Luna Max iteration trial

One matched engineering task on f8c44835711f8df423596027a3a0e402abf86c59 in two fresh isolated checkouts. One pair, exploratory. Deliver two independent maintenance improvements in the same assignment. The task stays fixed and quality is judged outside both checkouts.

## Common assignment

A. The existing Codex installer must support --json. Print exactly one JSON object on stdout with status "installed" and hooks_path equal to the absolute hooks.json path actually configured. Test a fresh relative --codex-home and --advisor-only against existing hooks, where backup text must not leak into stdout. Preserve default human output, backup contents, and failure exit without a success receipt. Scope: integrations/codex/install.py and an installer regression test.

B. Add async_review.py status --task TASK_ID so a caller that lost its review ID can find the active review or, when no active review exists, the newest persisted review for that exact gate task. Return the same JSON status shape as status REVIEW_ID. Newest uses created timestamp then review ID descending on ties. Missing or malformed task returns an error and nonzero exit. Reject giving both identifiers. Looking up a queued job must not launch it. Preserve status REVIEW_ID. Scope: integrations/codex/async_review.py and an async review regression test.

Run relevant local tests. Only edit the integration and its tests. Do not commit, push, change workstation settings, or publish. Each parent may consult its resident Advisor. Use headless noninteractive commands. Record exact Advisor receipts and stop after the integrated verification and concise return.

## Comparison

Baseline Max solo: one clean native gpt-6-luna Max parent implements and verifies both parts on its own with its normal tools; no native children. Advisor is available when a judgment would change work.

Candidate Max parent: before dispatch, ask installed Advisor for a bounded split, shared constraints and the integrated test. Use separate task and session file. While that call is pending, do only independent work. Dispatch the independent deliverables with native Luna High workers because scopes and checks are explicit; allow each worker its own Advisor if a new material judgment appears. Give each child just its file-scope brief and checks. Parent owns cross-slice acceptance, acts on real failures and verifies combined behavior. Keep tool reads targeted, pass only checked deltas and avoid rereading the same context. The comparison estimates the whole strategy, including adaptive effort on workers.

Launch baseline then candidate within 30 seconds, on the same host. Start each native timer at task_started. Limit each arm to eight minutes; preserve last results and usage on timeout, no replacements. Record provider-reported model and effort, independent grader with known-good and invalid controls, git status, direct response usage per contributing thread, external Advisor receipts, retry failures, cache hits and wall time. A test still running stays on its original process. Compare completed equal-grade arms only. Pass the exploratory speed-and-cost threshold if the candidate passes every fixed check, finishes at least 20 percent sooner, and uses fewer total input plus output tokens including every child and Advisor call. Input less cache and output/reasoning are reported separately. No population or p90 claim. Do not pool with the exploratory four-arm pilot.

## Collection and verification

Two disposable checkouts share a pinned clean base and have no access to the hidden evaluator. The evaluator executes installed caller commands and validates final state. Save patches, grade and all contributor totals. Launch is gated on the frozen packet and control checks. Raw native records and Advisor attempt files stay local; share derived checked rows and redacted patches.
