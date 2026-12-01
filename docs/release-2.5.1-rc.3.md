# Spot Advisor 2.5.1-rc.3

This candidate restores the requested Luna Max and Astra High route for the fixed-model peer study. For a configured host, ordinary advice can use Terra while trusted critical decisions use the separately configured Astra model. Tiered routing is available as an explicit option; an earlier matched study missed one first action and did not justify making it the universal default. [Routing history](plans/spot-advisor-2.5-model-routing-results.md) · [Parity plan](plans/spot-advisor-2.5.1-astra-parity-amendment.md)

The evaluator keeps the same assigned task families and budgets, captures provider receipts during a run, stops before the next formal arm if costs remain unknown, and checks effective models and effort. Terra-only continuation results remain separate from the Astra forecast. The [live preflight](../eval/results/peer251/continuation-20261130/preflight-astra.json) verified five peer routes on Astra High and the Luna Max executor. Publication requires revision-bound final QA. [Continuation evidence](../eval/results/peer251/continuation-20261130/README.md)

On one disjoint repair with 12 upstream tests, all runs below passed. Each advisor run had one compulsory consultation; the solo run was earlier and separate. These are individual pilot observations, not a quality ranking or a typical saving. The Second Opinion row covers its review counterpart; a full comparison also requires independent reconciliation of its findings.

| Run | Total API-equivalent USD | Advisor tokens |
| --- | ---: | ---: |
| Luna alone | $0.0002552 | 0 |
| Spot / Astra | $0.0086425 | 483 |
| Oracle / Astra | $0.0092560 | 351 |
| PAL / Astra | $0.0204817 | 1,421 |
| Full history / Astra | $0.0091197 | 512 |
| Second Opinion counterpart / Astra | $0.1206935 | 13,764 |
| Spot policy / Sol | $0.0038744 | 652 |
| Oracle policy / Sol | $0.0056191 | 666 |

These [registered calibration records](../eval/results/peer251/continuation-20261130/calibration-astra/README.md) include native receipts and replay. In this single sample Spot's total was 6.63% lower than Oracle's and 57.80% lower than PAL's, while Spot used 37.61% more advisor tokens than Oracle. Luna alone was cheaper. The shared output was independently regraded in a fresh container: 12 tests passed. Run the [machine-readable comparison](../eval/results/peer251/continuation-20261130/quick-evidence/README.md) to reproduce each number and its limitations. An earlier Terra calibration recorded $0.0016600 for Spot and $0.0020928 for Oracle on the same repair; its [receipts](../eval/results/peer251/continuation-20261130/calibration/README.md) remain separate. The amounts use the frozen 2026-11-30 standard API rate card and are not a subscription invoice.

A separate [tiered Spot NodeBB pilot](../eval/results/peer251/continuation-20261130/supplementary-spot-tiered/README.md) passed 173 upstream tests for $0.04697646 with one Sol consultation. Human time saved and supervision were not measured; this pilot does not establish a matched quality advantage.

The corresponding [tiered Oracle pilot](../eval/results/peer251/continuation-20261130/supplementary-oracle-tiered/README.md) also passed 173 tests for $0.04626144. Spot used 1,858 advisor tokens and Oracle 3,076; these single-run figures do not establish a general winner. A separate [Second Opinion attempt](../eval/results/peer251/continuation-20261130/supplementary-pilot-approval/human-workflow/incomplete-run/README.md) produced a passing patch but ended incomplete before submission. The candidate reports patch quality and delivered success separately and reserves a 32,768-token Luna Max output ceiling. A separately registered [recovery pilot](../eval/results/peer251/continuation-20261130/supplementary-pilot-approval/human-workflow/recovery-pilot/collection/README.md) delivered and passed 173 tests for $0.31383076, with 29,692 advisor tokens; the earlier failure remains visible. Independent checks covered the review's global, tag and watched findings. Advisor accepted this workflow for a pilot forecast, not a population-level ranking. Stable release acceptance remains open.

