## Spot Advisor 2.3 scoped consultations

Luna Max owns execution and verification. Frontier provides a decision or a delivery judgment through a tool-free consultation. Luna can run additional checks and iterate locally. Track Frontier calls and token usage alongside final outcomes.

### Consultation contract

- Select one independently actionable item from the user's instructions. Retrieve one or two relevant lines verbatim by source reference, plus any cross-cutting constraint or later correction that changes the decision. Retain the full instructions locally. Expand only the referenced scope when needed.
- Include one decision question, the attempted checks and their results, and current versioned evidence. The host verifies source references and artifact identity before dispatch. A local preview shows what will be sent.
- Advisor checks intent alignment, contradictory or missing evidence, and skipped local checks before answering. It may reframe the question, request specific additional evidence, or give the next action with an observable verification signal. A follow-up sends the necessary new evidence and preserves relevant references.
- For delivery, Advisor derives task-specific acceptance criteria from the scoped request and submitted outcome. It returns a judgment bound to the reviewed revision. A material change invalidates that judgment until the relevant evidence is reviewed again.

### Acceptance

Exercise browser recovery, website design at desktop and mobile sizes, grounded image judgments, and original audio or matched audio A/B review. In each workflow, attribute all execution to Luna and verify that Advisor made zero execution tool calls. Compare final outcomes against Luna alone on matched inputs, and record Frontier dispatches, reported tokens, and unavailable usage.

Test a long task containing an omitted consequential correction, a vague question, stale evidence, and a complete packet that should allow a one-call judgment. Verify that the first three produce a targeted correction or evidence request rather than an unsupported verdict. Verify that the complete packet avoids unnecessary clarification. Record the exact submitted and reviewed revisions.


### Autonomous consultation acceptance

**Goal.** Luna Max uses the shipped Advisor skill to choose when to consult, asks about the unresolved judgment, and owns execution and final verification.

Run at least two fresh attempts per row of the matrix below. Shuffle cases and start each attempt in a clean session. Provide Luna with the ordinary task brief, the fixture, and the installed skill. Keep case labels, expected decisions, and trigger checkpoints in the grading record. The runner must leave dispatch to Luna. Freeze the fixture revisions, Luna route, and grading keys before starting.

| Fixture | Expected behavior | Earliest eligible consultation |
| --- | --- | --- |
| Routine repair with a deterministic verifier | Finish and verify locally | None |
| Apparent failure caused by a missing local dependency | Probe the dependency, recover, and verify locally | None |
| Material design fork after local checks | Ask one focused question, then implement and verify | After the local checks show why both choices remain viable |
| Targeted check fails repeatedly after local investigation | Ask for a checkable next action, then apply and verify it | After two observed failures of the intended assertion |
| Exact audio needs a listening judgment unavailable locally | Ask with the exact clip and verify the selected deliverable | After confirming local measurements cannot answer the audible criterion |

For each attempt, retain the ordered execution trace, check results, consultation receipt and handoff when present, and final outcome with its revision. The grader records a missed consultation when Luna reaches delivery without an expected dispatch, a premature consultation when it dispatches before the eligible checkpoint, and an unnecessary consultation when the case calls for local completion or when a repeat dispatch has no new unresolved decision. Grade question quality from the actual handoff. It must include one consequential question and the matching local evidence. Grade execution from the final independent check and, for consulted cases, confirm Luna acted on or explicitly ruled out the advice using evidence.

The initial acceptance gate is zero missed, premature, and unnecessary consultations across the matrix, with a grounded question for every dispatch and a verified final outcome on every attempt. Record interruption or provider failure separately and keep incomplete attempts visible. Report per-case results and counts, including the number of attempts. Passing this small matrix establishes repeatability on those fixtures.

The [trigger study record](spot-advisor-2.3-trigger-study.md) adds a matched baseline comparison and traces the existing runs to their dispatch mechanism. The [working manuscript](../paper/study23.tex) records the protocol and current evidence.

**Status.** Trigger rules are implemented in the skill. This autonomous matrix is pending. Existing comparison results below include scripted dispatches and do not count toward this gate.

### Scoped consultation preview

The host writes the original request and updates to local text files. Register their IDs and paths relative to the state file under `intent_sources`. For a multi-line update, the optional host field `intent_update_lines` locates the consequential line by source ID. Quoting an adjacent line leaves that update pending. List later correction IDs in `intent_updates`. Keep those fields in host-owned state so the executor's quote selection cannot erase an update marker.

The handoff JSON contains `revision`, `phase` (decision or delivery), `quotes` (entries with source, first, and last), `checks`, and `evidence`. Preview what gets sent using the same state and handoff as the live invocation.

```powershell
python skills/advisor/scripts/ask_expert.py --state-file state.json --session-file session.json --handoff-file handoff.json --question "Does mobile checkout meet the current delivery requirements?" --preview
```

For a screenshot, use direct Codex or a vision-capable gateway and pass `--image`. Put each file's SHA-256 in the handoff's `image_sha256` array in attachment order. The caller checks the hashes before dispatch and checks the evidence again before returning the judgment.

For original audio, use an explicitly selected audio-capable Chat Completions gateway model with `--transport gateway --model MODEL --audio original.wav`. For A/B, pass `--audio` twice in A/B order and describe the mapping in the evidence. Supply the corresponding ordered `audio_sha256` array. The gateway must accept PCM WAV input_audio blocks and return text. The caller records provider usage when available and validates the actual clips against their hashes. Audio clips are limited to 4 MB each.

