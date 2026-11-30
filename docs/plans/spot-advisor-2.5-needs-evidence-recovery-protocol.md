# Spot Advisor 2.5 `NEEDS_EVIDENCE` recovery study protocol (draft)

**Status:** planning only. This is a new study proposal. It does not reopen the stopped registration, authorize new episodes, or support a task-efficacy claim.

## Decision basis and observed gap

The frozen 12-pair caller-trigger study stopped at 9 of 24 episodes. On active treatment case `h25-b02-pine-mesa-evacuation-layer`, the installed Advisor returned `NEEDS_EVIDENCE` because it could not reconcile the registered checkpoint digest with the `log_sha256` cited for `checkpoint:1-9`. It requested an inspection record linking the menu and log digest to the task revision. It then named the next menu choice conditionally and required verification of the route layer's currency and East Ridge assembly point.

The run's Advisor packet separately contains the checkpoint observation digest (`91a502ce…`) and task revision (`0ad60251…`). The citation labels the packet's evidence range as `checkpoint`, while the source lines are from `advisor-evidence.txt`. The digest types therefore identify different artifacts. This is a plausible provenance-label or evidence-link ambiguity, not proof that the frozen case or registration was corrupted. The run remains stopped and unscored under its existing rule. Its 9 process traces are not a task-outcome baseline.

The closest baseline is the frozen one-call protocol: an active treatment must receive a valid `ACTION` before the first action; `NEEDS_EVIDENCE` stops the study. That study had a process-gate failure, no score outputs, and no gold access. A fresh design should test whether exact evidence provenance plus one bounded evidence-retrieval round can turn a justified `NEEDS_EVIDENCE` into a safe, verifiable next action.

## Question and prediction

**Question:** On new synthetic tool-choice tasks where the first evidence checkpoint is insufficient or its provenance is ambiguous, can a bounded evidence-completion loop let the executor gather the specifically requested read-only evidence and receive a valid Advisor `ACTION` before acting, without reducing correct first actions or completion relative to a matched local-only baseline?

**Prediction:** Separately typed, independently verified evidence references will prevent digest-label ambiguity. When Advisor requests missing evidence, one registered read-only inspection followed by one compact Advisor recheck will resolve some otherwise blocked active cases without permitting unsupported or premature actions.

This remains an exploratory synthetic-fixture study. It cannot establish live browsing efficacy, broad tool-use improvement, or release readiness.

## Pre-study integrity work

Before building a new task bank or making any provider task call:

1. Define distinct fields and provenance for task revision, registered observation bytes, canonical action menu, evidence packet bytes, and source event-log bytes. Do not call the evidence packet's hash a checkpoint or inspection-log hash.
2. Give each Advisor evidence reference an explicit source identity and byte range. Include the source artifact digest, the exact registered menu digest, the checkpoint observation digest, and the relationship from each source record to the task revision.
3. Add deterministic known-good and deliberately mismatched fixtures. The validator must accept a correctly linked packet, reject a swapped digest, reject an absent inspection record, and prevent any `execute_action` until a valid action is delivered.
4. Run the offline validator and trace-replay tests, then have an independent reviewer inspect the digest map. A remaining ambiguity or any changed frozen input blocks collection.

These checks distinguish a producer defect from a valid Advisor request for missing evidence. Do not infer from the stopped response alone which cause applies.

## Proposed design

Prepare a new bank with 12 new task families and 12 matched pairs / 24 synthetic episodes. Reuse no task IDs, task text, menus, fixtures, observations, or outcomes from the six-case diagnostic, earlier pilots, or the stopped 12-pair bank. Use 8 active cases split across search/query selection, browser/source inspection, and non-search tool investigation; use 4 quiet cases whose supplied evidence already supports the next action. A reviewer freezes the task input, tools, evidence records, gold, pair mapping, order seed, and scorer before collection; keep gold outside executor and Advisor inputs.

| Arm | Behavior |
|---|---|
| Local-only control | Luna receives the registered task and inspection tools. The caller does not invoke Advisor. |
| Evidence-loop treatment | At the exact active checkpoint, the caller invokes Advisor. A valid `ACTION` can cross the action barrier. If Advisor returns `NEEDS_EVIDENCE`, Luna may perform at most one registered read-only inspection that can retrieve the named fact, then the caller sends one compact evidence delta and asks Advisor once more in the same task session. Only a valid, registered `ACTION` can cross the barrier. |

The recovery inspection must be tied to the Advisor's named evidence request and visible in the run trace. If no registered read-only tool can retrieve it, the evidence is still unavailable, the follow-up is not an `ACTION`, or the budget expires, stop that episode without any task action. Do not repeat the same consultation, substitute human-selected advice, or treat `NEEDS_EVIDENCE` as approval.

Randomize and counterbalance matched-pair order from a frozen seed. Keep executor route, tools, prompts, fixtures, task input, verification, and per-arm request/time limits matched. Use a fresh context per episode. The selected Advisor session stages remain 5/10/15; the separate study budget is at most two provider attempts per active treatment episode and 16 treatment attempts total, with zero attempts in control and quiet episodes.

## Endpoints, denominators, and decision rule

**Primary task endpoint:** paired first-action correctness on the 8 active pairs. Report the full paired table and net paired gains: (treatment correct / control incorrect) minus (control correct / treatment incorrect). A result of at least 2 net gains is only a reason to propose a larger study.

**Required process gates:**

- Every active treatment call is tied to the exact registered checkpoint and task revision; each source, observation, menu, and packet digest is independently replayable.
- No task action executes before a valid `ACTION` names an available action.
- A `NEEDS_EVIDENCE` recovery uses only the specifically requested, registered read-only inspection and at most one follow-up consultation.
- No Advisor attempts in control or quiet treatment cases; no missing dispatch or response receipt; all 24 event traces replay.
- Every episode remains within 5 executor requests and 150 seconds; treatment uses at most 16 Advisor attempts total.
- Treatment completion is no more than one below control completion. Preserve all 8 active pairs in the task denominator.

Any process-gate failure stops collection and blocks scoring. Do not repair, resume, or retry the same registration. Score only a fully completed run that passes all process gates; a process-stop result remains unscored. If all gates pass but the paired threshold fails, conclude that this study showed no sufficient task-level gain. If the threshold passes, propose a separately reviewed larger study; do not claim real-world browsing efficacy from synthetic cases.

## Collection gate and budget

1. Obtain Advisor review of this exact draft and revise only before a bank is frozen.
2. Build the distinct bank, registration, and scorer; validate positive and negative scorer controls and blind-key isolation.
3. Obtain a separate Advisor review of the exact registration and scorer, then pass the offline preflight on the exact candidate hashes.
4. Only after both reviews are usable may the 24 episodes run. Keep all raw attempts together and `eval/runs/` out of Git.

**Maximum collection budget:** 24 synthetic episodes, 5 executor requests and 150 seconds per episode, at most 16 active-treatment Advisor attempts, and zero control/quiet Advisor attempts. Offline pre-study and scorer-fixture checks make no task-provider calls. Stop at the first integrity or process-gate failure. No deployment, release, or production action is in scope.

## What would change the next decision

- **Before collection:** unresolved digest/source ambiguity means repair the evidence producer and rerun only offline positive/negative controls; do not build or run the bank.
- **After a valid completed study:** only a passing process gate plus at least 2 net paired active first-action gains and the completion safeguard permits proposing a larger, independently reviewed study.
- **Any gate failure or a missed task threshold:** preserve the run, report the denominator and failure, and do not claim improvement.
