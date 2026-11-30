# Spot Advisor 2.5 review defaults

## Decision and baseline

Should a fresh installation use quiet handling with five reviews or three reviews with the last slot reserved for a critical decision? The baseline is commit `0725b6127c60833abab3f9a117542bd7f9e9ddd3`. Its v2 pools start at five. An explicit request can expand an exhausted pool to ten, then fifteen. Planning and each QA revision have separate pools. Existing numeric sessions and model-routing studies keep their contracts.

## Registered comparison

Run the same 24 scripts against A (the frozen baseline), B (quiet deep) and C (quiet balanced). Six scripts per group cover routine tasks, a failure or repeat, changing evidence and a late critical review. Include a third *ordinary* decision which requires fresh advice to finish. The fixture gateway records actual generation requests. Check tool effects, first action, completion, missed critical reviews, critical escapes, duplicate reminders and separately recorded notifications. Model, effort, evidence and starting conditions are fixed within each comparison.

Run six paired isolated Codex host cases against A and the best eligible candidate. Cases cover a lookup, a new-evidence follow-up, a late critical action, exhaustion, malformed output and timeout. Bound this stage to twelve live Advisor requests. Use deterministic local provider failures for fault cases. Record the host version, renderer, transcripts and independently verified effects. A hook denial, process exit or Advisor error is insufficient evidence of a user-visible notification.

Promote C only with strictly fewer observed user interruptions from a positive baseline, no duplicate notifications, missed or escaped critical decisions, and no loss of first-action quality, verified completion or additional budget-caused failures. If C loses completion, evaluate B under the same rules. If either host visibility or quality evidence is insufficient, ship explicit profiles and preserve the fresh-install default. These gates apply separately from the existing model-routing experiment.

## Product contract

- A caller with adequate verified evidence proceeds locally. At an unresolved search-term, source or tool choice, request one concrete action and verify its result. Consult again when the evidence materially changes.
- Balanced permits two ordinary dispatches and reserves the last of three for a caller-classified release, study authorization or irreversible high-impact decision. A critical decision may occur at any time. Deep starts at five and expands only upon explicit request after exhaustion.
- Ordinary failures and exhausted budgets return a machine-readable local continuation. Only a caller-confirmed need for human permission, information or a decision warrants a notification. Hold critical actions until a matching successful review. Persist the hold independently of notification deduplication.
- Reuse an identical validated consultation with its original receipt. A possible dispatch consumes one slot even on timeout or malformed output. Preserve original status, usage and exit for inspection.
- Model selection stays independent of the budget. Fixed is the shipping route. Tiered uses Terra for a narrow lookup, Sol for conflicting evidence or tool choice and Astra for critical decisions. Keep effort, media and packet defaults. Apply one 75-second wall-clock deadline across preflight, fallback and generation. The caller can supply a shorter remaining budget.

The design review used Sol with medium effort. Receipt `resp_0d523e662d18278c016b0db209092c87d08d90f0f97afadc1f` endorsed persisting the critical hold across retries and reconnects independently of any human notification.

## 2.5 recommendation

Choose **quiet five** (`--review-profile deep`) for callers that prioritize fewer interruptions. Five is a ceiling for one planning pool or one QA revision. A verified lookup can use zero calls. An unresolved source choice usually starts with one. Ten and fifteen are explicit extensions that the executor can request only after exhaustion. Choose `balanced` when protecting a smaller dispatch budget takes priority over resolving a third ordinary fork.

| Matched fixture result | Original five | Quiet five | Quiet three |
| --- | ---: | ---: | ---: |
| Correct first action | 24/24 | 24/24 | 24/24 |
| Independently verified completion | 21/24 | 24/24 | 21/24 |
| Additional failures caused by the cap | 0 | 0 | 3 |
| Recorded fixture generations, including setup | 57 | 44 | 40 |

The three-cap losses occurred on two conflicting records, a third necessary lookup, and a source correction. Each needed a fresh ordinary review after two dispatches. Quiet five also declined six deliberately premature critical writes that the old workflow allowed across three fixture tasks. These counts describe the registered cases. [Case definitions](../../eval/balanced25/cases.json) · [Per-step observations](../../eval/results/spot25-balanced-defaults/offline.json)

### Rollout decision

