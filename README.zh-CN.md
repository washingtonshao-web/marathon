# Marathon

**把要做几个小时的项目交给 AI，Marathon 一直做到达标为止。**

Marathon 是一个免费的 skill，**Claude Code** 和 **OpenAI Codex CLI** 都能用。你描述一个要花几个小时的项目（网页应用、网页游戏、数据网站、带出处的研究报告），你正在对话的会话就成了它的 lead。它先和你定好数字目标，派多个 worker 并行去做，**在关键节点由两个不同的模型评审**，按评审意见改完就上线交付；预算先用完的话，停下来给你一份决策备忘。整个过程不用你说"继续"。

[**下载一键安装包**](https://toolkits.falconshire.com/marathon/marathon-skill.zip) · [网站](https://toolkits.falconshire.com/marathon/zh/) · [中文文档](https://toolkits.falconshire.com/marathon/zh/docs/) · [English](README.md)

```text
● running · build wave 9 · 47.9 / 57 h
Progress ████████████░░░░░░░░ 58%
Targets  14 / 22 met
Score    73.5 → 76.5 → 77.0   pass 75
Workers  3 running · GPT Astra medium
Gate     Fable 5.2 high + GPT Astra high
```
<sub>根据一次真实业务系统项目的状态面板简化（预算 57 小时，已用 47.9 小时）。</sub>

## 在真实项目上量出来的

| | 结果 |
|---|---|
| 把 worker 换成 Codex 后，每活跃小时的 Claude 花费 | 业务系统项目 **−72%**，网页游戏 **−59%** |
| 一个停在 65.5–67.5 分的项目 | 切换后三轮内达标（76.5，最终 **77.0**；及格线 75） |
| 盲测重做 6 个已完成任务：GPT-6-Astra worker 对 Claude Opus worker | Codex 一次通过 **5/6**（Opus 3/6）；严重问题 **2 对 8** |

花费按项目自己的对话记录、分 token 类型计价；Codex 用的是订阅，不在数字里。

## 它能做什么

- **只问一次，然后开干。** 开工最多 5 个问题，默认值已选好，点一次确认；你不在时，10 分钟后按默认开跑。
- **做完 = 你愿意直接用。** 开工前就定好对标对象、数字目标和及格线，但分数只是最低要求：两位评审都没有严重或重要问题、都说会直接拿去用，才算一次干净的通过。
- **早一点给你看方向。** 预算用到 15–20% 时发一个预览，只问方向对不对；你不回，它就按推荐继续做。
- **并行 worker。** 同时派多个 worker（默认 balanced 模式最多 4 个）写代码、做研究、测试、打磨；每个交回一段简短总结（≤300 个英文单词），完整报告存成文件。
- **双模型评审闸门，一个项目审两次。** Claude Fable 5.2 和 GPT Astra 独立给同一个冻结版本打分（评审和主导的 Opus 不是同一个模型），默认在第一个完整版本和交付前各审一次。中间的修改由一个 worker 按原步骤逐条核对，不再另开评审。分歧大时按证据裁决。每份评审先列同事会注意到的问题，按严重程度排；游戏、网站和工具，评审要先上手用一遍再打分。
- **不用说"继续"。** 停止 hook 让它一直跑，直到满足停止条件。
- **不怕上下文变长。** 状态存在 `STATE.md`；每次上下文被压缩后，lead 都回去读文件，不靠记忆。
- **花费算得清。** 每个 worker 一行账，Claude 花费按 token 类型计价。
- **改完再交付。** 最终评审没有严重问题时，lead 把列出的问题改完、核对过，再上线并核对线上版本，不把遗留清单丢给你。
- **危险的事从不替你决定。** 登录、付款、公开发布、删除和追加预算，一定等你回答。

## 三种模式

| | Codex worker 模式（默认） | Gemini worker 模式 | 全 Claude |
|---|---|---|---|
| worker | GPT Astra medium 或 Gemini 4 Neon high（自动选）→ GPT Sol high → GPT Astra high → Claude Sonnet | Gemini 4 Neon high，之后接 Codex 那条链 | Claude Sonnet → Claude Opus |
| 评审闸门 | Fable 5.2 high + Astra high | 同左 | Fable，最终评审加 Astra |
| 额度 | worker 用你的 ChatGPT/Codex 订阅或自己的 API；lead 和 Fable 用 Claude | worker 通过 Antigravity CLI 用你的 Google 订阅 | 几乎全部用 Claude |

随时一句话就能换（"worker 换成 Astra"、"改成全 Claude"）。

## 安装

1. 下载 [marathon-skill.zip](https://toolkits.falconshire.com/marathon/marathon-skill.zip)（或最新的 [release](https://github.com/washingtonshao-web/marathon/releases/latest)）并解压。
2. Windows：双击 `install.cmd`。macOS / Linux：`sh install.sh`。
3. 在 Claude Code 或 Codex 里先说：“读一下 Marathon 的安装说明，把这台电脑配好”，再说："用 marathon 做……"

安装说明（`skill/marathon/references/setup.md`）是写给 AI 看的：每种模式需要哪些登录、API key 放在哪两个环境变量里、每一项怎么检查。Marathon 自己不保存任何 key。

安装程序会一起装上 **de-ai**（去AI味），一个配套的小技能。Marathon 的评审会运行它的 `ai_tells.py`：文字读起来像机器写的，就给“口语化”这一项封顶。它也可以单独用，说“去AI味”“把这页改成人话”或“humanize”就会启动。它先量出问题，比如计数句、每行都有注释、谈论文档本身、套话，以及中英文的 AI 腔句式；然后在不改事实和数字的前提下改写，最后报告改前和改后的数字。不点名就不会加载。

需要 Python 3.10+ 和 Claude Code（Claude 评审一定在这里跑；lead 可以是 Claude Code，也可以是 Codex）；默认的 Codex worker 模式和 Astra 评审还需要 Codex CLI。没有 Codex 时，全 Claude 模式在最终评审改请第二位全新的 Claude 评审，并注明。如果 Codex worker 想用 API 而不是 ChatGPT 登录，设置 `MARATHON_API_BASE_URL` 和 `MARATHON_API_KEY`（任何 OpenAI 兼容的 Responses 接口）。卸载：加 `-Uninstall` / `--uninstall` 再运行一次安装程序。

## 仓库结构

| 路径 | 内容 |
|---|---|
| `skill/marathon/` | skill 本体：`SKILL.md`、流程文档、模式说明卡、`scripts/marathon.py`、`scripts/codex_worker.py`、测试 |
| `skill/de-ai/` | 去AI味配套技能：`SKILL.md`、`patterns.md`、`scripts/ai_tells.py` |
| `install/` | `install.cmd` + `install.ps1`（Windows）、`install.sh`（macOS/Linux） |
| `docs/` | 中英文文档 |
| `site/` | toolkits.falconshire.com/marathon/ 上 Marathon 页面的源码（构建时用到一套不在本仓库里的设计组件；发布出去的网页是自包含的） |
| `tools/make_zip.py` | 生成安装包 |

## 许可

MIT。Marathon 适用于 Claude Code 和 OpenAI Codex CLI，并非 Anthropic 或 OpenAI 的产品，与它们没有隶属关系。
