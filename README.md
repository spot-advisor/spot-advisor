<p align="center">
  <img src="docs/assets/spot-advisor-hero.webp" alt="Spot Advisor: one focused turn, then back to the work. A compact evidence packet goes to a frontier advisor and returns as a next action with a check." width="900">
</p>

<h1 align="center">Spot Advisor</h1>

<p align="center"><strong>Frontier judgment on demand. Then back to the work.</strong></p>

<p align="center">
  <strong>English</strong> · <a href="README.zh-CN.md">简体中文</a><br>
  <a href="https://spot-advisor.github.io/">Official site</a> ·
  <a href="docs/market-position.md">Market position and maturity</a> ·
  <a href="#try-it-offline">Try the offline preview</a> ·
  <a href="demo/README.md">Run the terminal demo</a> ·
  <a href="docs/install.md">Install</a> ·
  <a href="#research-and-paper">Research and paper</a>
</p>

Bring the user's actual problem to Spot Advisor before choosing a diagnosis or implementation. Ask for an independent judgment, a route or critical feedback, then use the answer and its decision graph in the work. Review important deliveries against current evidence. [Agent workflow and example](skills/advisor/SKILL.md)

**v2.7.0 source version.** When work stalls, Advisor can challenge a failed assumption and suggest a different route to the user's goal. The skill includes a ten-book problem-solving guide. [Install from this checkout and inspect the pilot](docs/release-2.7.0.md)

