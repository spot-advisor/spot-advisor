# Qualified recovery forecast

Later integrity review found that the original confirmation identities are [inferable from public files](../../../../holdout-inference/README.md) if its split is valid. The confirmation file was not opened; the earlier reference to a sealed assignment below describes file access, not identity secrecy.

This snapshot retains both the [undelivered original](../../incomplete-run/README.md) and the [separate delivered recovery](../collection/README.md). The recovery's finding map and native receipts received a scoped [Advisor acceptance for pilot forecasting](../collection/qualification-mapping.json). No formal family has been scored.

The 32,768-token Luna ceiling and observed-call output headroom yield estimated main $42.63511296 / $80, confirmation $14.21170432 / $30 and supplementary $23.07888552 / $25. These are projections, not guaranteed limits: task length and call counts can vary. The live ledger reserves before each dispatch. At this snapshot 468/485 pilot requests had settled, with $2.62719830 known and $0.90089750 held for unknown receipts. Human time and handoffs are unmeasured.

Replay the saved USD, token, delivery and forecast fields without model calls:

```sh
python -B -m eval.peer251.report --archive eval/results/peer251/continuation-20261130/supplementary-pilot-approval/human-workflow/recovery-pilot/forecast
```

The [snapshot hashes](snapshot.json) bind the source and exported records. The formal study still requires its own frozen registration, integrity checks and revision-bound authorization; its confirmation assignment remains sealed until the main analysis.