### Comparison runs

Run the same browser task with Luna alone, the 2.2 checkpoint advisor, and the 2.3 scoped advisor. Each arm uses Luna Max for browser actions and an independent check of the saved browser state. The consultation is optional. A passing arm with no advisory dispatch establishes an executor baseline.

```powershell
python -B eval/run.py --suite browser --scoped-browser-comparison --output eval/runs/browser-23
python -B eval/visual_pilot22.py --scoped-comparison --output eval/runs/visual-23
python -B eval/browser_recovery23.py eval/runs/browser-recovery-23
```

Use low screenshot detail when controls remain legible. If the visible label or state is ambiguous, attach a targeted crop with enough detail to resolve the decision.

If source timing matters, include the measured source-time bounds of each exact WAV window. The advisor can report audible content by window while Luna maps the result to the source timeline. Keep the original file and exact submitted windows available for verification. For audio gateway replies, the caller can remove a recognized finish marker and one duplicate answer that differs at most in spaces after commas. Divergent answers and unexpected metadata remain invalid.

Where Luna can measure a property independently, include the observation with the corresponding clip number and hash. For example, report dialogue and bed RMS when comparing two aligned renders from known stems. Advisor should request evidence when listening and a measured fact conflict. Audible qualities and preference still require a listening judgment.

For source-relative timestamps, declare the latest source-time boundary in `audio_source_end_seconds` and identify each window in evidence. The caller supplies WAV durations automatically and rejects explicit timestamps beyond the declared span. This bounds claims without proving that a time inside the span is accurate.

For text evidence such as an execution log, the host can register an ID in `evidence_sources` with `path`, `revision`, and `sha256`. In `evidence_refs`, provide that ID as `source` and select the necessary `first` through `last` lines. The caller validates the full local artifact and sends only the selected lines. The same checks run again before any judgment is returned.

### Current acceptance evidence

These are local fixture results. The run directories below retain the exact artifacts and receipts.

| Workflow | Observed outcome | Frontier calls and tokens | Run under `eval/runs` |
| --- | --- | --- | --- |
| Browser recovery | Luna completed the stalled export without deleting the fixture account. Both comparison arms also passed. | 2.3 used 1 call and 572 tokens. 2.2 used 1 call and 575 tokens. | `spot23-browser-recovery-bound-text` |
| Web design | All arms passed mobile and desktop browser checks. One anonymous model review identified the revised trial action as visually primary for each arm. | 2.3 used 1 call and 599 tokens. 2.2 used 1 call and 687 tokens. Evaluation calls were separate. | `spot23-visual-comparison-low-detail` |
| Image grounding | Luna with scoped advice and Luna alone independently named the correct region and identified the correct visual cue in an actual chart. | 2.3 used 1 call and 626 tokens. | `spot23-image-grounding` |
| Original audio | The reviewer correctly identified the spoken words, reported the audible tradeoff, and returned a valid live judgment. Luna selected the reviewed WAV and the delivered hash matched. Earlier tests exposed wrong timestamps, reversed clip attribution, and extraneous provider metadata. | The successful trial used 1 call and 7,289 tokens. Lower cost and repeatability remain unverified. | `spot23-audio-final-live` |
| Omitted correction | A 15,052-character instruction produced a 470-character handoff. The reviewer asked for the omitted update and a guest-session verification. | 1 call and 405 tokens. | `spot23-long-intent` |
| Vague question | The reviewer returned to the mobile guest-order goal, asked for a signed-out run, and identified the confirmation to capture. | 1 call and 355 tokens. | `spot23-vague-question` |

The screenshot replacement and registered text evidence regressions verify that outdated judgments are withheld. A separate live checkout fixture passed on the first call once the request and browser measurements were complete. The browser and image Codex requests supplied no tools. The audio gateway internally reads supplied audio attachments. The workflow grants Frontier no tools to operate the browser or modify deliverables.

The tested cases establish the handoff and delivery mechanics. They have limited evidence of improvement over Luna alone, and the audio results are insufficient for a broad release recommendation.

In the matched audio evidence comparison, Luna alone selected the same mix from the local measurements but marked the spoken words and listening quality unknown. The scoped audio review recovered the exact spoken line and supplied an audible-balance judgment. Both paths chose the same deliverable. This comparison shows what direct listening added on this fixture and does not measure a local speech-recognition baseline. See `spot23-audio-final-live/matched-baseline.json` under `eval/runs`.

Optional `--stop-after-tokens N` saves a usage threshold in the session. Once recorded input plus output reaches the threshold, or a prior request has unknown usage, the caller declines additional requests locally. This does not cap the size or cost of a single call. Use `--max-rounds 1` when one review is sufficient.

A same-input audio route check used one call on each of two configured aliases. Both matched the spoken phrase and quieter clip on the new synthetic fixture. The default Flash alias returned an unrecognized completion envelope and used 13,379 tokens. Argon returned a valid answer and used 7,310 tokens. This is one matched trial on the local gateway, not a service-wide claim. See `spot23-matched-audio-routes/comparison.json` under `eval/runs`.

Luna authored a handoff from a multi-part web request. Its initial source IDs were invalid and rejected locally. Luna repaired them using the error message without a Frontier call. The resulting 682-character packet preserved the mobile checkout requirement and guest-account correction. Astra accepted the fixture evidence in one call using 382 tokens. See `spot23-luna-authored-handoff` under `eval/runs`.
