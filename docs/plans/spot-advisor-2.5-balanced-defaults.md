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
