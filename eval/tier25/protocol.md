# Paired model-tier evaluation for Spot Advisor 2.5

This study measures how often Luna chooses a useful first action and completes a source-backed task when a consultation uses the proposed model tiers. The comparator sends the same consultation to Astra. It covers synthetic bounded investigations. The published recovery study has a different bank, authorization and stopping rule. [Approved model routing plan](../../docs/plans/spot-advisor-2.5-model-routing.md)

## Inputs and treatment

Freeze 60 previously unrun families, with fifteen per Terra/Sol × text/scoped screenshot combination. Each family has a distinct question, decision-relevant observation, two plausible source actions, source contents and an exact supported value. The actions represent searches, navigation and local inspection in a deterministic source environment. The synthetic inspection screens are text-bearing UI fixtures. They test reading the displayed state and selecting a source. Open-web retrieval, natural photographs and host trigger detection require separate evidence.

Both arms receive identical original text, source menu, evidence and original PNG bytes. Only the trusted caller receives the classification. Models see neither the gold field nor which source is correct. Source menu order uses a stable hash ordering. Luna sees the actual advisory text with model metadata withheld. The local verifier first scores only executed actions, arguments, the source state and gold. Arm identity is joined to the scores for paired analysis.

Both arms use direct Codex, a low-effort Luna executor with the same two tools, and a medium-effort tool-free v2 Advisor. At most five executor requests, two Advisor consultations and 150 elapsed seconds per arm. An ACTION permits submission. A NEEDS_EVIDENCE permits one local observation and a same-session follow-up. Failed, incomplete and cached requests count. A submission ends the episode. The first action succeeds when the first executed tool retrieves the decisive source. Completion requires a previously inspected decisive source and the correct submitted value. The verifier ignores case and surrounding whitespace. A proposed action in model text earns no credit.

## Registration and spend

Before starting, bind the candidate script, executor transport, runner, scorer, protocol, dated rates, bank, original stimuli and budgets by SHA-256. Use the already stored PNGs for replay. Match previous raw baseline episodes on the complete study fingerprint, original input hash and fixed arm. Lock all matching source receipt hashes before reviewing outcomes. Include matched failures. Older studies with different source banks, budgets, instruments or incomplete receipts are ineligible. Inspect registered matching raw directories in `eval/results`. All other baselines are collected fresh.

The canonical run can start once. Reserve one of 60 new Astra requests durably before each possible generation, including retries or an ambiguous interruption. Each of 15 balanced blocks has one family from each stratum. Seed 250511 fixes order. Alternate treatment-first within a block and reverse order in the next block. Run the four independent pairs concurrently. At each completed block, stop for futility if a paired first-action or completion regression, a routing error, unreplayable evidence or unpriceable request has already made promotion impossible. Record all allocated families and unobserved pairs. This stopping rule saves spend and permits no early success.

## Decision

Replay provider identities, packet and attachment hashes, executor calls, local tool outputs and submissions. Critical downgrades, automatic noncritical Astra calls and quiet provider calls must all be zero in the offline controls. Verify ambiguous or unconfirmed generations consume their budget and never trigger a second dispatch. Count each actual executor and Advisor request, including failed requests. Separate cache reads, 30-minute writes and 12-hour writes at frozen Standard API rates. Unknown usage, write duration, model, price or an incomplete pair precludes adoption.

Within each arm divide total API-equivalent spend by verified completions. A zero-success arm is inconclusive. With all 60 pairs, resample matched families with replacement within each of the four strata 10,000 times using seed 250511. Use the 9,500th sorted cost ratio as the one-sided 95% upper bound. A replicate with an undefined ratio contributes infinity. Eligibility requires an upper bound at most 0.90 and zero individual quality regressions on both endpoints. With 60 independent families and zero regressions the one-sided exact binomial upper bound is approximately 4.87%. Default promotion requires independent verification. Report partial results only as diagnostics.

```powershell
python -B eval/tier25/run.py preflight
python -B eval/tier25/run.py run
python -B eval/tier25/run.py replay
```
