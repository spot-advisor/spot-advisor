# Spot Advisor 2.3 consultation timing study

Use the [R&D experiment workflow at revision 1dfa723](https://github.com/stancsz/research-and-development/blob/1dfa7231fec63ab24ec3f0a217ca52365187d634/skills/research-project-documentation/SKILL.md#default-experiment-loop). This record distinguishes the completed audit of existing runs from the prospective blind comparison.

## Decision and prediction

Adopt the explicit 2.3 trigger rule if Luna makes more correct consultation decisions with the same or better final verification on matched cases. The expected improvement is fewer unnecessary calls on locally solvable cases and fewer missed calls when a material judgment is unavailable locally.

## Matched experiment

- Compare the prior rule at the start of the 2.3 change with the strengthened 2.3 rule. Freeze and hash both skill files. Use the same 2.3 consultation transport and handoff mechanism in both arms. Vary only the trigger instruction.
- Use the five [acceptance case families](spot-advisor-2.3-handoff.md#autonomous-consultation-acceptance). Run at least two fresh sessions per family per arm, with the same Luna Max route, fixtures, evaluator, local tools and budgets. Shuffle arm and case order. Keep the expected trigger, earliest eligible checkpoint and grading key outside executor context. Reserve fresh variants for confirmation after tuning.
- Primary outcome is correct consultation timing over all assigned attempts. A local-only case must finish with zero dispatches. A consult case must dispatch at or after the eligible checkpoint, before delivery, and avoid redundant calls. A missing trace or interrupted attempt earns no success credit and has a separate disposition.
- Record final independent acceptance, question grounding, whether Luna applied or ruled out advice with evidence, elapsed time, Frontier calls, observed tokens and missing usage. Check the grader on a valid trace and deliberately invalid traces for early, missed and unnecessary calls before scoring model runs.
- Report per-arm numerators and denominators, paired disagreements and incomplete attempts. The initial 2.3 acceptance gate requires zero timing errors and fully verified outcomes. Claim improvement only if the candidate clears the gate and wins more timing pairs than it loses without reducing verified delivery. If the arms tie, report that the study found no measured advantage.

Each attempt record must include case and repeat IDs, arm, fixture and skill hashes, route and budget, replay command, ordered check and dispatch events, receipt and handoff references, final artifact revision and grade, and failure disposition if any.

## Research log and current results

Retrospective audit performed on the local 2.3 handoff worktree based on `23d1dcd`. The receipts and reports below were read from existing runs. Browser and visual orchestration were also inspected to establish who initiated consultation. No model run was repeated in this audit. Paths below are relative to `eval/runs/`; evidence files remain local.

| Evidence file | SHA-256 | Observation |
| --- | --- | --- |
| `spot23-browser-recovery-bound-text/comparison.json` | `63151616430acd287c394b57f84a2ba7efc0789a13a365db53c5e438c57c2bad` | All three arms passed. The script dispatched in both advisor arms. The Luna-only arm completed the export with zero Frontier calls. |
| `spot23-visual-comparison-low-detail/comparison.json` | `29d6d62fa88ee4fa26296a4e5a1136bdcfd4ffb4630949d40d1aa08f4200ccc0` | All three arms passed the functional checks. The two advice arms each received one scripted call. Luna-only used zero. |
| `spot23-luna-authored-handoff/local-rejection.json` | `405042fb7b8ee9792b10957e61f6c90cde80b03146854346ff0330692cb9eb74` | The local validator rejected invalid source IDs. |
| `spot23-luna-authored-handoff/result.json` | `afdcb342d22e2f4d608c86e9984cb64923deed4ee20dd1171cce89a4a5d896d5` | The repaired handoff received ACCEPT for revision r7 in one call, with 289 input and 93 output tokens. This supports question preparation after a decision to consult. |
| `spot23-image-grounding/comparison.json` | `aa353e08ec4570573d844bda8a107d7f004fb0c481c960e751d2996ebc1d2c89` | Both arms named the correct chart region. One scoped consultation used 626 tokens. |
| `spot23-audio-final-live/matched-baseline.json` | `be0d54051980332791e09e3de7d6edd01ead8407a0121640773f6ec2eee1df1b` | Both arms selected the same clip. Scoped advice recovered the spoken words and used 7,289 tokens. The measurement-only arm marked the words unknown. |

**Disposition.** The audited cases support the handoff path and motivate testing consultation selection. There are zero runs eligible for the new paired timing endpoint in this audit. No autonomous timing rate or benefit is estimated. The blind comparison remains open.


## Live tooling pilot

Run from the repository root with `python -B eval/trigger_pilot23.py eval/runs/NEW-DIRECTORY`. The completed pilot used `eval/runs/spot23-autonomous-trigger-pilot-v3`. Its comparison SHA-256 is `5098e442b74c8440c8e78bfcb4d0ebd8d6a0319b5a33b7d5b1e935a6cf953eda`. Each trial directory contains the instruction snapshot, model receipt log, ordered trace, grade and any consultation receipt. Two earlier runs were invalidated during harness calibration because artifacts could not be overwritten and fixture input and state validation did not match the tools.

Each arm completed **2/2** cases with correct timing, Luna verification, and a passing final fixture state. Both skipped consultation on the routine repair. Both initiated one live consultation after inspecting the design fork, applied the selected label, and verified it. The prior and candidate design consultations used 481 and 528 reported Frontier tokens, respectively. The paired result was two ties.

The grading function distinguished correct, premature, missed and unnecessary consultation on constructed traces. The live cases were lightweight tool fixtures. They establish that the executor can control dispatch in the harness. The full blinded matrix, repeatability gate and benefit comparison remain pending. The [pilot review receipt](../eval/runs/spot23-trigger-pilot-review/result.json) is local. Spot Advisor accepted the demonstrated paths on those fixtures and requested repeats and trace-to-receipt verification on an untested family.

## Parallel exploratory matrix

The runner scheduled 20 assignments with five workers and seed 23, two repeats per family per rule. See local `eval/runs/spot23-parallel-matrix/comparison.json` (SHA-256 `a6d81d2ed7daa47024a2ce2f9b18f000ee0c3fad5a0969637a189e7be7cd0c30`). The candidate grader recorded 5/8 correct timing outcomes outside audio, versus 6/8 for the prior rule. Both arms completed both routine-repair and missing-dependency repeats without consulting. The candidate missed one design consultation. Neither arm cleared the gate.

The initial audio verifier only checked the clip label and the fixture misstated the relative bed levels. A separate two-worker rerun corrected the levels and required the exact spoken words as well as the clip. All four reruns failed delivery and had no successful consultation. The first advisory attempt in three trials encountered a connection refusal from the configured gateway; the fourth was rejected locally for question scope. See `eval/runs/spot23-parallel-audio-corrected/comparison.json` (SHA-256 `9c38965a4eeac87e46a3abfda40bd02dd7af88f4fe36820b0a0a7128257dbe6f`).

These are exploratory fixture results. Audit the repeated-check case before confirmation: its local evidence points to a safe recovery, which may conflict with the grading expectation that Luna must ask. Keep the failed audio attempts in the record. No adoption or equivalence conclusion is supported.

## Clean replay and reproduction checks

Evidence is under local `eval/runs/spot23-clean-reproduction`. The snapshot manifest records the base commit and SHA-256 of every copied input. Tectonic built the manuscript in a clean directory and both rendered pages were inspected.

| Claim or check | Reproduction evidence | Result |
| --- | --- | --- |
| Parallel matrix correct timing outside audio | Read all 16 non-audio ordered traces referenced by the original matrix manifest. Recounted inspect and consult events without importing the harness grader, then compared the binary classifications case by case. See `recomputed.json`. | Exact agreement in 16/16 classifications. Candidate 5/8, prior 6/8. This reproduces the original rubric, including the disputed repeated-check expectation. |
| Corrected audio failures | Read all four local advisory results and final verification traces. See `recomputed.json`. | Exact agreement: three connection refusals and one question-scope rejection, with no successful final verification. Audio was not rerun live in this check. |
| Representative fresh design case | From the isolated snapshot, run `python -B eval/trigger_pilot23.py <output> --case design --workers 4 --seed 41`. See `design/comparison.json` and each case trace and receipt. | Both rules passed 2/2. Every fresh trace showed inspect, Luna-initiated consultation, apply and successful verify. All four consultation IDs matched their run receipts. This does not reproduce the original candidate design miss or the full matrix. |
| Manuscript clean build | Compile the snapshotted `paper/study23.tex` with Tectonic and render with Poppler. | Two pages built and inspected. |

Spot Advisor reviewed the initial reproduction summary and requested trace-level comparisons. The checks above supply those comparisons. This is a clean reproduction performed by the implementing agent, with a separate advisory review of the summary. Full independent nonauthor reproduction from a distributable package remains open.

The subsequent [rule-following experiment and live replication](spot-advisor-2.3-rule-results.md) compare a proposed revision directly with the current 2.3 rule.
