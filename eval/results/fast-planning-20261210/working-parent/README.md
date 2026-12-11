# What changed when the parent did part of the work

A Codex caller had two independent maintenance tickets. It needed a machine-readable installation receipt and a way to recover a lost asynchronous review ID. The [shared brief](brief.txt) specifies the existing behavior to preserve. These are isolated engineering assignments. Their patches are evidence, not installed product features.

## What the caller could verify

| Workflow | Seconds to tested return | Input + output | Excluding cached input | Installed CLI grade | Three extra checks |
| --- | ---: | ---: | ---: | --- | --- |
| Luna Max alone | 387.276 | 1,159,671 | 90,103 | Pass | 3 of 3 |
| Max parent and High installer worker | 467.252 | 1,573,799 | 104,359 | Pass | 3 of 3 |
| High parent and High installer worker, first return | 143.892 | 802,721 | 58,145 | Pass | 0 of 3 |
| Same High team after a targeted repair | 282.952 | 1,032,831 | 64,255 | Pass | 3 of 3 |

The [simultaneous Max comparison](scorecard.json) missed both targets. Giving a Max parent one worker took 20.65% longer and used 35.71% more tokens than Max alone. The parent used 21 responses and the worker nine, versus 18 for solo. The [previous trials](../followup/manifest.json) also remain failures.

After seeing this result we registered a [separate High observation](default-high/protocol.md), reusing both completed controls. The first High result passed the [original checks](default-high/score.json). Source inspection then exposed three cases the evaluator missed. The CLI accepted a blank second identifier in either position, and an inconsistent reservation could expose another task's review. The [extra probes](boundary.py) failed on the first High patch and passed on both Max patches. All [four results](boundary.json) are retained.

The same High parent received the three failures and corrected only the lookup and its tests. The [corrected result](repair-score.json) used **10.94% fewer measured tokens** and arrived **26.94% sooner** than Max alone on this assignment. Removing cached input from both totals leaves a 28.69% reduction. No monetary cost is inferred. The corrected comparison is a supplemental observation after seeing a defect. It does not replace the original High grade.

## Cost and time

- The coordinator got one common plan before dispatch. Each route is charged its full 9.5475 seconds and 1,261 tokens. Parent time starts at the native task start and ends at the terminal tested return. The High correction includes the elapsed gap between turns, including the independent failure diagnosis and consultation delay. Child time overlaps the parent and is never added twice.
- [Cumulative High receipts](post-usage.json) include the original parent plus the follow-up, 781,055 tokens, and the child once, 248,415. [Three Advisor calls](post-advisor.json) add 3,361, including a 1,040-token invalid answer. Its raw text was unavailable, so its failure cannot be attributed to a particular formatting mistake. The shared plan plus both repair consultations are charged in full. Reasoning is already in output. Response sums agree with each native terminal count.
- Study-only authorization cost 1,176 tokens for the Max pair and 1,645 for High. The experiment coordinator's own analysis, independent grading after return, publication and study QA are outside the measured executing teams. This is a comparison of implementing and returning the checked assignment, not the cost of this whole research chat. [Max manifest](manifest.json) and [High manifest](default-high/manifest.json) record the scope, including a scratch export collision detected and restored from a separately preserved matching digest before scoring.
- These are one task and one observation per route on a shared Windows host. The High run came later, after the Max controls, with a more direct launch instruction and fewer routine updates. Initial worker starts were 15.320 seconds after the High parent and 84.334 seconds after the Max parent. Contention, order, cache warmth and instructions can all affect timing. The native records establish model and effort. They do not independently attest service tier. No general speedup, effort-only effect or blanket advantage for parallel execution follows.

## Decision

Use High for work with known checks. Reserve Max for an unresolved difficult judgment or an explicit request. Give each worker the contract and compatibility check, keep useful work with the parent, and send back only a failing example when a repair is needed. Keep an independent check of identifiers and ownership at integration. The revised split prompt was verified separately through the installed CLI. It was not the treatment in these trials.

## Replay

In a checkout that contains commit `f8c44835711f8df423596027a3a0e402abf86c59`, use Python 3.11 or newer, pytest and Git. From this directory run `python -B replay.py --repair --regrade`. This exports the pinned tree for each patch, runs the original installer and lookup checks, the contributed regression tests and the three extra probes, then recomputes the result. Omit `--regrade` to check the counters and stored results only. Run without `--repair` for the simultaneous Max comparison or with `--high` for the initial High comparison. The High packet references unchanged controls stored in this directory and its own protocol and roster in `default-high/`. Private conversation logs are excluded.

A separate Luna reviewer replayed all four patches and recomputed both totals from the receipts. It flagged that a combined success label could hide the first High failure. The output now names the corrected comparison and lists every snapshot's extra checks.