No formal family has been scored. A [main-only precheck](../eval/results/peer251/continuation-20261130/formal-precheck/README.md) verified 48 families and 144 assigned cells, but did not verify the confirmation design. The confirmation file was not opened; however, the registered confirmation identities are [inferable from public files](../eval/results/peer251/continuation-20261130/holdout-inference/README.md) if the split is valid and disjoint. Advisor held formal collection and requested a separate preregistration for a fresh non-inferable confirmation set. The registered comparison, independent confirmation and population-level quality and cost claims remain open. This candidate does not establish a general winner. The latest stable release remains v2.4.0 until the applicable gates pass.

## 中文说明

这个候选版恢复了固定模型对照：执行模型使用 Luna Max，各工具的顾问统一使用 Astra High。配置后的宿主可让普通咨询使用 Terra、可信的关键决策使用 Astra。分层路由仍可显式选择；此前对照中它有一次首个行动回归，现有证据不足以把它设为通用默认。

同一个有 12 项上游测试的修复中，Luna 单独执行花费 $0.0002552；强制咨询一次时，Spot/Astra 花费 $0.0086425、Oracle/Astra 花费 $0.0092560。这个样本中 Spot 的总费用比 Oracle 低 6.63%、比 PAL 低 57.80%，但顾问 token 比 Oracle 多 37.61%（483 对 351）；Luna 独立执行更便宜。上表也列出全历史、Second Opinion 审查端和 Sol 分层路径。共同输出在干净容器中重新通过了 12 项测试，但这是单个试点任务，不能证明整体质量或普遍节省。费用按固定 API 费率折算，不是订阅账单。[可复现比较](../eval/results/peer251/continuation-20261130/quick-evidence/README.md) · [此前 Terra 回执](../eval/results/peer251/continuation-20261130/calibration/README.md)

真实预检已验证五种对照路径使用 Astra High、执行端使用 Luna Max。主实验预检核对了 48 个任务族和 144 个单元，但尚未验证确认集的完整设计。确认文件没有打开；不过若原登记的分组有效且互不重叠，其余 16 个身份可以从公开文件推断。Advisor 要求保留原登记，另行登记无法从公开文件推断的新确认集，并在授权后才能开跑。正式任务族尚未评分，排名和稳定版发布须等待适用的质量、成本与复核门槛。[预检回执](../eval/results/peer251/continuation-20261130/preflight-astra.json) · [完整性预检](../eval/results/peer251/continuation-20261130/formal-precheck/README.md) · [身份推断证据](../eval/results/peer251/continuation-20261130/holdout-inference/README.md)

另一个 tiered Spot 的 NodeBB 试点通过了 173 项上游测试，费用为 $0.04697646；人工耗时和监督次数尚未测量，不能据此声称省下多少人工工作量。[试点回执](../eval/results/peer251/continuation-20261130/supplementary-spot-tiered/README.md)

同任务的 tiered Oracle 试点也通过 173 项测试，费用为 $0.04626144；Spot 和 Oracle 分别使用 1,858 和 3,076 个顾问 token。Second Opinion 的一次尝试虽然补丁通过测试，但在提交前中断。候选版现分别记录补丁结果和实际交付，并为 Luna Max 预留 32,768 个输出 token。单独登记的恢复试点完成提交并通过 173 项测试，费用为 $0.31383076，顾问使用 29,692 tokens；此前失败仍保留。针对审查意见的 global、tag、watched 路径另有独立测试，Advisor 接受该流程用于试点费用预测。总体排名和稳定版验收仍待完成。[Oracle 回执](../eval/results/peer251/continuation-20261130/supplementary-oracle-tiered/README.md) · [中断记录](../eval/results/peer251/continuation-20261130/supplementary-pilot-approval/human-workflow/incomplete-run/README.md) · [恢复记录](../eval/results/peer251/continuation-20261130/supplementary-pilot-approval/human-workflow/recovery-pilot/collection/README.md)
