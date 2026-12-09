# Session recovery verification

A calling agent can read a UTF-8 session saved with a byte order mark. Run the status command on the original session before retrying a consultation.

```sh
python -B skills/advisor/scripts/ask_expert.py --status --session-file SESSION
```

For a valid session, check the returned round against the saved round. For truncated JSON, status and consultation exit with code 1 and return a bug report with the exception type and JSON position. The session reader preserves the file and reports zero dispatches. Keep the session and its receipt journal together. Restore a verified copy if available and rerun status before resuming.

## Reproduce the recovery check

```sh
python -B -m pytest -q -p no:cacheprovider tests/test_advisor.py -k status_recovers_bom
```

The December 9 caller check used a BOM-encoded session at round 2 and a truncated fixture containing a private field. Status returned round 2 for the valid session. Both status and consultation returned a redacted error for the truncated fixture. All three runs preserved the input bytes. The failed consultation produced no receipt journal.

Adaptive route selection has a separate acceptance check. In the local Qwen screen, both versions delivered four of six runs and neither delivered either stalled run. The checkpoint for enabling the new defaults is a fresh paired Luna trial. The [product scorecard](spot-advisor-luna-scorecard.md) remains at 60/100 against the 85-point target.
