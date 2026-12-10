# Install and Use Spot Advisor

Use the new graph workflow in the [advisor skill](../skills/advisor/SKILL.md) for text consultations. The optional [Codex installer](../integrations/codex/README.md) uses the same tiers on fresh installations. Fixed and tiered options below remain available for existing integrations.


**Spot Advisor** (`spot-advisor`) is a host-agnostic, token-efficient skill ([`skills/advisor/SKILL.md`](../skills/advisor/SKILL.md)) that lets a fast, low-cost coding agent consult a frontier advisor in 1 tool-free turn.

Official release repository: [spot-advisor/spot-advisor](https://github.com/spot-advisor/spot-advisor) Ã‚Â· Website: [spot-advisor.github.io](https://spot-advisor.github.io/).

For version 2.4, use the [install, rollback and first consultation walkthrough](first-consultation-24.md). It covers scoped text, images and original audio from Codex and Claude Code.

---

To install the 2.7.1 skill from a Git checkout and verify the installed caller, follow the [source installation example](release-2.7.1.md#install-from-this-checkout).

## Quick install with the Skills CLI

Install the v2.7.1 release globally for your user account with the Skills CLI.

<code>npx skills add https://github.com/spot-advisor/spot-advisor/tree/v2.7.1 --skill advisor --global</code>

For a manual install, download [advisor.zip](https://github.com/spot-advisor/spot-advisor/releases/download/v2.7.1/advisor.zip) and compare its SHA-256 with [SHA256SUMS.txt](https://github.com/spot-advisor/spot-advisor/releases/download/v2.7.1/SHA256SUMS.txt). Extract the enclosed advisor directory into the host location below. For the optional Codex hooks, use the [same tagged checkout](https://github.com/spot-advisor/spot-advisor/tree/v2.7.1). Run the installed caller with `--doctor` and check for version `2.7.1`.

Use <code>--list</code> to inspect the repository's available skills first. The command installs the skill named <code>advisor</code>; the manual host-specific methods below remain available if you prefer to copy the files yourself.

## 1. Install the Skill

### Codex and other hosts that discover `.agents/skills`

From the repository root in PowerShell:

```powershell
$dest = Join-Path $env:USERPROFILE '.agents\skills\advisor'
New-Item -ItemType Directory -Force $dest | Out-Null
Copy-Item -Path '.\skills\advisor\*' -Destination $dest -Recurse -Force
```

*(Bash on macOS/Linux: `mkdir -p ~/.agents/skills/advisor && cp -R ./skills/advisor/* ~/.agents/skills/advisor/`.)*

### Claude Code

From the repository root in PowerShell:

```powershell
$claudeDir = if ($env:CLAUDE_CONFIG_DIR) { $env:CLAUDE_CONFIG_DIR } else { Join-Path $env:USERPROFILE '.claude' }
$dest = Join-Path $claudeDir 'skills\advisor'
New-Item -ItemType Directory -Force $dest | Out-Null
Copy-Item -Path '.\skills\advisor\*' -Destination $dest -Recurse -Force
```

*(Bash on macOS/Linux: `mkdir -p "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills/advisor" && cp -R ./skills/advisor/* "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills/advisor/"`.)*

### Hosts configured to read `.codex/skills`

From the repository root in PowerShell:

```powershell
$codexDir = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE '.codex' }
$dest = Join-Path $codexDir 'skills\advisor'
New-Item -ItemType Directory -Force $dest | Out-Null
Copy-Item -Path '.\skills\advisor\*' -Destination $dest -Recurse -Force
```

*(Bash on macOS/Linux: `mkdir -p ~/.codex/skills/advisor && cp -R ./skills/advisor/* ~/.codex/skills/advisor/`.)*

Choose one discoverable Codex copy. An existing `SKILL.md.disabled` marks an inactive copy. Claude Code has its own skill directory.

### Set up the optional Codex integration

Select the quiet `deep` profile for decision-based reviews. Starting in 2.5.3 the hooks provide advisory notices and Codex owns permission prompts. The executor can finish verified routine work locally, consult at a material fork, and continue after an ordinary provider failure. A caller-classified critical action requires an affirmative review on its current evidence.

1. Install the advisor skill above and configure a [working text transport](#3-transport-setup---transport). From the root of a checkout containing the [hook installer](../integrations/codex/install.py), run:

   ```sh
   python integrations/codex/install.py --advisor-only
   ```

   The default advisor path is `~/.agents/skills/advisor/scripts/ask_expert.py`. If yours is elsewhere, append `--advisor "/absolute/path/to/ask_expert.py"`. This mode backs up an existing configuration before replacing the user-level hook registrations with exactly three Advisor handlers. To retain other user-level hooks in a shared installation, use `--routing counsel` instead. Direct skill or CLI use requires zero hooks.

2. Open `/hooks` in Codex. Under `UserPromptSubmit`, review, trust and enable **Spot Advisor consultation context**. Under `PreToolUse`, review and trust **Spot Advisor plan review**. Under `Stop`, review and trust **Spot Advisor final QA**. Enable all three and verify their names, sources and trust in a fresh Codex session in the target project. Project-level hooks may also appear there.

3. In a disposable directory, ask Codex to verify a known local file and finish. Then try a lookup with two plausible sources. Have Codex obtain its gate ID with `review_gate.py context`, request one review with `--decision-kind source_lookup`, and read the recommended record. Inspect the local session journal for the provider receipt.

Planning and each QA revision start with five dispatches. To extend an exhausted pool, explicitly pass `--review-limit 10`, then `--review-limit 15` if the next five are also exhausted. For the three-call cap, install with `--review-profile balanced`. A fresh install uses counsel with the deep budget. Reinstalling preserves an existing choice. Upgrade the skill and adapter together. [Codex hook guide](../integrations/codex/README.md) Ã‚Â· [Defaults comparison](plans/spot-advisor-2.5-balanced-defaults.md)

---

## 2. Use the 2.0 text protocol

Save a task state JSON file. Update its revision when the workspace, evidence, or decision changes.

```json
{
  "task_id": "cache-expiry-fix",
  "revision": "1",
  "goal": "Fix cache expiry at the deadline.",
  "phase": "Reproduced the failure",
  "constraints": ["Preserve the public cache interface."],
  "acceptance": ["The focused expiry test and existing suite pass."],
  "evidence": ["Two runs still returned the cached value at time == expiry."],
  "last_advice_outcome": ""
}
```

From the task workspace, use the script from the installed skill. For example:

```powershell
$advisorScript = Join-Path $env:USERPROFILE '.agents\skills\advisor\scripts\ask_expert.py'
python $advisorScript --state-file tmp/advisor-state.json --session-file tmp/advisor-session.json --trigger two_failed_checks --question "Which boundary condition should change?"
```

A state file selects v2 automatically. Check whether the intended test ran and whether its dependencies were available. A successful command with zero tests provides no evidence about the patch.

After an interruption, `python $advisorScript --status --session-file tmp/advisor-session.json` reads the local round budget and receipt, including unknown usage. An unresolved dispatch blocks a duplicate. A completed journal entry can recover a round after a crash.

Reuse the session file for the task. A new v2 session pools `plan` and `planning` phases across the task and otherwise counts by revision. Each pool uses the 5/10/15 limits above. Passing `--max-rounds N` when creating a session selects a fixed session-wide budget. Existing fixed budgets survive upgrades. Advice that passes validation is available in `advice_fields`. The adjacent `.attempts.jsonl` records possible dispatches and provider token receipts.

### Choose a decision kind

```powershell
python $advisorScript --routing tiered --decision-kind query_rewrite --question "Which identifier should the next query include?" --preview
python $advisorScript --routing tiered --state-file tmp/advisor-state.json --session-file tmp/advisor-session.json --question "Which source can settle the discrepancy?"
```

The host sets the decision kind from observed task state. A verified routine task skips the provider. Fixed routing defaults to Terra. Opt-in tiered routing selects Terra for narrow checks, Sol for source or tool conflicts, and Astra for trusted critical decisions; its earlier quality gate did not support making it the universal default. Explicit `--model`, then `CODEX_ADVISOR_MODEL`, then `NORTHSTAR_ADVISOR_MODEL` take precedence, subject to critical-model conflict checks. A host can separately configure ordinary and critical-review models. [Codex hook configuration](../integrations/codex/README.md)

Tiered generation requires an exact returned model ID. Direct Codex accepts text and scoped screenshots. A gateway must list the selected model at `/models` and support the input. For WAV, select the registered audio gateway model or one advertising audio in `input_modalities`. A failed dispatched request consumes a round even when usage is unknown. Each attempt records the policy, classification, tier and override source alongside the provider receipt. Use `--doctor` or `--preview` for an offline inspection. See the [model routing plan](plans/spot-advisor-2.5-model-routing.md).

When a host offers concrete tool calls, register their exact IDs and arguments in a scoped decision's `action_catalog`. Execute the returned `advice_fields.action` on a current actionable receipt. [Action binding example](../skills/advisor/examples/registered-action.md) Ã‚Â· [Paired results and development status](plans/spot-advisor-2.5-model-routing-results.md)

Append `--preview` to inspect the task packet before sending it. The Claude Code route adds a short reply-format reminder. The preview reads the current round and leaves the session and journal untouched. Use `--preview --protocol v2 --question` without either file to see a sample packet offline. On a tight follow-up, the packer keeps the question, constraints and acceptance checks, and excerpts the head and tail of long evidence. Supply a short `decision_focus` in the task state if the full goal leaves insufficient space. A `packet_too_large` result identifies an input to shorten and has an empty attempts list.

For exact local evidence, select `--snippet PATH:FIRST-LAST`, `--diff`, or `--error-tail PATH` from the repository root. Read the included evidence before sending it. Use `--protocol v1` for the original four-line format and image attachments.

---

## 3. Transport Setup (`--transport`)

[`skills/advisor/scripts/ask_expert.py`](../skills/advisor/scripts/ask_expert.py) defaults to `--transport auto`, routing as follows:

1. **Direct Codex (`--transport auto` #1 default / `--transport codex`):** Uses `~/.codex/auth.json` (`codex login`) directly against ChatGPT OAuth for the supported Sol, Astra, Terra and Luna models. No gateway or separate API key is required.
2. **OpenAI-compatible gateway (`--transport gateway`).** Configure `EXPERTS_BASE_URL` and the gateway credential. Text and image routes require both `/responses/input_tokens` and `/chat/completions`. Audio uses bounded PCM bytes and an exact audio-capable model on `/chat/completions`. A scoped screenshot can also use direct Codex vision. See the [tested release paths](release-2.4.md).
3. **Claude Code CLI (`--transport claude`):** Invokes `claude -p --no-session-persistence --tools ""` for text consultations when Codex auth and gateway are unavailable.

---

## 4. Optional Codex CLI / Desktop Appendix

If you run Codex CLI or Codex Desktop with local unrestricted execution, see the optional [Codex Setup Appendix](codex-setup.md) for `config.toml`, OAuth vs. `codex exec` behavior, and Stop-hook gotchas.

[Back to Spot Advisor](../README.md)
