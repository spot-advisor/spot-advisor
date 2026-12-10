<p align="center">
  <img src="docs/assets/spot-advisor-hero.zh-CN.webp" alt="Spot Advisor：一次聚焦的前沿判断，之后由 coding agent 在自己的工作区继续修改和验证。" width="900">
</p>

<h1 align="center">Spot Advisor</h1>

<p align="center"><strong>把执行留给你的 coding agent。关键分岔上，再请前沿模型给个判断。</strong></p>

<p align="center">
  <a href="README.md">English</a> · <strong>简体中文</strong><br>
  <a href="https://spot-advisor.github.io/">官方网站</a> ·
  <a href="#离线预览">预览一次咨询</a> ·
  <a href="#一次真实修复">看一个修复案例</a> ·
  <a href="#研究与论文">研究</a> ·
  <a href="docs/install.md">安装</a>
</p>

当本地检查仍留下两个合理的下一步时，Spot Advisor 会把 coding agent 选出的证据整理成一次聚焦、无工具的判断。由你的 agent 决定是否采纳、修改代码，并在本地验证。

**v2.7.1 正式版** · v3 决策图 · 可选的 Skill Memory，目前可学习并复用已验证的会话锁恢复。[发布页](https://github.com/spot-advisor/spot-advisor/releases/tag/v2.7.1) · [下载完整技能包](https://github.com/spot-advisor/spot-advisor/releases/download/v2.7.1/advisor.zip) · [Skill Memory 演示](docs/skill-memory.md)

<a href="#离线预览"><strong>先预览一次咨询 ↓</strong></a>

## 离线预览

**调用方和请求：**让 coding agent 处理：“配置明确设置了 <code>False</code>，但回退逻辑仍返回默认值。请为这个决策生成 v3 <code>single_check</code> 预览，并说明是否联系了服务商。”

**运行：**这个离线预览会生成完整的问题材料，不会联系模型。只需安装 Git 和 Python；不需要账号或 API 密钥。从干净的 v2.7.1 检出运行；已有仓库时可跳过克隆。

**PowerShell**

    $repo = 'https://github.com/' +
    'spot-advisor/spot-advisor.git'
    $question = 'False 仍回退'
    $question += '默认值，该如何'
    $question += '验证？'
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
<summary>Bash 或 zsh</summary>

```bash
repo='https://github.com/'
repo="${repo}spot-advisor/"
repo="${repo}spot-advisor.git"
question='False 仍回退'
question="${question}默认值，"
question="${question}该如何"
question="${question}验证？"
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

**预期结果：**JSON 显示 <code>status: preview</code>、<code>live_requests: 0</code>，且 <code>attempts</code> 为空。<code>packet</code> 中包含问题和本地检查目标；零次实时请求表示没有联系服务商。

## 一次真实修复

<picture>
  <source media="(max-width: 640px)" srcset="docs/assets/readme-case-mobile.svg">
  <img src="docs/assets/readme-case.zh-CN.svg" alt="一次假值覆盖问题的记录回放：v2 材料预览为 922 字符且未调用模型；一次使用 gpt-6.2-astra 的 Codex 咨询建议检查键是否存在；执行者只改一行，同一组 4 项 fixture 测试全部通过。产品版本、执行模型和独立复核均未记录。这不是基准测试。" width="1200">
</picture>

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

![图表比较两种研究流程中可计价请求的费用、已记录的前沿与总 Token、最终通过数和 15 分钟通过数。](docs/assets/token-comparison.zh-CN.png)

| 公开修复研究 | Astra 独立执行 | Luna Max + Spot Advisor |
| --- | ---: | ---: |
| 可计价请求折合的 API 等价费用（美元） | $82.82 | $4.22 |
| 已记录的前沿模型用量（百万 Token） | 11.81 | 0.0095 |
| 已记录的总用量（百万 Token） | 11.81 | 58.14 |
| 独立评测最终通过 | 39 / 48 | 39 / 48 |
| 15 分钟内通过评测 | 39 / 48 | 31 / 48 |
| 用量回执完整的任务 | 44 / 48 | 40 / 48 |

估算采用研究记录的 2026 年 11 月 20 日 API 费率，分别计算普通输入、缓存读取、缓存写入和输出。Astra 独立执行有 4 个请求、Spot Advisor 方案有 8 个请求无法计价。因此数字只代表可计价请求，无法确定整轮成本或净节省，也未确立两组修复质量相当。[研究费率表](eval/pricing.json) · [请求回执](eval/results/2026-11-20/formal-collection/evidence.jsonl) · [记录指标](eval/results/2026-11-20/formal-collection/metrics.json) · [运行清单](eval/results/2026-11-20/formal-collection/manifest.json) · [用时核查](eval/results/2026-11-20/formal-collection/delivery.json)

## 同一问题的六种修复方式

六种流程各运行一次，都通过同样的 12 项测试。Spot 使用 **483 个 Astra tokens**，费用 **$0.0086425**；Astra 独立执行使用 **985 个 tokens**，费用 **$0.0132560**。Oracle 使用的 Astra tokens 最少（351 个）。

![六种修复同一个 bug 的单次对照。](docs/assets/readme-comparison.zh-CN.png)

<details>
<summary>展开并复制六行结果</summary>

| 工作流 | 总费用（美元） | 前沿模型 tokens | 通过测试 |
| --- | ---: | ---: | ---: |
| Spot Advisor | $0.0086425 | 483 | 12/12 |
| Oracle | $0.0092560 | 351 | 12/12 |
| PAL | $0.0204817 | 1,421 | 12/12 |
| 完整历史咨询 | $0.0091197 | 512 | 12/12 |
| Second Opinion（仅审查环节） | $0.1206935 | 13,764 | 12/12 |
| Astra 独立执行 | $0.0132560 | 985 | 12/12 |

</details>

前五条历史路径由 Luna Max 执行，均要求咨询 Astra 6.2 High。随后补测的 Astra-only 路径由 Astra 6.2 High 完成两次执行调用。总费用按同一 API 等价费率计算；前沿模型 tokens 统计 Astra 的全部输入与输出。Second Opinion 只覆盖审查环节。[Astra 原始回执](eval/results/peer251/continuation-20261130/astra-only/native-receipts.json) · [独立测试结果](eval/results/peer251/continuation-20261130/astra-only/regrade.json) · [历史修复记录](eval/results/peer251/continuation-20261130/quick-evidence/README.md)

在 [2.5.1 README 分支](https://github.com/spot-advisor/spot-advisor/tree/release/2.5.1-rc.3)的仓库根目录重放六行结果：

    archive='eval/results/'
    archive="${archive}peer251/"
    archive="${archive}continuation-20261130/"
    archive="${archive}calibration-astra"
    python -B -m \
      eval.peer251.quick_report \
      --archive "$archive" \
      --view readme

下一步研究需要另行登记无法从公开文件推断的确认集，并完成同任务的质量与成本门槛。若原分组有效，预期确认集身份可以从公开文件推断，因此正式采集仍暂停。[完整性发现](eval/results/peer251/continuation-20261130/holdout-inference/README.md)

## 发起第一次真实咨询

在 Codex、Claude Code 或其他兼容环境中[安装技能](docs/install.md)，再给 coding agent 一个具体的决策点：

> 用 Spot Advisor 看一下这个失败的测试。先确认目标断言确实执行、相关依赖可用。如果本地检查后仍有两个不同的合理下一步，预览包含失败信息和两种方案的精简材料。只问一个会影响下一次修改的问题，然后在本地验证建议。

如需复现 fixture 任务，请按[演示步骤](demo/README.md)操作：运行失败的 unittest，预览或发送一个问题，应用已检查的改动，再运行 <code>python -m unittest -v</code>。成功时 Advisor 返回 <code>ok</code>，四项示例测试全部通过。路由不可用或模型不匹配时要报告失败，不能当成有效建议。

- **Codex** 可以使用现有的 Codex 登录发起文本咨询。
- **Claude Code** 可以通过已登录的本地 CLI 发起文本咨询。
- **兼容网关**可以处理文本；如果路由支持视觉输入，也可以咨询图片。

新安装的默认路由将有限决策交给 Sol Medium，将规划和常规验收交给 Astra Low，将重大判断交给 Astra High。可在本地核验的日常工作不调用模型。直接调用 skill 不需要 hooks；Codex 自动咨询使用三个事件：<code>UserPromptSubmit</code>、<code>PreToolUse</code> 和 <code>Stop</code>。[Codex hooks 配置](integrations/codex/README.md)

## 研究与论文

2.5.1 分档建议研究在 20 个观察配对中报告了 80.27% 的 API 等价费用下降。两组都完成 17 项任务，但一次首步动作退化触发了研究停止条件；这是有限结果，不是通用节省结论。[阅读论文](https://github.com/spot-advisor/spot-advisor/releases/download/paper-2.5.1-v1/paper.pdf) · [复现两张表](paper/manuscript251/README.md)

2.4 研究比较了配对任务上的完整记录、自由摘要与结构化材料。[2.4 论文源码与复现](paper/compression24/README.md)

较早的配对修复研究由 **Stan Chen** 撰写，题为 *Frontier Advice or Frontier Execution?*

[阅读 arXiv 草稿（PDF）](paper/spot-advisor-preprint.pdf) · [研究与复现](paper/README.md) · [研究方案](docs/research-protocol.md) · [引用软件](CITATION.cff)

上面的预印本对应较早的修复研究。[2.4 证据包](paper/compression24/README.md)对应多模态发布。软件使用 [MIT 许可证](LICENSE)。

## 安装与反馈

安装稳定版 v2.7.1：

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

反馈问题时，请附上 <code>--doctor</code> 显示的版本、宿主、返回状态和最短脱敏复现步骤。[规范仓库 Issues](https://github.com/spot-advisor/spot-advisor/issues) · [官方网站](https://spot-advisor.github.io/)
