<h1 align="center">Spot Advisor</h1>

<p align="center"><strong>Keep the work with your coding agent. Bring in frontier judgment for the hard call.</strong></p>

<p align="center">
  <strong>English</strong> · <a href="README.zh-CN.md">简体中文</a>
</p>

Your coding agent picks evidence, owns the edit, and verifies locally. Spot Advisor adds one focused judgment for the hard call.

**[v2.7.1 stable](https://github.com/spot-advisor/spot-advisor/releases/tag/v2.7.1)** · v3 decision graph · optional Skill Memory.

<p align="center"><a href="#try-it-offline"><img src="docs/assets/readme-cta.en.svg" alt="Preview a consultation" width="256" height="48"></a></p>

**Future, not yet proven:** local models take on more work and reuse verified methods.

<picture>
  <source media="(max-width: 640px)" srcset="docs/assets/readme-case-mobile.svg">
  <img src="docs/assets/readme-case.en.svg" alt="Recorded replay of one falsey-override repair: a v2 packet preview made zero calls; one Codex advice call using gpt-6.2-astra suggested checking key presence; the executor made a one-line edit and all four fixture tests passed. The product version, executor model, and independent review were not recorded. This is not a benchmark." width="1200">
</picture>

## Try it offline

From a clean checkout of v2.7.1, run this one-line preview:

<p><code>python skills/advisor/scripts/ask_expert.py --preview --protocol v3 --decision-kind single_check --question 'False still falls back. What should I test?'</code></p>

Observed output: <code>status: preview</code> · <code>live_requests: 0</code> · <code>attempts: []</code>.
## Advisor Council mode

Some questions have competing answers and every position matters. Advisor Council mode is an on-demand option in the skill: each reviewer answers independently against the same revision and evidence, writes one JSON opinion, and an offline aggregator reports the shared decision, the dissent, unresolved holds and the acceptance and release-gate state.

<p><code>python skills/advisor/scripts/council.py --opinions skills/advisor/examples/council-opinions --decision-kind release --out council-report.json</code></p>

The aggregator makes no model call, sends nothing and grants no permission. Council opinions are advisory only: an `authority` value in an opinion file is a claim, never a grant, and the existing trusted gate keeps exclusive authority. A disagreement stays visible instead of being averaged away. See [Advisor Council mode](docs/advisor-council.md) for the opinion schema and the decision rules.

## One worked repair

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

## Student workflow on a coding workstation

Some coding hosts run a **Student workflow**: one orchestrator delegates, and separate workers read the code and the sources. This is an **external user workflow** taken from the `agents-md` registry. It is **not** the internal Spot Advisor identity, and it does not describe the Advisor's own routing.

```text
                    Stan
                      │
            Luna / Terra — Orchestrator
                      │
       ┌──────────────┼──────────────┐
       │              │              │
  Astra 6.3          Students      Student Memory
  Master             Workforce     & Qualification
       │              │              │
  Planning           Luna         Who learned what
  Taste              Terra        Quality history
  Demonstration      Sol          Proven competence
  Teaching           Specialists  Cost and efficiency
  Final judgment     QA           Failure patterns
       │              │              │
       └──────────────┴──────────────┘
                Continuous learning
```

In that workflow the orchestrator (Luna or Terra) plans and delegates the reading; it does not read the source material itself. Offload provides the Luna tier for three slots, then a fresh native Luna high worker when the user authorizes it. A named native Astra teaches and performs the final review. Terra and Sol act as specialists where the host allows it. An unavailable or unauthorized role is reported and held, never substituted and never duplicated.

The roles above belong to the host workstation. Spot Advisor keeps its own Advisor identity and its sealed internal roster separate from this workflow.

## What ships today—and the direction

**Today:** v2.7.1 can challenge a failed assumption, suggest a new route, and verify a result with its v3 decision graph. With Skill Memory enabled and a recovery trial explicitly allowed, it can learn one verified predispatch session-lock recovery and reuse it later in the same workspace. The shipped demo uses real interprocess locks and a simulated advisor endpoint; it is not evidence of general coding-skill learning. [Run the recovery demo](docs/skill-memory.md)

**Direction:** let capable local models handle more routine work, carry forward methods that have been verified, and call a frontier model when a hard decision remains. Local-model quality parity, broad method learning, and whole-workflow savings have not been established. **Next proof:** independently grade held-out task passes and full-workflow costs, then verify transfer of a validated method into a fresh session before broadening the learning claim.

## Research: results and limits

The public repair study compares Astra acting alone with Luna Max using Spot Advisor across 48 assignments. Both workflows had **39 / 48** independently graded final passes. Within 15 minutes, Astra passed **39** and Spot Advisor passed **31**. The study did not establish comparable repair quality within its prespecified margin.

For requests with priceable usage receipts, the estimated API-equivalent cost was **$82.82 for Astra alone** and **$4.22 for Luna Max with Spot Advisor**. The Spot Advisor workflow recorded fewer frontier tokens but more total tokens, because most execution usage came from Luna Max.

<picture>
  <source media="(max-width: 640px)" srcset="docs/assets/readme-study-mobile.en.svg">
  <img src="docs/assets/readme-study.en.svg" alt="Table comparing six metrics for 48 assignments: estimated priceable-request cost, frontier and total tokens, final passes, passes within 15 minutes, and complete usage receipts." width="1200">
</picture>

<details>
<summary>Read or copy the study values</summary>

| Public repair study | Astra alone | Luna Max + Spot Advisor |
| --- | ---: | ---: |
| Estimated API-equivalent cost of priceable requests (USD) | $82.82 | $4.22 |
| Recorded frontier tokens (millions) | 11.81 | 0.0095 |
| Recorded total tokens (millions) | 11.81 | 58.14 |
| Independently graded final passes | 39 / 48 | 39 / 48 |
| Passes graded within 15 minutes | 39 / 48 | 31 / 48 |
| Tasks with complete usage receipts | 44 / 48 | 40 / 48 |

</details>

The estimates apply the study's November 20, 2026 API rates to recorded input, cache reads, cache writes, and output. Four Astra-only requests and eight Spot Advisor requests could not be priced. The estimates describe priceable requests only; full-run cost, net savings, and equivalent repair quality remain unresolved. [Study rate card](eval/pricing.json) · [Request receipts](eval/results/2026-11-20/formal-collection/evidence.jsonl) · [Recorded metrics](eval/results/2026-11-20/formal-collection/metrics.json) · [Run manifest](eval/results/2026-11-20/formal-collection/manifest.json) · [Timing audit](eval/results/2026-11-20/formal-collection/delivery.json)

## Six ways to fix the same bug

One repair, one run per workflow. All six passed 12/12 tests; this is not a general ranking.

<picture>
  <source media="(max-width: 640px)" srcset="docs/assets/readme-workflows-mobile.en.svg">
  <img src="docs/assets/readme-workflows.en.svg" alt="Text table of six one-run repair workflows, showing total API-equivalent USD, frontier tokens, and tests passed." width="1200">
</picture>

<details>
<summary>Results, replay and study limits</summary>

| Workflow | Total USD | Frontier tokens | Tests passed |
| --- | ---: | ---: | ---: |
| Spot Advisor | $0.0086425 | 483 | 12/12 |
| Oracle | $0.0092560 | 351 | 12/12 |
| PAL | $0.0204817 | 1,421 | 12/12 |
| Full history | $0.0091197 | 512 | 12/12 |
| Second Opinion (review counterpart) | $0.1206935 | 13,764 | 12/12 |
| Astra only | $0.0132560 | 985 | 12/12 |

Five historical runs paired Luna Max with Astra 6.2 High; a later Astra-only run used Astra for both calls. USD prices all calls at the same API-equivalent rates; frontier tokens count Astra input and output. Second Opinion covers review only.

Replay from the root of the [2.5.1 README branch](https://github.com/spot-advisor/spot-advisor/tree/release/2.5.1-rc.3): `python -B -m eval.peer251.quick_report --archive eval/results/peer251/continuation-20261130/calibration-astra --view readme`.

If the original split is valid, intended confirmation identities may be inferable from public files. Collection is on hold pending a separately registered, non-inferable set with matched quality and cost gates. [Integrity finding](eval/results/peer251/continuation-20261130/holdout-inference/README.md) · [Native Astra receipts](eval/results/peer251/continuation-20261130/astra-only/native-receipts.json) · [Independent test result](eval/results/peer251/continuation-20261130/astra-only/regrade.json) · [Historical evidence](eval/results/peer251/continuation-20261130/quick-evidence/README.md)

</details>

## First live consultation

Install in [Codex, Claude Code, or another supported host](docs/install.md), then ask:

> If this failing test leaves two plausible fixes, preview both with Spot Advisor, ask one decision-changing question, then verify locally.

[Run the fixture walkthrough](demo/README.md) · [Codex hooks](integrations/codex/README.md)

<details>
<summary>Host, routing and fixture details</summary>

Codex can use an existing login; Claude Code uses its signed-in local CLI; compatible gateways support text and vision-capable routes support images.

The fixture walkthrough returns `ok` and four passing tests. An unavailable or mismatched route is a failure.

New installations route bounded decisions to Sol Medium, planning and ordinary acceptance to Astra Low, and consequential judgments to Astra High. Verified routine work makes zero calls. Direct skill calls need no hooks; automatic Codex counsel uses `UserPromptSubmit`, `PreToolUse`, and `Stop`.

</details>

## Research and paper

**2.5.1 tiered advice:** 80.27% lower API-equivalent cost across 20 observed pairs; one first-action regression halted the study. Limited result, not general savings. [Paper](https://github.com/spot-advisor/spot-advisor/releases/download/paper-2.5.1-v1/paper.pdf) · [Reproduction](paper/manuscript251/README.md)

<details>
<summary>Other studies and research links</summary>

Both arms in 2.5.1 completed 17 tasks before the study stopped.

[2.4 context compression](paper/compression24/README.md) · [Earlier repair preprint](paper/spot-advisor-preprint.pdf) · [Research and reproduction](paper/README.md) · [Study protocol](docs/research-protocol.md) · [Cite the software](CITATION.cff) · [MIT license](LICENSE)

</details>

## Install and report an issue

[Download stable v2.7.1](https://github.com/spot-advisor/spot-advisor/releases/download/v2.7.1/advisor.zip) · [Install guide](docs/install.md) · [Issues](https://github.com/spot-advisor/spot-advisor/issues) · [Official site](https://spot-advisor.github.io/)

<details>
<summary>Copy install and doctor commands</summary>

Install: `npx skills add https://github.com/spot-advisor/spot-advisor/tree/v2.7.1 --skill advisor --global`

Doctor: `python '<skill-root>/scripts/ask_expert.py' --doctor`

For issues, include the doctor version, host, returned status, and shortest redacted reproduction.

</details>
