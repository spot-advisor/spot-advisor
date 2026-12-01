# Second Opinion recovery pilot

This is a separately [registered and approved](../approval.json) recovery assignment on one disjoint NodeBB repair. Luna Max ran through Subroute with a 32,768-token output ceiling; its Second Opinion counterpart used Astra 6.2 High. The prior [incomplete attempt](../../incomplete-run/README.md) remains a separate, undelivered outcome with its 24 settled receipts.

The recovery produced a passing patch, a completed terminal response and an explicit submission within the 900-second limit. The blind verifier passed one fail-to-pass test and 172 regression tests; an independent fresh-container [regrade](independent-regrade.json) reproduced all 173. The [33 native receipts](receipts.json) contain 27 executor and six advisor calls: 673,834 executor tokens, 29,692 advisor tokens and $0.31383076 in total API-equivalent USD. All were settled. These figures are one observation, not a population comparison or subscription invoice.

The review raised two findings. The executor's [action trace](actions.json) shows source inspections, its patch and its explicit disposition. Its first full test attempt failed because Redis was not running; after starting Redis it ran one existing sorted-topics test. Three additional global, tag and watched cases were checked independently **after** submission on the same saved patch; they failed before the patch and passed afterward. The [finding map](finding-mapping.json) separates those independent tests from the executor's recorded checks. Advisor initially requested more evidence and then [accepted the mapped workflow for a pilot forecast](qualification-mapping.json); that verdict does not approve formal collection or a general winner.

Replay the saved route, cost, grade and finding evidence without a model call:

```sh
python -B eval/results/peer251/continuation-20261130/supplementary-pilot-approval/human-workflow/recovery-pilot/collection/verify.py
python -B -m eval.peer251.replay_frozen_bundle eval/results/peer251/continuation-20261130/supplementary-pilot-approval/human-workflow/recovery-pilot/reconciled-inputs.json --checker <rd-workflow>/scripts/study_integrity.py
```

The first command prints delivery, 173 tests, 33 receipts and the scoped review verdict; the second reconstructs the approved 62 inputs and reconciles the one assigned terminal. The [branch regression](branch-regression/README.md) can also be repeated in fresh pinned containers. A [later forecast snapshot](../forecast/README.md) estimates all buckets but remains subject to the live ledger's limits.

Human baseline minutes, remaining supervision, progress checks and handoffs were not measured. This pilot does not support a claim of hands-on time saved or 90% automation.
