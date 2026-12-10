# Native Luna worker token trial

## Result

This is one preregistered, single-task pilot on the `--json` installer receipt maintenance change. It does not establish general savings or justify changing the shipped High default.

At High, native-first completed faster and had a lower observed all-in token count: 186.108 seconds and 1,184,417 tokens versus 348.144 seconds and 1,241,832 tokens for solo. The independent post-hoc backup check then found a material regression in the High delegated patch: its backup notice broke the JSON-only output case. The architecture pair is not quality-matched, so the observed difference is not evidence of High savings.

At Max, native-first completed in 427.776 seconds with 3,170,553 tokens. Max solo produced an extant patch that passed both checks, but the parent did not return a terminal response by the 720-second cutoff; it was interrupted with 1,477,710 tokens observed including its Advisor request. Its completion time is right-censored above 720 seconds and its final total token cost is unknown. The Max pair therefore shows a completed native-first answer while solo was still incomplete, but it cannot answer whether native-first saved total tokens.

## Per-arm scorecard

All totals count each native thread's final cumulative receipt once and add separately metered Advisor requests. Cached input is included in total input and shown separately. Reasoning is included in output and must not be added again.

| Effort | Architecture | Native parent | Native children | Native total | Advisor | Observed total | Cached input | Input less cache | Output | Time | Outcome |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| High | Solo | 1,237,937 | 0 | 1,237,937 | 3,895 | 1,241,832 | 1,178,240 | 49,636 | 13,956 | 348.144 s; complete; both checks pass |
| High | Native-first | 825,555 | 358,862 | 1,184,417 | 0 | 1,184,417 | 1,104,512 | 70,910 | 8,995 | 186.108 s; complete; frozen pass, post-hoc fail |
| Max | Solo | 1,476,418 | 0 | 1,476,418 | 1,292 | 1,477,710 observed | 1,388,800 | 61,010 | 27,900 | >720 s; interrupted; extant patch passes both |
| Max | Native-first | 1,705,616 | 1,464,937 | 3,170,553 | 0 | 3,170,553 | 3,002,624 | 133,032 | 34,897 | 427.776 s; complete; both checks pass |

The Max solo row is partial. Its terminal total is unknown; 1,477,710 is only the observed cost at interruption. Do not subtract the Max rows as if both represented completed work.

## Fixed-effort and fixed-architecture comparisons

- **High, solo versus native-first:** native-first was 162.036 seconds faster and used 57,415 fewer observed tokens (4.63% relative to High solo), including the solo arm's external Advisor usage. The post-hoc regression means the pair did not meet equal observed quality, so no token-saving claim is made.
- **Max, solo versus native-first:** native-first finished before the 720-second cutoff; solo did not. The Max solo token total is incomplete, so total-token savings are unknown. At interruption, solo had used 1,477,710 tokens and native-first had used 3,170,553 at completion.
- **Solo, High versus Max:** the High solo task completed in 348.144 seconds. The Max solo task was incomplete after 720 seconds, so effort effects on completed task cost or quality cannot be estimated from this pair.
- **Native-first, High versus Max:** Max used 2.68 times the observed tokens and took 2.30 times as long as High. The hard outcomes differed: High failed the supplemental backup check and Max passed it. One run per cell cannot isolate an effort effect.

## Independent grades

The frozen preregistered grader passed all four extant patches. The separate post-hoc backup receipt check passed High solo, Max solo and Max native-first; it failed High native-first. This extra defect is preserved alongside, and does not overwrite, the frozen grade. Max solo's passing artifact does not turn its interrupted native task into a completed run.

## External Advisor and study overhead

Successful external Advisor usage was 3,895 tokens in High solo and 1,292 in Max solo. Both delegated arms recorded zero external Advisor requests. The High-solo usage includes a billable `NEEDS_EVIDENCE` acceptance round followed by final QA; the Max-solo acceptance preflight returned `NEEDS_EVIDENCE` without a provider request before interruption. Study authorization used 2,922 Advisor tokens and is reported separately from the four arms. A text match found in a High-delegated repository search came from a fixture already present in the pinned input revision, not an arm invocation, and was excluded.

The four arms used 7,074,512 observed model tokens in aggregate, including arm Advisor requests. Adding separate study-authorization overhead gives 7,077,434 tokens. This combined number is bookkeeping for the pilot, not a per-task routing estimate.

## Evidence and limits

- [Frozen run manifest](manifest.json) records the pinned revision, packet digest, arm timing, model settings and accounting rules.
- [Native per-thread receipts](native-usage.json) records the eight unique parent/child receipts and confirms each per-thread final cumulative against the response sums.
- [External Advisor receipts](external-advisor-usage.json) keeps arm consultations and authorization overhead separate.
- [Frozen and supplemental artifact grades](artifact-checks.json) records both independent outcomes and patch digests.
- [Replayable patches](patches/) contains each arm's sanitized patch.

All four parents and both children per delegated arm ran on the same shared host, with overlapping arm execution. Cache warmth and host contention may have affected the observations. There is one task, one observation per cell, no repetitions and no estimable P90. No arm was replaced or rerun. This pilot does not support a general claim that native-first workers save total tokens, nor a change from the shipped High default.
