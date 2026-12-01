# Astra and Sol repair calibration

Later integrity review found that the original confirmation identities are [inferable from public files](../holdout-inference/README.md) if its split is valid. The confirmation file was not opened; the earlier reference to a sealed assignment below describes file access, not identity secrecy.

Seven pre-registered compulsory consultations and an earlier Luna-only baseline used the same public more-itertools falsey-key repair and the same 12-test verifier. All eight passed. The model and token figures come from settled native receipts in `pilot.json`, repriced with the frozen rate card. Amounts are API equivalents, not subscription invoices; advisor tokens include input and output, including reasoning output. This is one repair family, not a population-level ranking or savings estimate. The Second Opinion row measures its review counterpart, not a reconciled full workflow.

| Run | Total API-equivalent USD | Advisor tokens |
| --- | ---: | ---: |
| Luna alone (earlier run) | $0.0002552 | 0 |
| Spot / Astra | $0.0086425 | 483 |
| Oracle / Astra | $0.0092560 | 351 |
| PAL / Astra | $0.0204817 | 1421 |
| Full history / Astra | $0.0091197 | 512 |
| Second Opinion counterpart / Astra | $0.1206935 | 13764 |
| Spot policy / Sol | $0.0038744 | 652 |
| Oracle policy / Sol | $0.0056191 | 666 |

The [plan and packet approval](../calibration-astra-approval/approval.json) includes the exact source revision, two packet hashes and the Astra High Advisor receipt. Its five Astra and two Sol assignments were checked before collection and reconciled afterward; the run manifests and terminal-response JSONL are retained here. The [individual calibration artifacts](calibrations/) retain each actual advice output and its canary hash. The historical baseline is separately recorded in `pilot.json` and was not rerun for this calibration.

Replay costs and the forecast without model calls:

```sh
python -B -m eval.peer251.report --archive eval/results/peer251/continuation-20261130/calibration-astra
```

At the time of this snapshot, the pilot forecast fit the main and confirmation budgets, but three supplementary repair cells were still missing. The later [tiered Spot](../supplementary-spot-tiered/README.md) and [tiered Oracle](../supplementary-oracle-tiered/README.md) pilots fill two of those cells. A forecast is not a spending guarantee; prior unresolved holds remain in the ledger. No formal family has been scored and the confirmation assignment remains sealed.
