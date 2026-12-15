# Plan evidence

At an unresolved material fork, give the adviser the goal, observations, available options, and one question whose answer changes the next move. Name the user priority or uncertain fact that could change the choice. The executor opens sources, acts only within authorization, and verifies the original outcome.

For v3 planning, use phase `plan`, decision kind `planning`, a state file with the task goal, constraints, acceptance and evidence, and one private session file per task. Keep the revision tied to the artifact inspected. Preview the exact packet locally before dispatch:

```sh
python <skill-root>/scripts/ask_expert.py --protocol v3 --decision-kind planning --state-file <private-state.json> --session-file <private-session.json> --question "How would you design this and why?" --preview
```

Preview sends no request and spends no round. Follow `advice_fields.answer` and any valid graph as guidance; it is not authorization. The full lifecycle and examples remain in the [v3 guide](guide.md#verify-a-v3-decision).
