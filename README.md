<p align="center">
  <img src="docs/assets/spot-advisor-hero.webp" alt="Spot Advisor: one focused frontier judgment, followed by work and verification in the coding agent's own workspace." width="900">
</p>

<h1 align="center">Spot Advisor</h1>

<p align="center"><strong>Keep the work with your coding agent. Bring in frontier judgment for the hard call.</strong></p>

<p align="center">
  <strong>English</strong> · <a href="README.zh-CN.md">简体中文</a><br>
  <a href="https://spot-advisor.github.io/">Official site</a> ·
  <a href="#try-it-offline">Preview a consultation</a> ·
  <a href="#one-worked-repair">See a worked repair</a> ·
  <a href="#research-and-paper">Research</a> ·
  <a href="docs/install.md">Install</a>
</p>

When local checks leave two plausible next steps, Spot Advisor turns evidence chosen by your coding agent into one focused, tool-free judgment. Your agent decides whether to use the answer, makes the change, and verifies it locally.

**v2.7.1 stable** · v3 decision graph · optional Skill Memory for a verified session-lock recovery. [Release](https://github.com/spot-advisor/spot-advisor/releases/tag/v2.7.1) · [Download the complete skill](https://github.com/spot-advisor/spot-advisor/releases/download/v2.7.1/advisor.zip) · [Skill Memory demo](docs/skill-memory.md)

<a href="#try-it-offline"><strong>Preview a consultation ↓</strong></a>

## Try it offline

**Caller and request:** Ask your coding agent: “A setting explicitly sets <code>False</code>, but the fallback returns the default. Build a v3 <code>single_check</code> preview for this decision and report whether a provider was contacted.”

**Invocation:** This offline preview builds the exact question packet without contacting a model. You need Git and Python; no account or API key is required. Run it from a clean v2.7.1 checkout, or skip cloning if you already have it.

**PowerShell**

    $repo = 'https://github.com/' +
    'spot-advisor/spot-advisor.git'
    $question = 'False still falls back. ' +
    'What should I test?'
    git clone `
    --depth 1 `
    --branch v2.7.1 `
    $repo
    cd spot-advisor
    python `
    skills/advisor/scripts/ask_expert.py `
    --preview `
    --protocol v3 `
    --decision-kind single_check `
    --question $question

<details>
<summary>Bash or zsh</summary>

```bash
repo='https://github.com/'
repo="${repo}spot-advisor/"
repo="${repo}spot-advisor.git"
question='False still falls back. '
question="${question}What should I "
question="${question}test?"
git clone \
--depth 1 \
--branch v2.7.1 \
"$repo"
cd spot-advisor
python \
skills/advisor/scripts/ask_expert.py \
--preview \
--protocol v3 \
--decision-kind single_check \
--question "$question"
```

</details>

**Expected result:** The JSON shows <code>status: preview</code>, <code>live_requests: 0</code>, and an empty <code>attempts</code> list. The <code>packet</code> contains the question and a local-check target; zero live requests means no provider was contacted.

## One worked repair

<picture>
  <source media="(max-width: 640px)" srcset="docs/assets/readme-case-mobile.svg">
  <img src="docs/assets/readme-case.en.svg" alt="Recorded replay of one falsey-override repair: a v2 packet preview made zero calls; one Codex advice call using gpt-6.2-astra suggested checking key presence; the executor made a one-line edit and all four fixture tests passed. The product version, executor model, and independent review were not recorded. This is not a benchmark." width="1200">
</picture>

A configuration explicitly sets <code>False</code>, but a truthiness fallback returns the default. The recorded v2 preview contains 922 characters and makes zero calls. One authenticated Codex consultation using <code>gpt-6.2-astra</code> recommends checking whether the key exists. The executor applies a one-line fix and reruns the same four checks; all pass.

This is a designed replay of one recorded local run, not a screen recording or benchmark. The reply also warned against eagerly evaluating a default that could raise <code>KeyError</code>. The record does not include the product version, executor model, or an independent review. [Recorded transcript and repeatable walkthrough](demo/README.md)

## When to ask

Ask after the intended check has run and dependencies are available, but the evidence still leaves materially different next actions. The skill also permits an ask after the same targeted check fails twice. If a quick local probe can distinguish the options, run it first. The consultation should change a decision, not repeat work the executor can already verify.

1. Reproduce the issue and check what can be settled locally.
2. Select the smallest useful evidence packet; preview it before sending.
3. Ask one focused question about the decision that remains.
4. Let the coding agent choose what to change, then verify the result locally.

The skill does not inspect your repository. Your coding agent selects the evidence, and the advisor answers from that packet without repository tools. A live consultation sends the selected packet to the configured provider; preview lets you inspect it first. Skill Memory is opt-in per workspace; its history is local, and telemetry stays local until you explicitly export it.

Compact packets keep their 4,000-character first-round and 1,000-character follow-up defaults. For a review that needs the complete source text or patch, use <code>--extended-evidence</code> with a v2 state and preview that exact command first. It allows at most 16,000 characters for the whole packet, keeps source text and line endings intact, and rejects overflow before dispatch. Provider-specific request limits still apply.

## What ships today—and the direction

**Today:** v2.7.1 can challenge a failed assumption, suggest a new route, and verify a result with its v3 decision graph. With Skill Memory enabled and a recovery trial explicitly allowed, it can learn one verified predispatch session-lock recovery and reuse it later in the same workspace. The shipped demo uses real interprocess locks and a simulated advisor endpoint; it is not evidence of general coding-skill learning. [Run the recovery demo](docs/skill-memory.md)

**Direction:** let capable local models handle more routine work, carry forward methods that have been verified, and call a frontier model when a hard decision remains. Local-model quality parity, broad method learning, and whole-workflow savings have not been established. **Next proof:** independently grade held-out task passes and full-workflow costs, then verify transfer of a validated method into a fresh session before broadening the learning claim.

## Research: results and limits

The public repair study compares Astra acting alone with Luna Max using Spot Advisor across 48 assignments. Both workflows had **39 / 48** independently graded final passes. Within 15 minutes, Astra passed **39** and Spot Advisor passed **31**. The study did not establish comparable repair quality within its prespecified margin.

For requests with priceable usage receipts, the estimated API-equivalent cost was **$82.82 for Astra alone** and **$4.22 for Luna Max with Spot Advisor**. The Spot Advisor workflow recorded fewer frontier tokens but more total tokens, because most execution usage came from Luna Max.

![Research comparison of priceable-request cost, recorded frontier and total tokens, final passes, and 15-minute passes for the two study arms.](docs/assets/token-comparison.en.png)

| Public repair study | Astra alone | Luna Max + Spot Advisor |
| --- | ---: | ---: |
| Estimated API-equivalent cost of priceable requests (USD) | $82.82 | $4.22 |
| Recorded frontier tokens (millions) | 11.81 | 0.0095 |
| Recorded total tokens (millions) | 11.81 | 58.14 |
| Independently graded final passes | 39 / 48 | 39 / 48 |
| Passes graded within 15 minutes | 39 / 48 | 31 / 48 |
| Tasks with complete usage receipts | 44 / 48 | 40 / 48 |

The estimates apply the study's November 20, 2026 API rates to recorded input, cache reads, cache writes, and output. Four Astra-only requests and eight Spot Advisor requests could not be priced. The estimates describe priceable requests only; full-run cost, net savings, and equivalent repair quality remain unresolved. [Study rate card](eval/pricing.json) · [Request receipts](eval/results/2026-11-20/formal-collection/evidence.jsonl) · [Recorded metrics](eval/results/2026-11-20/formal-collection/metrics.json) · [Run manifest](eval/results/2026-11-20/formal-collection/manifest.json) · [Timing audit](eval/results/2026-11-20/formal-collection/delivery.json)

## Six ways to fix the same bug

All six workflows passed the same 12 tests in one run each. Spot used **483 Astra tokens** and cost **$0.0086425**. Astra running alone used **985 tokens** and cost **$0.0132560**. Oracle used the fewest Astra tokens (351).

![One-run comparison of six ways to repair the same bug.](docs/assets/readme-comparison.en.png)

<details>
<summary>Read or copy all six results</summary>

| Workflow | Total USD | Frontier tokens | Tests passed |
| --- | ---: | ---: | ---: |
| Spot Advisor | $0.0086425 | 483 | 12/12 |
| Oracle | $0.0092560 | 351 | 12/12 |
| PAL | $0.0204817 | 1,421 | 12/12 |
| Full history | $0.0091197 | 512 | 12/12 |
| Second Opinion (review counterpart) | $0.1206935 | 13,764 | 12/12 |
| Astra only | $0.0132560 | 985 | 12/12 |

</details>

The five historical runs paired Luna Max with Astra 6.2 High and required a consultation. The later Astra-only run used Astra 6.2 High for both executor calls. Total USD prices all calls at the same API-equivalent rates; frontier tokens count all Astra input and output. Second Opinion covers only its review counterpart. [Native Astra receipts](eval/results/peer251/continuation-20261130/astra-only/native-receipts.json) · [Independent test result](eval/results/peer251/continuation-20261130/astra-only/regrade.json) · [Historical repair evidence](eval/results/peer251/continuation-20261130/quick-evidence/README.md)

From the root of the [2.5.1 README branch](https://github.com/spot-advisor/spot-advisor/tree/release/2.5.1-rc.3), replay the six rows offline:

    archive='eval/results/'
    archive="${archive}peer251/"
    archive="${archive}continuation-20261130/"
    archive="${archive}calibration-astra"
    python -B -m \
      eval.peer251.quick_report \
      --archive "$archive" \
      --view readme

The next research step is a separately registered non-inferable confirmation set and matched quality and cost gates. The original intended confirmation identities are inferable from public files if its split is valid, so formal collection is on hold. [Integrity finding](eval/results/peer251/continuation-20261130/holdout-inference/README.md)

## First live consultation

Install the skill in [Codex, Claude Code, or another supported host](docs/install.md), then give your coding agent a real decision point:

> Use Spot Advisor on this failing test. Confirm the intended assertion ran and its dependencies are available. If local checks leave two plausible next steps, preview a short packet with the failure and both options. Ask one question that would change your next edit, then verify the recommendation locally.

For a reproducible fixture task, follow the [walkthrough](demo/README.md): run the failing unittest, preview or send one question, apply the checked edit, and rerun <code>python -m unittest -v</code>. A successful result has an <code>ok</code> advisor response and four passing fixture tests. An unavailable or mismatched route must be reported as a failure, not treated as advice.

- **Codex** can use an existing Codex login for text consultations.
- **Claude Code** can use its signed-in local CLI for text consultations.
- **Compatible gateways** support text and, on a vision-capable route, image consultations.

New installations route bounded decisions to Sol Medium, planning and ordinary acceptance to Astra Low, and consequential judgments to Astra High. Verified routine work makes zero calls. Direct skill calls require zero hooks. Automatic counsel in Codex uses three events: <code>UserPromptSubmit</code>, <code>PreToolUse</code>, and <code>Stop</code>. [Codex hook setup](integrations/codex/README.md)

## Research and paper

The 2.5.1 tiered-advice study reported 80.27% lower API-equivalent cost on 20 observed pairs. One first-action regression stopped the study even though both arms completed 17 tasks; this is a limited result, not a general savings claim. [Read the paper](https://github.com/spot-advisor/spot-advisor/releases/download/paper-2.5.1-v1/paper.pdf) · [Reproduce both tables](paper/manuscript251/README.md)

The 2.4 study compares complete records, free summaries, and structured packets on matched tasks. [2.4 paper source and reproduction](paper/compression24/README.md)

Earlier paired repair study by **Stan Chen** · *Frontier Advice or Frontier Execution?*

[Read the arXiv draft (PDF)](paper/spot-advisor-preprint.pdf) · [Research and reproduction](paper/README.md) · [Study protocol](docs/research-protocol.md) · [Cite the software](CITATION.cff)

The linked preprint PDF covers the earlier repair study. The [2.4 evidence package](paper/compression24/README.md) accompanies the multimodal release. The software uses the [MIT license](LICENSE).

## Install and report an issue

Install stable v2.7.1:

    $skill = 'https://github.com/' +
    'spot-advisor/spot-advisor/tree/' +
    'v2.7.1'
    npx skills add `
    $skill `
    --skill advisor `
    --global
    python `
    '<skill-root>/scripts/ask_expert.py' `
    --doctor

To report a problem, include the <code>--doctor</code> version, host, returned status, and the shortest redacted reproduction. [Project issue tracker](https://github.com/spot-advisor/spot-advisor/issues) · [Official site](https://spot-advisor.github.io/)
