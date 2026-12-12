# What does one useful judgment cost?

**Roadmap goal** · [`SA-COST-01`](../ROADMAP.md#now) · [North Star](NORTHSTAR.md)

A coding agent fixing an expiry bug must decide whether to continue locally or ask for help. Prepare one offline comparison sheet that shows what the extra advice buys, what it costs and which missing evidence prevents a decision.

## Offline checkpoint

Run `python -B -m eval.luna85.evidence` from the repository root to reproduce the [comparison sheet](../eval/results/subagent-cost-20261212/README.md). It separates the historical matched tasks, earlier four-arm receipts and native caller observations. The [study protocol](plans/subagent-cost.md) gives the next checks. Live collection is on hold until the exact model route, included-only budget and a separately authorized study packet are available.

## Evidence to reproduce

At `f63ce65`, [the scorer](https://github.com/spot-advisor/spot-advisor/blob/f63ce65d4ef4e45849740f7788e31121587815b8/eval/luna85/score.py) reproduces the [saved baseline](https://github.com/spot-advisor/spot-advisor/blob/f63ce65d4ef4e45849740f7788e31121587815b8/eval/results/luna85-preflight/baseline.json). Recounting the [original records](../eval/results/2026-11-20/formal-collection/evidence.jsonl) by distinct task and arm gives the following results for `swe-bench-pro-v2`.

| Historical arm | Assigned | Passed within 900 seconds | Eventual passes |
| --- | ---: | ---: | ---: |
| Luna with Spot | 48 | 31 | 39 |
| Astra alone | 48 | 39 | 39 |
| Luna alone | Absent | Unknown | Unknown |

The two approaches finished the same number of repairs, but Spot missed more deadlines. The [cost records](../eval/results/2026-11-20/formal-collection/metrics.json) also have gaps. These results cannot establish net savings or isolate the benefit of advice. Keep this cohort separate from development and fresh confirmation. The [preflight manifest](https://github.com/spot-advisor/spot-advisor/blob/f63ce65d4ef4e45849740f7788e31121587815b8/eval/results/luna85-preflight/manifest.json) records the replay inputs and limitations.

## First action on resume

Use a clean checkout containing `eval/luna85`, such as `f63ce65`. From the repository root run the offline baseline and compare its JSON with the saved baseline.

```sh
python -B -m eval.luna85.score baseline
```

## Implementation and acceptance

1. **Start with the expiry case.** Reconcile the original and reference [grader controls](https://github.com/spot-advisor/spot-advisor/blob/f63ce65d4ef4e45849740f7788e31121587815b8/eval/results/luna85-preflight/controls.json). For the same task, checker and budget, lay out Luna alone, Luna with at most one focused consultation, and Astra alone. Show where an inexpensive local probe can skip advice. Mark each unobserved result unknown.
2. **Check the full schedule offline.** Read [the runner](https://github.com/spot-advisor/spot-advisor/blob/f63ce65d4ef4e45849740f7788e31121587815b8/eval/luna85/development.py). Map its six fixtures and permuted arm orders to 18 unique planned rows. Keep development label `spot_advisor_22` distinct from the confirmation label `spot_advisor`. Label a simulated or empty row explicitly. Never count a planned row as a dispatch.
3. **Make each row auditable.** Bind run, revision, task, model, effort, price version, request IDs, independent grade, time through grade and any rescue. Split executor, consultation, retry and verification costs. Count cache and reasoning once. Sum all attempts, including failures, and divide by on-time unassisted passes. Report actual and API-equivalent dollars separately.
4. **Check the decision.** An independent reader must recover the table above, all planned identities and the expiry path. Removing a receipt must leave cost unknown. A missing grade, late result or rescue cannot earn a timely pass. A zero-pass arm cannot produce a unit price. Save the sheet, replay command and discrepancies under `eval/runs/<run-id>/`.

## Limits and recovery

This checkpoint allows offline preparation only, with zero model dispatches and zero provider spend. **Do not run `collect` for an expiry-only check.** It iterates over all six fixtures. If the replay differs, preserve the inputs, compare hashes to the manifest and resume only on a reconciled revision. For a later interrupted run, inspect the original assignment and receipts before any retry.

The [Luna scorecard](https://github.com/spot-advisor/spot-advisor/blob/f63ce65d4ef4e45849740f7788e31121587815b8/docs/plans/spot-advisor-luna-scorecard.md) governs later confirmation. Preserve the target of at least 85 points and the adjusted significance test for a timely gain of at least 5 percentage points over Luna alone. For a cost win, also require at least 39 of 48 timely passes, the 30-minute paired quality lower bound above −10 percentage points versus Astra, complete costs and a lower price per timely verified repair than Astra. These are future gates. Readiness alone leaves savings unmeasured.
