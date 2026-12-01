# 2.5.1 quick comparison

This is a small, reproducible pilot comparison, not a population-level ranking. One Luna Max repair on the `more-itertools` falsey-key bug used the same 12-test verifier in each run. The five advisor calibrations required one consultation on Astra 6.2 High; Luna alone was an earlier run. All produced the same output, which was [independently regraded](fresh-container-regrade.json) in a fresh container with 12 tests passing and no model calls. The Second Opinion row is its review counterpart, not a reconciled full Second Opinion workflow.

| Path | Repair passed | Total API-equivalent USD | Advisor tokens |
| --- | ---: | ---: | ---: |
| Luna alone | 12 / 12 | $0.0002552 | 0 |
| Spot / Astra | 12 / 12 | $0.0086425 | 483 |
| Oracle / Astra | 12 / 12 | $0.0092560 | 351 |
| PAL / Astra | 12 / 12 | $0.0204817 | 1,421 |
| Full history / Astra | 12 / 12 | $0.0091197 | 512 |
| Second Opinion counterpart / Astra | 12 / 12 | $0.1206935 | 13,764 |

For this single sample, Spot's total was 6.63% below Oracle's and 57.80% below PAL's, but its advisor-token count was 37.61% above Oracle's. Luna alone was cheaper than every compulsory-advice path. The paired test passes establish completion of this repair, not better general quality, typical savings or causal impact. Amounts use the frozen November 30, 2026 standard API-equivalent rate card; they are not subscription invoices. Advisor tokens include input, cached input and output including reasoning. All receipts in these six rows settled; the broader historical pilot also has 17 unresolved requests with $0.9008975 reserved, which are not treated as free or included in these row totals. Human hands-on time and handoffs were not measured.

From the repository root, reproduce the table and percentages from the saved [pilot records](../calibration-astra/pilot.json), [native receipts](../calibration-astra/astra-receipts.jsonl), [approved packet](../calibration-astra-approval/approval.json) and [rate card](../../../../tier25/rates.json):

```sh
python -B -m eval.peer251.quick_report --archive eval/results/peer251/continuation-20261130/calibration-astra
```

The output reports six rows, the model and effort, recorded USD and token totals, the common output hash, and `general_winner_established: false`. Missing, inconsistent or changed evidence causes a nonzero exit. For the pre-collection packet and terminal reconciliation, run `python -B -m eval.peer251.replay_frozen_bundle eval/results/peer251/continuation-20261130/calibration-astra-approval/frozen-inputs.json --checker <rd-workflow>/scripts/study_integrity.py`. The archived `solo-canary.json` preserves the earlier baseline.

To independently rerun the shared patch's 12 tests, install Docker and Git, clone `https://github.com/more-itertools/more-itertools.git` into `eval/runs/peer251/more-itertools`, and make the pinned Python image named in [the regrade record](fresh-container-regrade.json) available locally. Then run:

```sh
python -B eval/results/peer251/continuation-20261130/quick-evidence/regrade.py
```

The command checks the saved output hash and runs the original named tests in a fresh network-disabled container. It does not call a model.

A separate NodeBB pilot used Luna Max plus **Sol High** for both tiered advisors: [Spot](../supplementary-spot-tiered/README.md) and [Oracle](../supplementary-oracle-tiered/README.md) each passed 173 tests. Spot cost $0.04697646 and 1,858 advisor tokens; Oracle cost $0.04626144 and 3,076 advisor tokens. These observations are not the Astra comparison above. A separate [Second Opinion Astra recovery](../supplementary-pilot-approval/human-workflow/recovery-pilot/collection/README.md) delivered after an earlier incomplete attempt; both attempts remain visible. Formal collection and independent confirmation remain open because the original confirmation identities are [inferable from public files](../holdout-inference/README.md) if the original split is valid.
