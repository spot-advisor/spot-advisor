# Advisor Council mode

Council mode is an on-demand option inside the Advisor skill. Use it when a question has genuinely competing answers and every position matters, not as a default replacement for one decisive consultation.

## What it does

1. Each reviewer answers the same question independently, against the same revision and the same evidence. No reviewer sees another reviewer's answer.
2. Each answer is recorded as one JSON opinion file.
3. An offline aggregator combines the recorded opinions. It makes no model call, sends no network traffic and grants no permission.

Council opinions are advisory only. They can show consensus, disagreement and holds, but they never open the acceptance or release gate: the existing trusted gate keeps exclusive authority.

## Exact invocation

```sh
python skills/advisor/scripts/council.py --opinions <opinion-dir-or-files> --decision-kind <kind> --out <report.json>
```

Run the shipped example without any provider account:

```sh
python skills/advisor/scripts/council.py --opinions skills/advisor/examples/council-opinions --decision-kind release --out council-report.json
```

The report contains the shared decision, the dissenting reviewers with their positions, unresolved and resolved holds, the reviewed revision, and the acceptance and release-gate state. Add `--fail-on-hold` to exit non-zero when the council decision is `HOLD` or a reviewer blocked.

## Opinion schema

```json
{
  "reviewer": "reviewer-a",
  "decision": "ADVISE",
  "position": "One sentence on the decisive tradeoff.",
  "summary": "Short basis for the decision.",
  "revision": "r1",
  "authority": "none",
  "holds": [{"reason": "an unresolved critical action", "resolved": false}]
}
```

- `decision` is one of `ADVISE`, `ACCEPT`, `REWORK`, `NEEDS_EVIDENCE`, `HOLD`.
- `authority` is `none`, `acceptance` or `release`. It is a claim by that reviewer and is reported back; it never opens a gate.
- `holds` may be plain strings or objects with `reason` and `resolved`.

## Decision rules

- The council never rewrites a reviewer's decision and never averages positions.
- Any unresolved hold or any `HOLD` decision makes the council decision `HOLD`.
- A `REWORK` or `NEEDS_EVIDENCE` decision keeps the council decision `REWORK` or `NEEDS_EVIDENCE` until it is resolved on the same revision.
- Disagreement is reported as `HOLD` with every position listed.
- Offline opinions never grant acceptance or release. Two matching `ACCEPT` opinions, even with `acceptance` and `release` authority strings, leave `acceptance.granted`, `release_gate.authorized` and `release_gate.release_granted` false.
- For `release`, `high_impact_irreversible` and `study_authorization` decision kinds, the release gate is reported as required and stays closed for the council.

## Scope and limits

- The aggregator reads recorded opinions only. It cannot ask a model, collect an opinion or approve anything.
- It reports claims, consensus and holds; a human or the owning trusted gate still performs the gated action.
- Opinion files can contain internal evidence. Keep them in a private temporary directory and share only the aggregate report.

## High-level comparison

Some council tools orchestrate several live models inside one session and cost tokens per call. This mode stays offline: it adds no model call and no cost, and it introduces no new authority beyond the reviewers you already ran.