**v2.6.1 stable release.** The executor finds sources, applies fixes and verifies the result. When progress stalls, Advisor helps decide whether to continue, change approach or stop. Saved sessions accept a UTF-8 BOM and report corrupt input before dispatch. [Release notes](docs/release-2.6.1.md) · [Download the skill](https://github.com/spot-advisor/spot-advisor/releases/download/v2.6.1/advisor.zip)

**2.5.1 research paper.** Tiered advice cost 80.27% less on 20 observed pairs. One first-action regression stopped the study even though both arms completed 17 tasks. [Read the paper (PDF)](https://github.com/spot-advisor/spot-advisor/releases/download/paper-2.5.1-v1/paper.pdf) · [Reproduce both tables](paper/manuscript251/README.md)

![Spot Advisor highlights: choosing a new search after two attempts, verifying real advice about a falsey key, and the cost of one passing repair.](docs/assets/readme-highlights.en.gif)

New skill installations use Sol medium for bounded decisions, Astra low for planning and ordinary acceptance, and Astra high for consequential judgments. Verified routine work makes zero calls. Historical comparisons below use their original protocols.

Direct skill calls require zero hooks. Automatic counsel in Codex uses three events: `UserPromptSubmit`, `PreToolUse` and `Stop`. [Install, verify or remove the three hooks](integrations/codex/README.md)

## Six ways to fix the same bug

All six workflows passed the same 12 tests. Spot used **483 Astra tokens** and cost **$0.0086425** in total. Astra running alone used **985** and cost **$0.0132560**. Oracle used the fewest Astra tokens (351).

![One-run repair comparison. The expandable table below contains all six rows.](docs/assets/readme-comparison.en.png)

<details>
<summary>Read or copy the comparison table</summary>

| Workflow | Total USD | Frontier tokens | Tests passed |
| --- | ---: | ---: | ---: |
| Spot Advisor | $0.0086425 | 483 | 12/12 |
| Oracle | $0.0092560 | 351 | 12/12 |
| PAL | $0.0204817 | 1,421 | 12/12 |
| Full history | $0.0091197 | 512 | 12/12 |
| Second Opinion (review counterpart) | $0.1206935 | 13,764 | 12/12 |
| Astra only | $0.0132560 | 985 | 12/12 |

</details>

Each workflow ran once on this repair. The five historical runs paired Luna Max with Astra 6.2 High and required a consultation. The later Astra-only run used Astra 6.2 High for both executor calls. Total USD prices all calls at the same API-equivalent rates. Frontier tokens count all Astra input and output. Second Opinion covers its review counterpart. [Native Astra receipts](eval/results/peer251/continuation-20261130/astra-only/native-receipts.json) · [Independent test result](eval/results/peer251/continuation-20261130/astra-only/regrade.json) · [Historical repair evidence](eval/results/peer251/continuation-20261130/quick-evidence/README.md)

From the root of the [2.5.1 README branch](https://github.com/spot-advisor/spot-advisor/tree/release/2.5.1-rc.3), replay the six rows offline.

```sh
python -B -m eval.peer251.quick_report --archive eval/results/peer251/continuation-20261130/calibration-astra --view readme
```

The next research step is a separately registered non-inferable confirmation set and the matched quality and cost gates. The original intended confirmation identities are inferable from public files if its split is valid, so formal collection is on hold. [Integrity finding](eval/results/peer251/continuation-20261130/holdout-inference/README.md)

Install v2.6.1 with <code>npx skills add https://github.com/spot-advisor/spot-advisor/tree/v2.6.1 --skill advisor --global</code>. Run the installed caller with `--doctor` to check its version. [Offline preview](#try-it-offline) · [Terminal demo](demo/README.md)

## When to use it

Ask when the intended check ran and its dependencies are available, but the evidence still leaves materially different next actions. The skill also allows an ask after the same targeted check fails twice. If a quick local probe can distinguish the options, run it first. A consultation should change a decision, not repeat work the executor can already verify.

## How the workflow fits together

~~~mermaid
flowchart TB
    A["Coding agent reproduces the issue and checks dependencies"] --> B{"Can a local check settle the next move?"}
    B -->|Yes| F["Continue locally and verify"]
    B -->|No| C["Preview compact evidence and ask one focused question"]
    C --> D["Frontier advisor returns a judgment and a check"]
    D --> F
    classDef executor fill:#e8f1e9,stroke:#35815f,color:#274c3b
    classDef advisor fill:#e8edfb,stroke:#385bca,color:#20283a
    class A,B,F executor
    class C,D advisor
~~~

The skill does not inspect your repository on its own. Your coding agent selects the evidence, and you can preview the exact packet before sending it. The advisor answers from that packet without repository tools.

Compact packets keep their 4,000-character first-round and 1,000-character follow-up defaults. For a review that needs the complete source text or patch, use `--extended-evidence` with a v2 state and preview that exact command first. It allows at most 16,000 characters for the whole packet, keeps source text and line endings intact, and rejects overflow before dispatch. Provider-specific request limits still apply.

## Try it offline

Give Codex or Claude Code this task: “Run the Spot Advisor preview for the `False` override bug below. Return the packet and verify that it made no model calls.” With Git and Python installed, the agent can run the following. If the checkout already exists, run the last line from its root.

~~~sh
git clone --depth 1 --branch v2.6.1 https://github.com/spot-advisor/spot-advisor.git
cd spot-advisor
python skills/advisor/scripts/ask_expert.py --preview --protocol v3 --decision-kind single_check --question "A config test expects False but gets the default. The code uses overrides.get(name) or defaults[name]. What should I change and how should I check it?"
~~~

Check that the JSON reports `status: preview`, `live_requests: 0` and an empty `attempts` list. Its `packet` contains the question, constraints and verification target. The preview needs no account or API key.

## Teach Spot Advisor a recovery

With [Second Brain for Agent Skills](docs/skill-memory.md), Spot Advisor learns from a verified lock recovery and can reuse it in a fresh session. Run the local demo to see the lesson, both runs, and the correlated telemetry.

## See one consultation

A configuration explicitly sets <code>False</code>, but the code returns the default. Here is a condensed reply from a live consultation.

| Reply field | What the coding agent gets |
| --- | --- |
| **Verdict** | Check whether the key exists. A false value can be an explicit override. |
| **Do** | Use <code>overrides[name] if name in overrides else defaults[name]</code>. |
| **Verify** | Check that <code>False</code>, <code>0</code>, and <code>""</code> survive, and a missing key uses the default. |
| **Risk** | An explicit <code>None</code> will also survive. Check how callers use it. |

That answer gives the executor a specific edit and targeted checks, while surfacing a contract question about <code>None</code>.

## Make your first live call

[Install the skill](docs/install.md) in Codex, Claude Code, or another supported host. Give your coding agent a concrete decision:

> Use Spot Advisor on this failing test. Confirm the intended assertion ran and its dependencies are available. If two plausible next steps remain after local checks, preview a short packet with the failure and both options. Ask one question that would change your next edit, then verify the recommendation locally.

For a reproducible live task, follow the [fixture walkthrough](demo/README.md): the agent runs the failing unittest, invokes the noninteractive advisor CLI, applies the checked edit, and reruns `python -m unittest -v`. A successful result has an `ok` advisor response and four passing fixture tests; an unavailable or mismatched route must be reported rather than treated as advice.

- **Codex** can use an existing Codex login for text consultations.
- **Claude Code** can use its signed-in local CLI for text consultations.
- **Compatible gateways** support text and, on a vision-capable route, image consultations.

See the [transport and credential requirements](docs/install.md#3-transport-setup---transport) for setup details. The executor remains responsible for implementation and verification.

## Research: tokens, price estimates, and verification

The public repair study compares Astra acting alone with Luna Max using Spot Advisor across 48 assignments. Both workflows had 39 independently graded passes out of 48. Within 15 minutes, Astra passed 39 and Spot Advisor passed 31. The study did not establish comparable repair quality within its prespecified margin.

For requests with priceable usage receipts, the estimated API-equivalent cost was **$82.82 for Astra alone** and **$4.22 for Luna Max with Spot Advisor**. Spot Advisor recorded far fewer frontier-model tokens but more total tokens, because most execution tokens came from Luna Max.

![Charts compare estimated API-equivalent cost, frontier tokens, and total tokens for the two public repair workflows.](docs/assets/token-comparison.en.png)

| Public repair study | Astra alone | Luna Max + Spot Advisor |
| --- | ---: | ---: |
| Estimated API-equivalent cost of priceable requests (USD) | $82.82 | $4.22 |
| Recorded frontier tokens (millions) | 11.81 | 0.0095 |
| Recorded total tokens (millions) | 11.81 | 58.14 |
| Independently graded passes | 39 / 48 | 39 / 48 |
| Passes graded within 15 minutes | 39 / 48 | 31 / 48 |
| Tasks with complete usage receipts | 44 / 48 | 40 / 48 |

The estimates apply the study’s November 20, 2026 API rates to recorded input, cache reads, cache writes, and output. Four Astra-only requests and eight Spot Advisor requests could not be priced. These results describe priceable requests; full-run cost, net savings, and equivalent repair quality remain unresolved. [Study rate card](eval/pricing.json) · [Request receipts](eval/results/2026-11-20/formal-collection/evidence.jsonl)

Astra completed grading sooner on all 36 issues both workflows passed. The study results and limitations are in the [recorded metrics](eval/results/2026-11-20/formal-collection/metrics.json), [run manifest](eval/results/2026-11-20/formal-collection/manifest.json), and [timing audit](eval/results/2026-11-20/formal-collection/delivery.json). The [chart generator](eval/render_readme_charts.py) rebuilds the comparison graphic.

## Product and research values

- **User control:** the executor selects evidence, chooses whether to ask, applies advice, and verifies the work.
- **Focused intervention:** consult only when local checks leave a meaningful decision fork.
- **Inspectability:** preview the packet and require a checkable next action.
- **Reproducible evidence:** connect every quantitative claim to committed evaluation artifacts.
- **Honest limits:** separate task quality, time, frontier tokens, total tokens, and priceable cost; keep missing receipts visible.

[Market position and maturity](docs/market-position.md) · [Official site](https://spot-advisor.github.io/)

To report a problem, include the version from `--doctor`, the host, the returned status and the shortest redacted reproduction. [Project issue tracker](https://github.com/spot-advisor/spot-advisor/issues)

## Research and paper

The 2.4 study compares complete records, free summaries and structured packets on matched tasks. [2.4 paper source and reproduction](paper/compression24/README.md)

Earlier paired repair study by **Stan Chen** · *Frontier Advice or Frontier Execution?*

[Read the arXiv draft (PDF)](paper/spot-advisor-preprint.pdf) · [Research and reproduction](paper/README.md) · [Study protocol](docs/research-protocol.md) · [Cite the software](CITATION.cff)

The linked preprint PDF covers the earlier repair study. The [2.4 evidence package](paper/compression24/README.md) accompanies the multimodal release. The software uses the [MIT license](LICENSE).
