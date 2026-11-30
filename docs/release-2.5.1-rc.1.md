# Spot Advisor 2.5.1-rc.1

A cheaper executor sometimes opens a plausible source that cannot answer the user's question. Spot lets Luna ask for a concrete next query, source or action, then check the result itself. This release candidate adds the evidence needed to compare that behavior against Luna alone and real advisor tools on the same model route.

## What you can use

- Select `--review-profile deep` for five consultations in a planning pool or QA revision. Explicit extensions allow ten and then fifteen. Select `balanced` for three with the last reserved for a critical decision. A verified routine task can finish locally.
- The original candidate included caller-directed routing and fixed-model evaluation. [Routing and profile results](plans/spot-advisor-2.5-model-routing-results.md)
- Run Luna Max, Spot, the released Oracle API tool, PAL's MCP chat and a Claude Code counterpart-style review through the same Subroute gateway. Exact model IDs are discoverable. Native receipts identify the effective model and effort, provider response ID, output ceiling, cache use and reasoning tokens. All attempts have USD reservations before dispatch. [Runner and pinned peers](../eval/peer251/README.md) · [Subroute change](https://github.com/stancsz/subroute/commit/7592459f408d6d6e3aceb4ae6e3f97199101b585)

## What the evidence supports

On one official-document lookup, Luna alone, Luna with Spot and Luna with Oracle all submitted the correct answer with a verified citation. Both advisor-enabled runs stayed quiet. The ledger also records a separate compulsory-consultation code repair using a real upstream regression and a fresh verifier. That control measures the cost of asking on one specific bug. Completion rates and per-success costs across independent families require the registered 64-family experiment. [Measured USD, frontier tokens and verification](../eval/results/peer251/README.md) · [Pre-registered comparison](plans/spot-advisor-2.5.1-benchmark.md)

On the verified more-itertools repair, Luna alone cost $0.0002552. With Astra High, Spot cost $0.0089121 in total and used 514 advisor tokens. Oracle cost $0.0134270 and used 461. Both passed all 12 tests. With Sol High, Spot cost $0.0024359 and Oracle cost $0.0073680 on the same repair. Users can inspect the exact edits, token breakdowns, and the costs of PAL, the Claude Code counterpart and full-history advice in the [release evidence](../eval/results/peer251/README.md).

Correction recorded after publication. The Claude Code comparison did not enforce Second Opinion's blind briefing and reconciliation steps. Its cost is a counterpart-style measurement and cannot establish the full skill's performance. [Method detail](../eval/results/peer251/README.md)

None of the 64 formal task families has been scored. We fixed the adapter to read the same test report that the upstream verifier grades. Open Library's reference patch passed all 126 required checks, and its empty patch passed 119. On NodeBB, one empty-patch run passed the expected 172 baseline checks and failed the regression. A repeat passed **zero** baseline checks, although the reference patch again passed all 173. That inconsistent control invalidates repair comparisons and leaves the registered budget forecast unresolved. The independent confirmation set stays sealed. [Control receipts](../eval/results/peer251/controls.json) · [Budget forecast](../eval/results/peer251/summary.json)

A subsequent replay of a saved patch captured a 10-second timeout in the upstream Mocha setup hook before the named tests could run. The evaluator records this condition separately from a failed patch. [Diagnostic and replayed grades](../eval/results/peer251/pilot.json)

For the one verified repair, the Astra 6.2 High advisor alone cost **$0.008624 with Spot** (373 input + 141 output tokens) and **$0.013192 with Oracle** (164 input + 297 output tokens, including 128 reasoning tokens). Both calls had zero cache reads or writes. The 2026-11-30 standard USD rate was $8 per million uncached input tokens and $40 per million output tokens. The total costs above also include Luna. [Frozen rate card](../eval/tier25/rates.json) · [Native token receipts](../eval/results/peer251/pilot.json)

## 中文说明

当 Luna 连续搜索仍找不到能回答问题的来源时，Spot 可以给出下一条查询词、来源或操作，由 Luna 自己执行并核实。本版本沿用 deep 的 5 → 10 → 15 显式扩展和按决策重要性选择 Terra、Sol、Astra 的路由。比较工具统一使用 Luna Max，主对照统一使用 Astra High。费用表按实际提供方回执计算美元等价成本，计入缓存和推理 token。

一次常规文档查询中，Luna 单独执行、搭配 Spot、搭配 Oracle 都完成了任务，后两组均未触发 frontier。另一个试验让各工具参与修复同一个有上游回归测试的真实问题。这个候选版公开具体任务的收益和代价；正式排名取决于主实验和独立确认集的质量、成本门槛。[对照结果与原始证据](../eval/results/peer251/README.md)

在同一个 more-itertools 修复中，八组都通过了 12 项上游测试。固定 Astra High 时，Spot 总费用为 $0.0089121，Oracle 为 $0.0134270，分别使用 514 和 461 个 advisor 原始 token。Luna 单独执行只花了 $0.0002552。这个任务里，美元费用与 token 数量给出了不同的排序。

正式实验的 64 组任务均未评分，独立确认集继续封存。修复判分器后，Open Library 的官方补丁通过 126 项，空补丁通过 119 项。NodeBB 的官方补丁两次都通过了 173 项，但同一空补丁两次通过的基础检查分别为 172 项和 0 项。这个差异使正式修复排名及整轮预算预测仍无法成立。[判分对照](../eval/results/peer251/controls.json)

单看这次修复的 Astra 6.2 High 顾问费用，Spot 花了 **$0.008624**（373 输入 + 141 输出），Oracle 花了 **$0.013192**（164 输入 + 297 输出，其中含 128 个推理 token）。两次调用均无缓存读写。按 2026-11-30 的标准 API 等价费率，每百万未缓存输入 token 为 $8，每百万输出 token 为 $40。上文的总费用还包含 Luna。[固定费率](../eval/tier25/rates.json) · [原始用量回执](../eval/results/peer251/pilot.json)

Install the tagged candidate and run the caller's `--doctor` command to verify the installed version. [Installation guide](install.md) · [Stable release](https://github.com/spot-advisor/spot-advisor/releases/tag/v2.4.0)
