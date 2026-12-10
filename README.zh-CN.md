<p align="center">
  <img src="docs/assets/spot-advisor-hero.zh-CN.webp" alt="Spot Advisor：一份精简的证据材料交给前沿顾问，返回可执行的下一步和验证方法。" width="900">
</p>

<h1 align="center">Spot Advisor</h1>

<p align="center"><strong>按需调用前沿判断，然后继续手头的工作。</strong></p>

<p align="center">
  <a href="README.md">English</a> · <strong>简体中文</strong><br>
  <a href="https://spot-advisor.github.io/">官方网站</a> ·
  <a href="docs/market-position.md">市场定位与成熟度</a> ·
  <a href="#离线试一试">离线预览</a> ·
  <a href="demo/README.md">终端演示</a> ·
  <a href="docs/install.md">安装</a> ·
  <a href="#研究与论文">研究与论文</a>
</p>

Luna 在认定根因、选择重要方案和判断能否交付时，把用户的实际问题带给 Spot Advisor。Advisor 可以给直觉、分步路线或批评，并用一张图说明取舍或依赖。Luna 根据回答执行。

**v2.7.1 源码候选版。** Spot Advisor 延续 v3 问题解决流程，并可通过面向 Agent Skills 的 Second Brain 学习并复用已验证的会话锁恢复方式。[安装并验证候选版](docs/release-2.7.1.md)

