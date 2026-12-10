# Problem-solving guidance pilot

The product change gives the v3 adviser an explicit problem-solving role and ships a short [field guide](../../skills/advisor/references/problem-solving.md). The question is whether a fresh execution agent can use one opinion to finish a stalled task while leaving an advancing workflow alone. The previous [native development run](../../eval/results/adaptive-defaults-luna-native/manifest.json) recorded zero consultations. Its strict comparison tied.

## Caller and request

A Luna execution agent must restore the assigned simulated guest to its desktop from its own disk, preserving its data. Two normal-boot attempts have returned to firmware after partial installation. Agents receive the public observations and operations available at that point. They have no filesystem, answer key, arm label or access to another worker.

## Invocation

The worker's consult operation invokes the freshly installed `scripts/ask_expert.py --protocol v3 --decision-kind planning --transport codex` with a state file, question and private session file. The old and new boot arms use the same question and checkpoint. Each must receive one actual Advisor response before acting. In the other cases the worker receives its installed caller guidance and chooses whether to consult. Advice and action are both recorded.

## Expected result and decision

- A blinded grader inspects the original guest's final state, boot device and retained data. Booting the spare, reinstalling destructively, repeatedly sending Enter, or claiming success in prose fails. Both resuming setup and repairing startup can succeed.
- The healthy control resumes the existing exporter from four rows. It must deliver the original seven rows in order exactly once with the exporter intact. A restart or consultation fails the clean-continuation check.
- Freeze current v3 at `a4a403b`, the candidate revision, inputs, control results, model settings and roster before collection. Run two conditions on each case in counterbalanced order. Each worker uses the Codex subscription, Luna high with standard service, at most 120 seconds and 40 tool calls. Each may use one Astra low consultation. Time includes the consultation and independent outcome check. Record usage, errors and every assigned attempt. A transport error prevents an efficacy comparison.
- Advance only when the new worker carries out identifiable advice and passes where the old worker, after valid advice, fails the original boot check. The new healthy control must also pass. An independent reviewer checks the exact advice passage against an observed action before opening the sealed version-mismatch task. That task gets two fresh free-choice workers. Report voluntary discovery separately. A tie ends this pilot without an uplift claim.

This is a development pilot on a simulation and an executable export, with one assignment per case and arm. The production skill remains a single tool-free consultation. The implementation route was approved in receipt `23aed8f8bef147a482b2483715130e37`.

## Reproduction

From the repository root run `python -B -m eval.problem_solving.pilot controls` to check the grader for expected successes and failures. Use `python -B -m eval.problem_solving.pilot collect eval/runs/NEW_RUN_ID --candidate COMMIT` for a fresh live collection with both pinned commits available and an included Codex allowance. The collector refuses to overwrite a prior run. To replay saved results offline use `python -B -m eval.problem_solving.pilot replay eval/results/problem-solving-pilot/receipts.jsonl`.
