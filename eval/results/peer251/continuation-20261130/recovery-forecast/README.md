# Recovery forecast snapshot

This pre-formal snapshot distinguishes the interrupted Second Opinion pilot's passing patch from its incomplete terminal and absent submission. Its 24 receipts are settled; delivered success is false. The prior attempt and the [Advisor-reviewed recovery](../supplementary-pilot-approval/human-workflow/incomplete-run/README.md) are retained. No formal family has been scored.

The forecast uses a 32,768-token Luna Max ceiling and adds a per-call output-headroom allowance to the observed executor call count. At this snapshot, main projects $42.63511296 against $80, confirmation $14.21170432 against $30, and the $25 supplementary forecast remains unresolved because the Second Opinion repair cell is incomplete. This is a planning heuristic, not a guaranteed cap. The ledger retains 17 unresolved prior requests as $0.9008975 in open reservations. Human time and handoffs were not measured.

Replay the recorded USD, token and delivery fields without model calls:

```sh
python -B -m eval.peer251.report --archive eval/results/peer251/continuation-20261130/recovery-forecast
```

The [snapshot hashes](snapshot.json) bind the exported records and source files. A new pilot requires its own frozen packet, native-receipt-backed Advisor approval and pre-study integrity check.
