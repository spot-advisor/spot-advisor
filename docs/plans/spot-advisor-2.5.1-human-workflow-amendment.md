# 2.5.1 human-workflow amendment

The downstream human workflow is a software engineer assigning an unfamiliar source lookup or repository repair to a coding agent, then inspecting a verified answer or patch and handling exceptions. This work advances the operator-replacement direction: the agent should gather evidence, request a checkable Advisor decision when needed, act, verify the result and report actionable errors without routine UI operation. The existing [parity](spot-advisor-2.5.1-astra-parity-amendment.md) and [supplementary pilot](spot-advisor-2.5.1-supplementary-pilots.md) plans retain their technical design and historical approval records.

**Caller and request:** Codex: “Run the remaining tiered Oracle repair pilot and return its verified outcome and exceptions.”
**Invocation:** `python -B -m eval.peer251.episode --pilot repair --arm oracle-tiered --folder eval/runs/peer251/native-repair-oracle-tiered-astra --swe-source eval/runs/peer251/swe-source`
**Expected result:** `episode.json`, `grade.json` and settled native receipts show the outcome and model routes, or identify a recoverable error. No person or UI is required.

## Evidence of value

For agents, report verified successes over all assigned cases, errors and unresolved outcomes, plus the number of cases completed without a human handoff when that handoff is actually recorded. Keep the native action trace, verifier and model receipts as evidence. A headless test demonstrates what its isolated executor did; it does not establish the attention spent by a person supervising the wider process.

For people, record actual baseline manual minutes and remaining human minutes for the same workload and output quality, including review, corrections and exception handling. Also record hands-on minutes saved and the number of progress checks, decisions and interventions per case or batch. When both time values are measured and the baseline is positive, manual effort removed is `(baseline manual minutes - remaining human minutes) / baseline manual minutes`. With missing or zero baseline, leave the percentage unmeasured. The current machine-run pilots do not measure a human baseline or the person's monitoring time; they do not support a 90% or hands-on-time claim.

## Continuation

The first tiered Spot NodeBB pilot was already dispatched and completed under the earlier approved packet; preserve its outcome, receipts and original hashes. For the two remaining assignments, freeze a new packet covering this amendment, the unchanged evaluator and controls, and a roster containing only tiered Oracle and Second Opinion. Have Spot Advisor review the human workflow, example, evidence limits and exact new packet hash before dispatch. Check packet and budget before each run, retain all errors and unknown holds, and keep Second Opinion unqualified until each finding is reconciled. The 64-family study requires its own separately reviewed registration and does not open confirmation before the main seal.
