# Selecting an exact tool call

A host knows the two collection entries available in its viewer. Register them in the trusted v2 task state for this revision. Display labels can be localized. The tool arguments are case-sensitive.

```json
{
  "action_catalog": [
    {"id": "edition-final", "label": "Open the signed edit", "tool": "open_record", "arguments": {"record_id": "ED/7-F", "view": "signed"}},
    {"id": "edition-draft", "label": "Open the editor's copy", "tool": "open_record", "arguments": {"record_id": "ED/7-D", "view": "draft"}}
  ]
}
```

Send the scoped decision using the usual state, session and handoff files. An actionable response selects an ID with a line such as `Do: edition-final`. When the receipt has `status: ok` and `advice_fields.decision: ACTION`, the caller receives the following binding in `advice_fields.action`.

```json
{"id": "edition-final", "tool": "open_record", "arguments": {"record_id": "ED/7-F", "view": "signed"}}
```

The executor invokes this registered call in its own authorized environment and checks the returned record. A changed catalog invalidates in-flight advice. A request for evidence carries no action binding.