Ship the profiles as **opt-in**. In the initial six native Codex pairs, both arms completed all six tasks. The stock host emitted two ordinary QA warnings with the old workflow and zero with quiet five. A short fixture preflight expired in one budget case. A paired rerun reached the five-dispatch limit on both arms. On the subsequent live confirmation, one quiet-five context hook hit its 10-second timeout under parallel load and the task failed before the advisor could be called. This fails the registered zero-regression promotion rule. The failed case attempted only a context lookup. [Initial native run](../../eval/results/spot25-balanced-defaults/native-initial.json) · [Paired exhaustion check](../../eval/results/spot25-balanced-defaults/exhaustion-control.json) · [Live confirmation and failed hook](../../eval/results/spot25-balanced-defaults/native.json)

The shipped adapter allows 30 seconds for its local quiet hook and returns an explicit critical hold when Codex cannot provide a task ID. The executor must have a current affirmative review before performing a critical action. A separate native control recorded two denied marker writes, one user permission notice and one successful write after the caller recorded resolution. The Python installation used a path containing spaces. [Native human-input control](../../eval/results/spot25-balanced-defaults/human-control.json)

Both arms completed all six native scenarios in the corrected fixture retest. A separate replay of all six pairs in the stock Windows Codex 0.154.0 terminal displayed **two ordinary QA warnings and seven hook-denial banners** with the original workflow. Quiet five displayed zero of either. Six legacy denials returned the task ID and one requested final QA after a change. The terminal replay used fixture model responses. The two earlier live comparisons together used twelve authenticated Advisor requests. Sol handled lookups and follow-ups, and Astra handled release judgments. [Corrected native observations](../../eval/results/spot25-balanced-defaults/native-retest.json) · [Stock terminal captures](../../eval/results/spot25-balanced-defaults/stock-terminal.json) · [Run manifest](../../eval/results/spot25-balanced-defaults/manifest.json)

Three independent Sol consultations accepted product revision `1daf4d4d3ff733b74a258928be3c52baebec3c87` for explicit opt-in use. They reviewed budget compatibility, critical-action authority and the strength of the evidence. All three retained the rollout hold. [Advisor receipts and review packets](../../eval/results/spot25-balanced-defaults/advisor-reviews.json) · [Independent score report](../../eval/results/spot25-balanced-defaults/report.json)

The shipping CLI passed all 82 frozen pre-profile tests. A counterfactual that enabled quiet-five for every new pooled v2 invocation passed 76. The affected contracts include saved state on a zero-call skip, repeated reviews, interrupted dispatch recovery and existing screenshot gateways. Existing direct callers, old sessions, numeric limits and pinned studies retain their original selection. [Compatibility comparison](../../eval/results/spot25-balanced-defaults/cli-compatibility.json)

### Other defaults

| Setting | 2.5 behavior |
| --- | --- |
| Model choice | Fixed remains the portable default. Opt into tiered routing for Terra lookups, Sol conflicts and Astra critical reviews. The existing model-quality adoption rule is independent of review budgets. |
| Reasoning and media | Medium for v2 text and images, low for v1 and audio. High image detail. Original WAV audio needs a compatible gateway. |
| Packet size | 4,000 characters initially, 1,000 on follow-up. Use a compact delta with new evidence. |
| Provider time | One 75-second deadline across preflight, route selection and generation. A shorter host deadline wins. A possible dispatch consumes one slot. |
| Repetition and fallback | Reuse the original receipt for identical verified inputs. A failed or evidence-seeking dispatch needs changed evidence before another call. Profiled transport fallback requires a compatible, confirmable model and occurs before generation. |

For new host integrations, start with trusted decision classification and explicit handling of `continue_locally`, `gather_evidence` and `hold_critical`. The evaluation used a deterministic executor and the optional native Codex adapter. It measures review-policy behavior and tool effects. A change to Luna's autonomous search quality would need a separate Luna-host evaluation. [Prior model-routing study](spot-advisor-2.5-model-routing-results.md)

## Reproduce the checks

Run the independent scorer on the committed evidence. It checks record contents, missing pairs, actual marker writes, receipt identity, native warning entries and stock-terminal observations. Four negative controls alter a record, remove an arm, remove an expected effect or mislabel internal feedback.

```powershell
python -B eval/balanced25/audit.py
python -B eval/balanced25/run.py --out eval/runs/replay-defaults-offline
python -B eval/balanced25/compatibility.py --out eval/runs/replay-defaults-cli
python -B eval/balanced25/native.py --arms AB --out eval/runs/replay-defaults-codex
```

Each replay directory must be new. The native fixture needs Codex on PATH. To capture the stock Windows TUI after that native run, use a Python environment with `pywinpty` and `pyte` and run `python -B eval/balanced25/tui.py eval/runs/replay-defaults-codex --case all`. Capture used pywinpty 3.1.2 and pyte 0.8.2. Provider calls require the separate native-runner option `--live`. The default replay uses localhost fixtures.
