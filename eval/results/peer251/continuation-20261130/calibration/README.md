# One-repair Terra calibration

This is a cost calibration, not a ranking of the tools. All eight runs repaired the same [more-itertools regression](https://github.com/more-itertools/more-itertools/commit/71e070b35d8c136484e91189719c2a4eccd36fc3) and passed the same 12 tests. The solo baseline was run separately. Each other run required one consultation; a consultation could contain multiple model requests. Executors used Luna Max and advisors used Terra 6.1 High through Subroute. The two policy-labelled arms used that same advisor model.

| Run | Total USD | Advisor USD | Advisor tokens |
| --- | ---: | ---: | ---: |
| Luna alone | $0.0002552 | $0 | 0 |
| Spot | $0.0016600 | $0.0013910 | 591 |
| Oracle | $0.0020928 | $0.0017990 | 491 |
| PAL | $0.0032572 | $0.0029780 | 1,514 |
| Full-history advice | $0.0018011 | $0.0015760 | 604 |
| Claude Code counterpart-style review | $0.0256314 | $0.0253040 | 25,664 |
| Spot policy-labelled arm | $0.0015026 | $0.0012480 | 544 |
| Oracle policy-labelled arm | $0.0029437 | $0.0026500 | 666 |

For this one repair, Spot's total was 20.7% below Oracle's, while Spot used 20.4% more advisor tokens. Luna alone also passed; Spot cost about 6.5 times as much as the solo run in this forced-consultation control. These observations do not establish a general winner, quality advantage, or typical saving. The counterpart-style run does not establish the complete Second Opinion workflow's performance.

The [pilot subset](pilot.json) retains all 26 native receipts for these eight runs; the [summary](summary.json) replays their amounts from the [frozen rate card](../../../../tier25/rates.json). Each run's output hash matches the passing reference in the [positive and negative grader controls](controls.json), which were [rechecked](controls-recheck.json). The summary's `all_pilot_instrumentation` field refers only to this subset, not the complete study ledger. Prices are API-equivalent USD, not a claim about the subscription invoice. The [continuation record](../README.md) tracks outstanding holds and formal-study status.

The earlier control CLI ignored its `--output` argument during that recheck. The original control was copied before the command and restored byte for byte afterward; the recheck is retained separately. The runner now honors `--output` and refuses to overwrite an existing control record.

The card uses standard short-context API rates frozen on 2026-11-30 and rechecked against [OpenAI pricing](https://developers.openai.com/api/docs/pricing) on 2026-12-01. For one million uncached input/output tokens, the respective rates are $0.10/$0.50 for Luna and $1/$5 for Terra; the card separately prices cache reads and writes. Reasoning tokens are included in output tokens.

```sh
python -B -m eval.peer251.report --archive eval/results/peer251/continuation-20261130/calibration
```