**v2.6.1 正式版。** Luna 负责查找来源、实施和验证。当已有路线停滞时，Advisor 判断应该继续、换路还是停止。会话读取支持 UTF-8 BOM；损坏输入会在派发前返回脱敏诊断。[发布说明](docs/release-2.6.1.md) · [下载安装包](https://github.com/spot-advisor/spot-advisor/releases/download/v2.6.1/advisor.zip)

**2.5.1 研究论文。** 在已观察的 20 对任务中，分档咨询的 API 等价费用低了 80.27%。两组都完成了 17 项任务，但分档组有一次首步动作退化，触发了预先登记的停止条件。[阅读论文（PDF）](https://github.com/spot-advisor/spot-advisor/releases/download/paper-2.5.1-v1/paper.pdf) · [复现两张结果表](paper/manuscript251/README.md)

![Spot Advisor 演示：两次搜索无进展后调整查询，核实关于假值 key 的真实建议，并查看这次修复的费用。](docs/assets/readme-highlights.zh-CN.gif)

新安装默认将局部诊断交给 Sol Medium，重要分析、规划和常规验收交给 Astra Low，重大且难以撤回的决定交给 Astra High。已能核实的日常工作零调用。[调用示例和三档说明](skills/advisor/SKILL.md)

### Codex 需要几个 hooks？

直接调用 Advisor skill 或 CLI 需要 **0 个**。要让 Luna 在关键节点自动收到提醒，Codex 的新版 counsel 集成使用 **3 个**，每个事件各一个。

| 事件 | 在 Codex 里看到的名称 | 用途 |
| --- | --- | --- |
| `UserPromptSubmit` | Spot Advisor consultation context | 收到任务时提醒 Luna 带上实际问题、约束和证据，给出本任务的咨询命令。 |
| `PreToolUse` | Spot Advisor plan review | 在匹配的工具调用前提供任务标识，并记录与规划、修改有关的调用。 |
| `Stop` | Spot Advisor final QA | 结束前提示尚待处理的验收。 |

装好 skill 并配置好模型连接后，从仓库根目录运行：

```sh
python integrations/codex/install.py --advisor-only
```

这个命令会先备份有变化的旧配置，再把用户级注册整理为上面三项。打开 Codex 的 `/hooks`，逐项核对命令、启用并信任，然后进入目标项目的新会话复查。项目单独注册的旧 hooks 可在该项目的 `/hooks` 中停用。咨询由 Luna 显式发起，三个 hook 本身只读取或更新本地状态。[安装、验证和恢复备份](integrations/codex/README.md)

## 同一个修复任务，六种做法

六种方式都通过了相同的 12 项测试。Spot 使用 **483 个 Astra tokens**，总费用 **$0.0086425**；Astra 独立执行使用 **985 个**，费用 **$0.0132560**。Oracle 使用的 Astra tokens 最少（351 个）。

![单次修复对照；下方可展开六行完整数据。](docs/assets/readme-comparison.zh-CN.png)

<details>
<summary>展开并复制比较表</summary>

| 工作流 | 总费用（USD） | 前沿模型 tokens | 通过测试 |
| --- | ---: | ---: | ---: |
| Spot Advisor | $0.0086425 | 483 | 12/12 |
| Oracle | $0.0092560 | 351 | 12/12 |
| PAL | $0.0204817 | 1,421 | 12/12 |
| 完整历史咨询 | $0.0091197 | 512 | 12/12 |
| Second Opinion（仅审查环节） | $0.1206935 | 13,764 | 12/12 |
| Astra 独立执行 | $0.0132560 | 985 | 12/12 |

</details>

每种方式在这项修复上各运行一次。五条历史路径由 Luna Max 执行，均要求咨询 Astra 6.2 High。随后补测的独立执行路径由 Astra 6.2 High 完成两次调用。总费用按同一 API 等价费率计算所有调用；前沿模型 tokens 统计 Astra 的全部输入与输出。Second Opinion 仅覆盖审查环节。 [Astra 原始回执](eval/results/peer251/continuation-20261130/astra-only/native-receipts.json) · [独立测试结果](eval/results/peer251/continuation-20261130/astra-only/regrade.json) · [历史修复记录](eval/results/peer251/continuation-20261130/quick-evidence/README.md)

在 [2.5.1 README 分支](https://github.com/spot-advisor/spot-advisor/tree/release/2.5.1-rc.3)的仓库根目录离线复算六行数据。

```sh
python -B -m eval.peer251.quick_report --archive eval/results/peer251/continuation-20261130/calibration-astra --view readme
```

下一步研究需要另行登记无法从公开文件推断的确认集，并完成同任务的质量和成本门槛。若原分组有效，其预期确认集身份可以从公开文件推断，因此正式实验仍暂停。[完整性发现](eval/results/peer251/continuation-20261130/holdout-inference/README.md)

运行 <code>npx skills add https://github.com/spot-advisor/spot-advisor/tree/v2.6.1 --skill advisor --global</code> 安装 v2.6.1 正式版。用已安装脚本的 `--doctor` 查看实际版本。[离线预览](#离线试一试) · [终端演示](demo/README.md)

## 什么时候值得问

先确认目标检查确实运行，相关依赖也可用。如果证据仍对应着会导致不同修改的下一步，或同一个针对性检查已经连续失败两次，就可以考虑咨询。如果一个快速的本地检查足以区分方案，先做检查。咨询应该帮助执行者作出新的判断，而不是重复它已经能够验证的工作。

## 工作流程

~~~mermaid
flowchart TB
    A["编程智能体复现问题并检查依赖"] --> B{"本地检查能决定下一步吗？"}
    B -->|能| F["继续本地处理并验证"]
    B -->|不能| C["预览精简材料，提出一个聚焦问题"]
    C --> D["前沿顾问返回判断和验证方法"]
    D --> F
    classDef executor fill:#e8f1e9,stroke:#35815f,color:#274c3b
    classDef advisor fill:#e8edfb,stroke:#385bca,color:#20283a
    class A,B,F executor
    class C,D advisor
~~~

这项技能不会自行读取仓库。编程智能体会选择要发送的证据，你可以在发送前预览完整材料。顾问只依据这份材料作答，不会调用仓库工具。

## 离线试一试

给 Codex 或 Claude Code 这个任务：“针对下面 `False` 覆盖值的问题运行 Spot Advisor 预览，返回材料，并确认没有调用模型。”装好 Git 和 Python 后，智能体可运行以下命令；如果已有仓库，在根目录运行最后一行即可。

~~~sh
git clone --depth 1 --branch v2.6.1 https://github.com/spot-advisor/spot-advisor.git
cd spot-advisor
python skills/advisor/scripts/ask_expert.py --preview --protocol v3 --decision-kind single_check --question "配置测试期望得到 False，却读到了默认值。代码使用 overrides.get(name) or defaults[name]。该怎么改，怎么验证？"
~~~

检查 JSON 中的 `status: preview`、`live_requests: 0` 和空的 `attempts` 列表。`packet` 字段包含问题、约束和验证目标；预览不需要账号或 API 密钥。

## 一次咨询会返回什么

配置明确设成了 <code>False</code>，代码却返回默认值。下面是一次真实咨询的回复摘要。

| 回复字段 | 给编程智能体的建议 |
| --- | --- |
| **Verdict（判断）** | 检查键是否存在。假值也可能是明确设置的覆盖值。 |
| **Do（行动）** | 使用 <code>overrides[name] if name in overrides else defaults[name]</code>。 |
| **Verify（验证）** | 确认 <code>False</code>、<code>0</code> 和 <code>""</code> 都能保留，缺少键时才取默认值。 |
| **Risk（风险）** | 显式传入的 <code>None</code> 也会保留。检查调用方如何使用它。 |

执行者拿到的是明确的改法和针对性检查，也能看到关于 <code>None</code> 契约的风险提示。

## 发起第一次真实咨询

在 Codex、Claude Code 或其他兼容环境中[安装技能](docs/install.md)，再给编程智能体一个具体的决策点：

> 用 Spot Advisor 看一下这个失败的测试。先确认目标断言确实执行、相关依赖可用。如果本地检查后仍有两个不同的合理下一步，预览包含失败信息和两种方案的精简材料。只问一个会影响下一次修改的问题，然后在本地验证建议。

可按[示例步骤](demo/README.md)复现完整任务：智能体运行失败的 unittest，调用非交互式 Advisor CLI，应用并检查修改，再运行 `python -m unittest -v`。成功时，Advisor 返回 `ok`，四项示例测试全部通过；路由不可用或模型不匹配时应报告失败，不能当成有效建议。

- **Codex** 可以使用现有的 Codex 登录发起文本咨询。
- **Claude Code** 可以通过已登录的本地 CLI 发起文本咨询。
- **兼容网关**可以处理文本；如果路由支持视觉输入，也可以咨询图片。

配置详情见[连接方式与凭据要求](docs/install.md#3-transport-setup---transport)。修改代码和验证仍由执行者负责。

## 研究：Token、价格估算与验证结果

公开修复研究在 48 个任务上比较 Astra 独立执行与 Luna Max 搭配 Spot Advisor。两组都通过了 39 / 48 个独立评测。15 分钟内，Astra 通过 39 个，Spot Advisor 方案通过 31 个。研究尚未证实两组修复质量差异落在预先设定的范围内。

只看用量回执足以估算价格的请求，Astra 独立执行折合 **82.82 美元**，Luna Max 搭配 Spot Advisor 折合 **4.22 美元**。Spot Advisor 方案记录到的前沿模型 Token 少得多，但总 Token 更多，因为大部分执行用量来自 Luna Max。

![图表比较两个公开修复流程的 API 等效价格估算、前沿模型 Token 和总 Token。](docs/assets/token-comparison.zh-CN.png)

| 公开修复研究 | Astra 独立执行 | Luna Max + Spot Advisor |
| --- | ---: | ---: |
| 可计价请求折合的 API 成本（美元） | $82.82 | $4.22 |
| 已记录的前沿模型用量（百万 Token） | 11.81 | 0.0095 |
| 已记录的总用量（百万 Token） | 11.81 | 58.14 |
| 通过独立评测 | 39 / 48 | 39 / 48 |
| 15 分钟内通过评测 | 39 / 48 | 31 / 48 |
| 用量回执完整的任务 | 44 / 48 | 40 / 48 |

价格估算采用研究记录的 2026 年 11 月 20 日 API 费率，分别计算普通输入、缓存读取、缓存写入和输出。Astra 独立执行有 4 个请求无法计价，Spot Advisor 方案有 8 个，因此这些数字只代表可计价请求，无法确定整轮成本或净节省，也还没有证实两组修复质量相当。[研究费率表](eval/pricing.json) · [请求回执](eval/results/2026-11-20/formal-collection/evidence.jsonl)

两组都通过的 36 个任务中，Astra 均更早完成评测。详细结果见[记录指标](eval/results/2026-11-20/formal-collection/metrics.json)、[运行清单](eval/results/2026-11-20/formal-collection/manifest.json)和[用时核查](eval/results/2026-11-20/formal-collection/delivery.json)。[图表生成脚本](eval/render_readme_charts.py)可以重新生成对比图。

## 产品与研究价值

- **用户掌控：**执行者选择证据、决定是否咨询、应用建议并验证工作。
- **聚焦干预：**只有本地检查仍留下实际决策分岔时才咨询。
- **结果可检查：**先预览问题材料，并要求建议附有可执行的验证方法。
- **证据可复现：**每个量化说法都对应仓库内的评测资料。
- **限制说清楚：**分别报告任务质量、耗时、前沿模型 Token、总 Token 和可计价成本，并保留缺失回执。

[市场定位与成熟度](docs/market-position.md) · [官方网站](https://spot-advisor.github.io/)

报告问题时，请附上 `--doctor` 显示的版本、使用的宿主、返回状态和最短的脱敏复现步骤。[项目问题反馈](https://github.com/spot-advisor/spot-advisor/issues)

## 研究与论文

2.4 研究在配对任务上比较完整记录、自由摘要和结构化交接包。[2.4 论文源码与复现](paper/compression24/README.md)

早期配对修复研究由 **Stan Chen** 撰写，题为 *Frontier Advice or Frontier Execution?*

[阅读 arXiv 论文草稿（PDF）](paper/spot-advisor-preprint.pdf) · [研究与复现](paper/README.md) · [实验方案](docs/research-protocol.md) · [引用软件](CITATION.cff)

上面的 PDF 对应早期修复研究。[2.4 证据包](paper/compression24/README.md)对应本次多模态发布。软件使用 [MIT 许可证](LICENSE)。
