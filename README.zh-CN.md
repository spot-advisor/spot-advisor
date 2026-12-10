<h1 align="center">Spot Advisor</h1>

<p align="center"><strong>把执行留给你的 coding agent。关键分岔上，再请前沿模型给个判断。</strong></p>

<p align="center">
  <a href="README.md">English</a> · <strong>简体中文</strong>
</p>

由 coding agent 选择证据、修改代码并本地验证。Spot Advisor 只在难点上提供一次聚焦判断。

**[v2.7.1 正式版](https://github.com/spot-advisor/spot-advisor/releases/tag/v2.7.1)** · v3 决策图 · 可选 Skill Memory。

<p align="center"><a href="#离线预览"><img src="docs/assets/readme-cta.zh-CN.svg" alt="离线预览一次咨询" width="256" height="48"></a></p>

<strong>未来方向，尚未验证：</strong>本地模型承担更多工作，并复用已验证的方法。

<picture>
  <source media="(max-width: 640px)" srcset="docs/assets/readme-case-mobile.zh-CN.svg">
  <img src="docs/assets/readme-case.zh-CN.svg" alt="一次假值覆盖问题的记录回放：v2 材料预览为 922 字符且未调用模型；一次使用 gpt-6.2-astra 的 Codex 咨询建议检查键是否存在；执行者只改一行，同一组 4 项 fixture 测试全部通过。产品版本、执行模型和独立复核均未记录。这不是基准测试。" width="1200">
</picture>

## 离线预览

在 v2.7.1 的干净检出目录运行这一行：

<p><code>python skills/advisor/scripts/ask_expert.py --preview --protocol v3 --decision-kind single_check --question 'False still falls back. What should I test?'</code></p>

实际 JSON 显示 <code>status: preview</code>、<code>live_requests: 0</code> 和 <code>attempts: []</code>，没有联系模型服务商。
## 一次真实修复

配置明确设成了 <code>False</code>，代码却因真假回退而返回默认值。记录中的 v2 预览包含 922 个字符，未调用模型。一次使用 <code>gpt-6.2-astra</code> 的 Codex 咨询建议检查键是否存在。执行者只改一行，再次运行原来的四项检查，全部通过。

这是一段根据一次本地记录制作的回放，不是屏幕录像，也不是基准测试。回复还提醒不要提前求值可能抛出 <code>KeyError</code> 的默认表达式。记录中没有产品版本、执行模型或独立复核。[记录文本与可重复的演示步骤](demo/README.md)

## 什么时候值得问

先确认目标检查确实运行，相关依赖也可用。如果证据仍对应着会导致不同修改的下一步，或同一个针对性检查已经连续失败两次，就可以考虑咨询。如果一个快速的本地检查足以区分方案，先做检查。咨询应该帮助执行者作出新的判断，而不是重复它已经能够验证的工作。

1. 复现问题，先完成本地能判断的检查。
2. 只挑选有用的证据，并在发送前预览材料。
3. 针对仍未决定的分岔，只问一个聚焦的问题。
4. 由 coding agent 决定是否修改，再在本地验证结果。

技能不会自行读取仓库。你的 coding agent 选择发送哪些证据，顾问只依据这份材料作答，不会调用仓库工具。真实咨询会把选中的材料发给你配置的服务商；预览可以先查看完整材料。Skill Memory 按工作区显式启用，学习记录保存在本地；遥测也留在本地，只有你明确导出时才会发送。

精简材料默认限制为首轮 4,000 字符、后续轮次 1,000 字符。如果审查需要完整源码或补丁，可在 v2 状态下使用 <code>--extended-evidence</code>，并先用相同命令预览。整个材料上限为 16,000 字符，保留源码文本和换行符，超限时会在发送前拒绝。服务商自身的请求限制仍然适用。

## 今天已交付的能力与长期方向

**今天：**v2.7.1 可以挑战失效假设、建议新路线，并通过 v3 决策图核验结果。启用 Skill Memory 并显式允许恢复试验后，技能可以从一次已验证的会话锁恢复中学习，并在同一工作区的后续调用中复用。演示使用真实的进程间锁和模拟顾问端点；它不能证明技能已经会广泛学习编程方法。[运行恢复演示](docs/skill-memory.md)

**方向：**让有能力的本地模型承担更多日常工作，保留经过验证的方法，只在难题仍有分岔时调用前沿模型。本地模型能否达到与前沿模型相当的质量、能否广泛积累方法，以及全流程能否节省成本，都尚未得到验证。**下一步证据：**对留出任务独立评分并记录完整流程成本，再验证已确认的方法能否迁移到新会话，然后才扩大方法学习的结论。

## 研究结果与限制

公开修复研究比较了 Astra 独立执行与 Luna Max 搭配 Spot Advisor，共 48 项任务。两种流程的独立最终评测均通过 **39 / 48**。在 15 分钟内，Astra 通过 **39** 项，Spot Advisor 方案通过 **31** 项。研究没有证实两种修复质量落在预先设定的等效范围内。

只看用量回执足以估算价格的请求，Astra 独立执行折合 **82.82 美元**，Luna Max 搭配 Spot Advisor 折合 **4.22 美元**。Spot Advisor 方案记录到的前沿模型 Token 更少，但总 Token 更多，因为大部分执行用量来自 Luna Max。

<picture>
  <source media="(max-width: 640px)" srcset="docs/assets/readme-study-mobile.zh-CN.svg">
  <img src="docs/assets/readme-study.zh-CN.svg" alt="48 项任务的六项指标表：可计价请求估算费用、前沿与总 Token、最终通过、15 分钟内通过和回执完整任务数。" width="1200">
</picture>

<details>
<summary>查看或复制研究数据</summary>

| 公开修复研究 | Astra 独立执行 | Luna Max + Spot Advisor |
| --- | ---: | ---: |
| 可计价请求折合的 API 等价费用（美元） | $82.82 | $4.22 |
| 已记录的前沿模型用量（百万 Token） | 11.81 | 0.0095 |
| 已记录的总用量（百万 Token） | 11.81 | 58.14 |
| 独立评测最终通过 | 39 / 48 | 39 / 48 |
| 15 分钟内通过评测 | 39 / 48 | 31 / 48 |
| 用量回执完整的任务 | 44 / 48 | 40 / 48 |

</details>

估算采用研究记录的 2026 年 11 月 20 日 API 费率，分别计算普通输入、缓存读取、缓存写入和输出。Astra 独立执行有 4 个请求、Spot Advisor 方案有 8 个请求无法计价。因此数字只代表可计价请求，无法确定整轮成本或净节省，也未确立两组修复质量相当。[研究费率表](eval/pricing.json) · [请求回执](eval/results/2026-11-20/formal-collection/evidence.jsonl) · [记录指标](eval/results/2026-11-20/formal-collection/metrics.json) · [运行清单](eval/results/2026-11-20/formal-collection/manifest.json) · [用时核查](eval/results/2026-11-20/formal-collection/delivery.json)

## 同一问题的六种修复方式

同一个修复，每种流程只运行一次。六种方式都通过 12/12 项测试；这不是通用排名。

<picture>
  <source media="(max-width: 640px)" srcset="docs/assets/readme-workflows-mobile.zh-CN.svg">
  <img src="docs/assets/readme-workflows.zh-CN.svg" alt="六种单次修复流程的文字表，列出 API 等价总费用、前沿模型 tokens 和通过的测试数。" width="1200">
</picture>

<details>
<summary>结果、重放命令与研究限制</summary>

| 工作流 | 总费用（美元） | 前沿模型 tokens | 通过测试 |
| --- | ---: | ---: | ---: |
| Spot Advisor | $0.0086425 | 483 | 12/12 |
| Oracle | $0.0092560 | 351 | 12/12 |
| PAL | $0.0204817 | 1,421 | 12/12 |
| 完整历史咨询 | $0.0091197 | 512 | 12/12 |
| Second Opinion（仅审查环节） | $0.1206935 | 13,764 | 12/12 |
| Astra 独立执行 | $0.0132560 | 985 | 12/12 |

前五次历史运行由 Luna Max 执行并咨询 Astra 6.2 High；之后的 Astra-only 运行由 Astra 完成两次调用。总费用按相同 API 等价费率计算；前沿模型 tokens 统计 Astra 的输入和输出。Second Opinion 只覆盖审查环节。

从 [2.5.1 README 分支](https://github.com/spot-advisor/spot-advisor/tree/release/2.5.1-rc.3)根目录重放：`python -B -m eval.peer251.quick_report --archive eval/results/peer251/continuation-20261130/calibration-astra --view readme`。

若原分组有效，预期确认集身份可能从公开文件中推断出来。正式采集暂停，直至另行登记无法推断的确认集，并设定匹配的质量与成本门槛。[完整性发现](eval/results/peer251/continuation-20261130/holdout-inference/README.md) · [Astra 原始回执](eval/results/peer251/continuation-20261130/astra-only/native-receipts.json) · [独立测试结果](eval/results/peer251/continuation-20261130/astra-only/regrade.json) · [历史证据](eval/results/peer251/continuation-20261130/quick-evidence/README.md)

</details>

## 发起第一次真实咨询

先在 [Codex、Claude Code 或其他兼容环境中安装技能](docs/install.md)，再给 agent 这个任务：

> 这个失败的测试有两种合理修复时，用 Spot Advisor 预览两种方案，只问一个会影响修改的问题，然后在本地验证。

[运行 fixture 演示](demo/README.md) · [Codex hooks 配置](integrations/codex/README.md)

<details>
<summary>宿主、路由与 fixture 结果</summary>

Codex 可使用现有登录；Claude Code 使用已登录的本地 CLI；兼容网关支持文本，视觉路由还可支持图片。

fixture 演示的预期结果是 Advisor 返回 `ok`，四项测试通过。路由不可用或不匹配都算失败。

新安装默认将有限决策交给 Sol Medium，将规划和常规验收交给 Astra Low，将重大判断交给 Astra High。可在本地核验的日常工作不调用模型。直接调用 skill 不需要 hooks；Codex 自动咨询使用 `UserPromptSubmit`、`PreToolUse` 和 `Stop`。

</details>

## 研究与论文

- **2.5.1 分档建议研究：**20 个观察配对的 API 等价费用低 80.27%；两组各完成 17 项任务后，一次首步动作退化触发停止条件。这是有限结果，不是通用节省结论。[论文](https://github.com/spot-advisor/spot-advisor/releases/download/paper-2.5.1-v1/paper.pdf) · [复现](paper/manuscript251/README.md)
- **2.4 上下文压缩：**在配对任务上比较完整记录、自由摘要和结构化材料。[论文与复现](paper/compression24/README.md)
- **较早的修复研究：**Stan Chen，*Frontier Advice or Frontier Execution?* [arXiv 草稿](paper/spot-advisor-preprint.pdf) · [研究与复现](paper/README.md)

[研究方案](docs/research-protocol.md) · [引用软件](CITATION.cff) · [MIT 许可证](LICENSE)

## 安装与反馈

[下载 v2.7.1 稳定版](https://github.com/spot-advisor/spot-advisor/releases/download/v2.7.1/advisor.zip) · [安装指南](docs/install.md) · [Issues](https://github.com/spot-advisor/spot-advisor/issues) · [官方网站](https://spot-advisor.github.io/)

<details>
<summary>复制安装和诊断命令</summary>

安装：`npx skills add https://github.com/spot-advisor/spot-advisor/tree/v2.7.1 --skill advisor --global`

诊断：`python '<skill-root>/scripts/ask_expert.py' --doctor`

反馈问题时请附上诊断版本、宿主、返回状态和最短脱敏复现步骤。

</details>
