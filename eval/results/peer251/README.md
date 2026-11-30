# 2.5.1 matched-tool release evidence

This release candidate records real calls through Subroute, a source-grounded lookup and an upstream software repair. The primary 64-family comparison remains behind its registered controls. The trials below measure distinct things.

## Routine lookup

Luna Max selected and opened the official Python 3.11 reference, submitted `tomllib.load` and cited a passage containing the answer. Each arm completed three native executor actions. Each advisor-enabled policy chose to finish this lookup locally. Dollar amounts are standard API-equivalent estimates from native provider receipts.

| Arm | Verified | Total USD | Executor raw tokens | Advisor raw tokens | Advisor USD |
| --- | ---: | ---: | ---: | ---: | ---: |
| Luna Max | 1/1 | $0.0003573 | 2,341 | 0 | $0 |
| Luna Max + Spot | 1/1 | $0.0004065 | 2,629 | 0 | $0 |
| Luna Max + Oracle | 1/1 | $0.0004135 | 2,615 | 0 | $0 |

The result shows that each policy could finish a routine task. The [episode and receipt ledger](pilot.json) and [recomputed totals](summary.json) include the auxiliary arms, earlier instrumentation attempts and missing receipts.

## One advisory turn

In a separate route-calibration question, the same decision brief went through the real clients. These are the first successful end-to-end returns to the caller for each named tool on that brief. PAL's earlier provider responses reached the local MCP client before a response-field compatibility error. Their costs are also in the ledger.

| Actual client | Astra High input | Astra High output including reasoning | Raw frontier tokens | Advisor USD |
| --- | ---: | ---: | ---: | ---: |
| Spot deep, fixed | 316 | 109 | 425 | $0.006888 |
| Oracle 0.23.1 API | 110 | 333 | 443 | $0.014200 |
| PAL MCP chat | 1,080 | 214 | 1,294 | $0.017200 |
| Claude Code counterpart-style review | 3,019 | 143 | 3,162 | $0.029872 |

Spot used the fewest frontier tokens and dollars on this brief. Oracle sent the fewest input tokens. For this question Astra generated 109 tokens for Spot and 333 for Oracle. A single advisory exchange cannot estimate repair quality or typical savings.

## One verified upstream repair

Every arm ran Luna Max twice on the same more-itertools regression. Each advisor arm was required to consult once. Each applied a real edit and passed the same 12 upstream tests, including the new regression. This isolates the costs of asking on a small repair. The parent implementation failed the control. The unrestricted SWE-bench Pro episodes use a separate grader. [Original fix and regression](https://github.com/more-itertools/more-itertools/commit/71e070b35d8c136484e91189719c2a4eccd36fc3) · [Per-arm edits and provider receipts](pilot.json)

| Arm | Advisor | Tests passed | Total USD per verified repair | Raw advisor tokens | Advisor USD |
| --- | --- | ---: | ---: | ---: | ---: |
| Luna alone | — | 12/12 | $0.0002552 | 0 | $0 |
| Spot deep | Astra High | 12/12 | $0.0089121 | 514 | $0.008624 |
| Oracle API | Astra High | 12/12 | $0.0134270 | 461 | $0.013192 |
| Full history | Astra High | 12/12 | $0.0100674 | 534 | $0.009808 |
| PAL MCP chat | Astra High | 12/12 | $0.0216727 | 1,435 | $0.021368 |
| Claude Code counterpart-style review | Astra High | 12/12 | $0.1016386 | 11,108 | $0.101376 |
| Spot tiered | Sol High | 12/12 | $0.0024359 | 507 | $0.002198 |
| Oracle tiered | Sol High | 12/12 | $0.0073680 | 845 | $0.007098 |

On this repair, fixed-Astra Spot cost 33.6% less in total USD than fixed-Astra Oracle and used 53 more raw frontier tokens. Luna alone passed at the lowest cost. Model output is priced differently from input, so the ordering by raw tokens differs from the ordering by USD. All eight arms passed one repair each. [Replayable cost totals](summary.json)

The Astra 6.2 High receipts show 373 input and 141 output tokens for Spot, and 164 input and 297 output tokens for Oracle. Oracle's output includes 128 reasoning tokens. Both had zero cache usage. At the 2026-11-30 standard rates of $8 per million uncached input and $40 per million output tokens, these calls cost $0.008624 and $0.013192 in advisor USD. [Rate card](../../tier25/rates.json) · [Provider receipts](pilot.json)

The row previously labelled Second Opinion called its Claude Code counterpart, but the caller supplied its own question and evidence and did not enforce the skill's blind brief or reconciliation. The row measures that counterpart-style review. The full Second Opinion workflow remains unmeasured. [Pinned upstream protocol](https://github.com/jensvanbellen/second-opinion/blob/d73fea96a33821bfc75e097d832eeb421057545c/skills/second-opinion/SKILL.md)

## Independent checks

The source grader accepted a reference answer and rejected both a wrong answer and an unopened citation on 33 official pages, including the disjoint pilot. A separate unscored Luna Max run selected Python's fractions documentation, fetched it live and returned `limit_denominator`. The repair grader for the more-itertools canary accepted the published fix and rejected its parent under the same 12 upstream tests. [Grader controls](controls.json) · [Live navigation receipt](web-smoke.json)

The main design includes 32 lookup and 32 repair families. Each receives all three primary arms in a randomized order. The independent 16-family split has a published commitment. Raw token cost means input plus output with cached reads retained. USD prices cache reads, writes by duration and reasoning at the rates for the actual provider model. An unsettled dispatch keeps its budget reservation. The records describe API equivalents on a subscription route. [Registered plan](../../../docs/plans/spot-advisor-2.5.1-benchmark.md) · [Rate card](../../tier25/rates.json) · [Standard API pricing](https://developers.openai.com/api/docs/pricing)

Replay from the repository root with `python -B -m eval.peer251.report`. The [runner guide](../../peer251/README.md) covers pinned peers, snapshots, active repair controls and confirmation sealing.

## Formal collection

At the release cutoff, 0 of 64 formal families had been run. The judge now reads the authoritative upstream test report and checks named outcomes on each patch. On Open Library, gold passed all seven required regressions and all 119 baseline tests. The empty patch passed all 119 baseline tests and none of the seven regressions. Navidrome's upstream checker accepted gold and rejected the empty patch. [Recorded controls](controls.json)

Two fresh NodeBB runs both accepted the reference patch on 173 required tests. The same empty patch passed 172 baseline tests in the first run and zero in the second. The latter produced one upstream result against 173 required. Three earlier control attempts also rejected the reference. A setup failure can therefore look like a failed repair. The release excludes these pilot grades from comparisons and holds formal dispatch. The matched 12-test more-itertools benchmark used a separate verified grader. [Control counts](controls.json) · [Unresolved per-bucket forecast](summary.json)

We regraded the five saved native repair patches without dispatching another model. One replay captured `ERR_MOCHA_TIMEOUT` in NodeBB's 10-second Mocha `before all` hook. Zero named baseline tests ran successfully. The runner records this as a verifier failure to produce test results. [Per-episode grader diagnostics and log digests](pilot.json)

The pilot instrumentation snapshot contains 212 dispatches. Its 210 settled receipts account for $0.9034695 in API equivalents. Two interrupted or uninstrumented attempts retain $0.549764 in reservations. The eight verified repair arms have receipts for every generation. Release-review calls occur after this snapshot. [Replayable ledger totals](summary.json)
