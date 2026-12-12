# Release proof for Spot Advisor

**Start every release on HOLD.** Apply this rule to every version, including patch releases and prereleases. Decide before creating a release tag, packaging for distribution or publishing. A merge to a development branch or main can proceed without a release. If a merge would publish, apply this check before merging.

The release owner must show both what Spot adds to a low-cost child agent and how much it costs to deliver the same work as the frontier model. Use the [matched study protocol](https://github.com/spot-advisor/spot-advisor/blob/a21fe606b861188525c9f27e9e48b48f9d778704/docs/plans/subagent-cost.md) and its [48-task scorecard](https://github.com/spot-advisor/spot-advisor/blob/a21fe606b861188525c9f27e9e48b48f9d778704/docs/plans/spot-advisor-luna-scorecard.md). Record the exact protocol revision used.

## Freeze the candidate and the comparison

1. Record the proposed version, source commit, installed skill digest, runtime, tool permissions, models and efforts, rate card, run ID and confirmation attempt. Bind the schedule, grading controls and sealed task commitment to the freeze digest before dispatch. Require a passing preflight and a separate `study_authorization` ACCEPT bound to each split’s freeze digest before collection. The current protocol allows $0 in extra charges. Stop if paid credits could be used.
2. Run the expiry and advancing-export pilot, then the separate 12-task development stage. Preserve failed attempts and record each change and its measured effect. Freeze the selected candidate before opening confirmation tasks.
3. Verify provenance privately. Exclude earlier workloads, development tasks, duplicates, near duplicates and known prior displays, including title fragments in preparation outputs. A candidate index alone cannot establish who saw a title. Hold on unresolved exposure. Preserve the original seal and any failed result. A new attempt needs a separately registered, disjoint holdout and the next attempt index.
4. Use **144 fresh repairs and 432 assignments** in balanced order. Use 36 per stratum across boundary conditions, state/cache, compatibility and cross-module logic. Fix 12 per stratum for the scorecard before dispatch. Each repair goes to all three arms under identical tools, time limits and blind independent grading.

| Arm | Fresh child agent |
| --- | --- |
| A | Luna High alone |
| B | Luna High with the installed candidate and at most one optional Spot consultation with Astra 6.3 Low |
| C | Astra 6.3 Medium for the whole task |

A fresh Luna High parent forwards the same brief and waits. Verify the actual routes and tool traces. Count startup, advice, waiting, retries and grading from assignment to independent verdict. Keep every assignment in the analysis. Human or parent rescue invalidates autonomous delivery.

## Require every result below

Use the protocol’s one-sided significance level `0.05 / 2^k` for confirmation attempt `k`, starting at 1. Record estimates, numerators, denominators and confidence bounds. A point estimate alone cannot pass a bound.

| Test | Required evidence on this candidate |
| --- | --- |
| Added value over solo Luna | B’s 15-minute pass rate exceeds A’s by at least **5 percentage points** and passes the exact one-sided paired McNemar test. |
| Same work as Astra | Divide timely passes shared by B and C by all timely C passes. The exact binomial **lower bound is at least 90%**. |
| Cost per timely delivery | Divide each arm’s total API-equivalent USD by its own timely independent passes. The **upper bound on B/C is at most 0.20** using 10,000 stratified paired bootstrap draws of intact triples with seed 20261212. |
| Final quality | At 30 minutes the conservative paired lower bound for B minus C is **strictly above −10 percentage points**. |
| Prespecified 48-task subset | Require **at least 85/100** and **at least 39/48** timely B passes. Also pass the scorecard’s adjusted added-value and quality tests, complete cost and token checks, and lower unit cost than C. |

Reconcile unique requests for parents, children, advice, failed attempts, retries and verification against actual usage. Price caching and reasoning once. Report all three totals, non-timely spend, common-success comparison, savings fraction and quality change per dollar saved. Keep actual billed USD separate. Missing receipts, unknown grades, nonpositive arm costs, zero denominators or undefined resamples mean **HOLD**.

## Review usability and reproduce the decision

- Trace discovery, appropriate abstention, missed and unnecessary consultations, evidence quality, actionable replies, independent verification, repeated failures and rescues. Include success and failure traces. Check what the child actually changed after advice. Compare continuing alone with advice from an identical workspace and conversation, with equal remaining tools and the same accrued time and cost. A simulated fork or a tool call after advice cannot establish benefit.
- Commit a sanitized evidence bundle under `eval/results/<study-id>/`. Include the manifest and hashes, replay inputs and command, usage receipts, patches, grades, usability findings, failed or interrupted assignments, scorecard and gate decisions. Keep raw traces and sealed identities private.
- From the frozen checkout, an independent reviewer reruns the report with the retained run directory and the independently recorded digest. Compare the full assignment ledger, scores, USD and bounds with the published evidence.

```sh
python -B -m eval.luna85.study report RUN_DIRECTORY --freeze-sha256 FREEZE_SHA256
```

Require `split=final`, `assigned=432`, `ungraded=0`, `reconciled=true` and `statistical_gates_passed=true`. The report leaves independent reproduction and QA to the reviewer. Record the replay result and **three independent Spot Advisor final QA ACCEPT receipts** for the same frozen candidate and evidence.

## Record the release decision

In the release PR or decision record, link the version and candidate digest, study bundle, each test result, usability review, independent replay and three QA receipts. Compare the intended release contents with the tested candidate again before tagging. A change to the candidate requires new proof.

| Situation | Decision |
| --- | --- |
| Missing arm, failed threshold, unresolved exposure, stale approval or evidence from an earlier candidate | **HOLD**. Record the specific gap and keep the current release. |
| Only historical replay, preflight, tests or pilot results are available | **HOLD**. These checks cannot establish the release outcomes. |
| Every requirement passes on the exact candidate and the record is complete | **Evidence passed**. Obtain separate release authorization before publishing. |

Keep unsupported savings or capability claims out of both READMEs, release notes and the paper.
