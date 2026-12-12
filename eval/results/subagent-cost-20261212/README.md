# Does one opinion help a cheap child finish more work?

**The current evidence cannot establish that claim or an all-in saving.** The historical studies used different executors and designs. No new native model turns were run.

Recompute the tables with `python -B -m eval.luna85.evidence` at the repository root. The [protocol](../../../docs/plans/subagent-cost.md) specifies the live gates. The [manifest](manifest.json) records provenance and the stop decision.

## Same public repairs, different deadlines

Of Astra’s 39 timely repairs, Luna Max with Spot finished 30 on time (76.9%). 9 were timely only with Astra, 1 only with Spot and 8 with neither. Equal eventual totals hide this difference. This cohort has no solo Luna arm.

Of 8 late Spot passes, 3 had no consultation. Across those late passes, only 28.769 of 8982.201 seconds were logged in consultations. Other agent work took 8208.084 seconds and 745.348 seconds fell outside the agent clock, including setup and grading. Check repeated work at the same blocker before changing the trigger. These timings cannot reveal whether advice changed the amount of later work.

## Earlier four-arm experiment

The unit column below is a descriptive, success-selected sensitivity check. Only 34 identical tasks had timely, metered results in every arm. Each unit cost divides that subset’s recorded executor and advice charges by the same task count. It omits failures outside the subset. The source has no separate native child, retry or verification role fields. These figures cannot identify the savings of the current native workflow.

| Historical arm | Assigned | Timely observed | No result | Failed | Late pass | Unpriced assignments | Advice calls | Common subset USD/task |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Luna Max | 40 | 39 | 0 | 1 | 0 | 0 | 0 | $0.03866 |
| Luna Max + Spot 2.1 | 40 | 39 | 1 | 0 | 0 | 1 | 15 | $0.04492 |
| Luna Max + Spot 2.2 | 40 | 36 | 1 | 1 | 2 | 2 | 0 | $0.04050 |
| Astra 6.2 | 40 | 39 | 0 | 1 | 0 | 0 | 0 | $0.51889 |

Across all assigned Luna and Spot 2.1 pairs, 38 succeeded together on time, 0 only with solo Luna, 1 only with Spot, 0 with neither. The outcome was unknown for 1 pair.

**Of the 14 tasks with a recorded Spot 2.1 consultation, 14 also passed on time with Luna alone.** The number of Spot-only timely wins with a recorded consultation was 0. A comparison of voluntary users alone is subject to selection bias. This small sample cannot isolate the effect of asking.

## Where the caller struggled

- In the public repair records, the next check after usable advice passed 8 times, failed 8 times and was unobserved 1 time. Track an actual follow-up check and record unavailable replies separately.
- In a different small native pilot, 2/2 mandated consultations were made. The advancing exporter received 0/2 optional calls. The separate skill-discovery test never ran. Preserve the option to continue locally.
- A working parent's initial High solution passed the original grade and then passed 0/3 additional boundary checks. After a targeted repair it passed 3/3. These checks were added after the fact. The new pilot uses independent wrong-answer controls up front.

## What remains unknown

No current native pilot, identical-prefix model continuations, development iteration or confirmation was collected. The provisional private roster still needs independent scope, label and duplicate review. Check the exact model catalog and enforce included usage with credit fallback disabled before seeking live authorization. The exploratory USD estimates do not measure a subscription bill.

## What the recorded calls bought

USD at the historical standard API rates. A dash means the evidence is incomplete.

| Workflow | Timely | Final | Priced requests | API-equivalent USD¹ | Per timely repair |
|---|---:|---:|---:|---:|---:|
| astra_only | 39/48 | 39/48 | 753/757 | $82.823872 | — |
| spot_advisor | 31/48 | 39/48 | 1604/1612 | $4.221354 | — |
| luna_only | — | — | — | — | — |

¹ Prices are reconstructed from usage receipts. Missing requests prevent a whole-job estimate. The subscription bill and the incremental value of advice are unknown.

Of 50 planned public tasks, 2 were excluded in the original manifest. 40 pairs have complete usage. At 900 seconds the two workflows shared 30 passes. Astra alone won 9, Spot alone won 1, and both missed 8. Spot covered 76.9% of Astra’s timely successes.

Spot had 21 consultations on 17 tasks. 17 replies were usable. 2 unavailable replies were flagged as applied by the caller. Those flags cannot establish use.

## Legacy development schedule

No dispatches. Every grade, intervention, duration, actual charge and unit cost is unknown. The original six-case schedule uses the v2 compatibility arm. Native v3 trials have separate records.

| Case | First | Second | Third | Budget per arm |
|---|---|---|---|---:|
| expiry-boundary | luna_only | spot_advisor_22 | astra_only | 360 s |
| route-segment-boundary | luna_only | astra_only | spot_advisor_22 | 360 s |
| overlapping-ranges | spot_advisor_22 | luna_only | astra_only | 360 s |
| nested-config-copy | spot_advisor_22 | astra_only | luna_only | 360 s |
| event-replay-tombstone | astra_only | luna_only | spot_advisor_22 | 360 s |
| lru-read-touch | astra_only | spot_advisor_22 | luna_only | 360 s |

## First decision

Run the public expiry check and probe zero at times −1 and 0, an open expiry and a missing key. A decisive check lets Luna continue alone. A remaining fork permits one focused opinion. Require the same protected API, grader and elapsed budget in every arm. A late result, missing grade or rescue cannot qualify. A missing attempt cost or zero timely passes prevents a unit price.

The live transport has changed since the earlier preflight. This replay uses the archived evidence and its original rates. It does not dispatch that collector.
