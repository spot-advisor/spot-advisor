# Council evidence

Council mode is an on-demand option for a question that needs more than one opinion. It is not a default, and it does not replace a single decisive consultation.

1. Ask each reviewer the same question against the same revision and the same evidence. Keep every reviewer independent: no reviewer sees another reviewer's answer.
2. Record each answer as one JSON file with `reviewer`, `decision`, `position`, `summary`, `revision`, optional `authority` and optional `holds`.
3. Aggregate the recorded opinions offline:

```sh
python <skill-root>/scripts/council.py --opinions <opinion-dir> --decision-kind <kind> --out <report.json>
```

The aggregator makes no model call and sends nothing. It reports the shared decision, the dissenting reviewers with their positions, unresolved and resolved holds, the reviewed revision, and whether the trusted acceptance or release gate remains open.

Decision rules:

- `ADVISE`, `ACCEPT`, `REWORK`, `NEEDS_EVIDENCE` and `HOLD` are the reviewer's own advisory decision. The council never rewrites it.
- Any unresolved hold or any `HOLD` decision makes the council decision `HOLD`.
- A `REWORK` or `NEEDS_EVIDENCE` decision keeps the council decision `REWORK` or `NEEDS_EVIDENCE` until it is resolved on the same revision.
- When reviewers disagree, the council reports `HOLD` and lists every position. It does not average the answers or pick a winner.
- Offline opinions never authorize a gate. An `authority` value inside an opinion file is a claim by that reviewer, never a grant.
- Acceptance and release stay closed for the council. The existing trusted gate keeps exclusive authority.
- The aggregator reports consensus, holds and gate state; it never grants permission. Advice cannot authorize an action.

Use `--fail-on-hold` in a check to exit non-zero when the council decision is `HOLD` or a reviewer blocked.

Opinion files are plain JSON and can be written by hand, by a host agent, or by a script. Keep them in a private temporary directory when they contain internal evidence, and keep only the aggregate report in a shared location.
