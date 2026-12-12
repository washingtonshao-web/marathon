# Marathon 中文文档

怎么安装、怎么开始一个项目、中途怎么调整、它给你的信息怎么看。读完约十分钟，大多数人只需要看前三节。

## 安装

1. 下载 [marathon-skill.zip](/marathon-skill.zip) 并解压。
2. Windows：双击 `install.cmd`。macOS 或 Linux：在解压出来的文件夹里运行 `sh install.sh`。
3. 安装程序会把 skill 复制到 `~/.claude/skills/marathon`（装了 Claude Code 时）和 `~/.codex/skills/marathon`（装了 Codex CLI 时）。同时会在旁边装上配套的小技能 **de-ai**（去AI味，`skills/de-ai`）。评审会对所有给人读、给人听的内容运行它的 `ai_tells.py`；你也可以单独点名使用（“去AI味”“改成人话”"humanize"），让它量出并改掉读起来像机器写的文字。已有的旧版本会移到技能目录之外的 `~/.claude/marathon-backups/`（或 `~/.codex/marathon-backups/`）。安装时不动其他任何东西；项目运行期间，Marathon 会在 `~/.claude/settings.json` 里加一个自己的停止 hook，没有项目在跑时再删掉（卸载时也会删掉）。

需要 Python 3.10 或更新版本，以及 Claude Code：Claude 评审一定在这里跑，通常也由它当 lead（Codex 也能当 lead）。默认模式还需要 OpenAI Codex CLI：登录 ChatGPT，或者配置你自己的 OpenAI 兼容 key（见[模型和花费](#模型和花费)）。没有 Codex 的话，开工时选"全 Claude"模式，最终评审改为再请一位全新的 Claude 评审代替 Astra，并注明。

包里带了一份写给 AI 自己看的安装说明（`references/setup.md`）。对它说一句“读一下 Marathon 的安装说明，把这台电脑配好”，它会检查各项登录，告诉你缺哪个登录或哪个 key、该放在哪里。key 放在你自己电脑的两个环境变量里，Marathon 不保存。

卸载：再运行一次安装程序，Windows 加 `-Uninstall`，macOS/Linux 加 `--uninstall`。如果有备份，会恢复最近的一份。

## 开始一个项目

在 Claude Code 或 Codex 里描述项目，并说用 marathon：

```text
用 marathon 做一个丝绸之路题材的网页游戏：一个关卡、一个商店、
能存档读档、手机上能玩。预算 8 小时。
```

你正在对话的这个会话就成了 **lead**。它会在大约十分钟内读完你给的材料，检查能用哪些工具和登录，然后给你看：

- 运行配置（模式、worker、评审闸门、预算）；
- 你问到的问题的直接回答；
- 最多 5 个问题，每个都已经选好默认值。

点选后按确认，或者直接回文字（"同意"、"2B"）。10 分钟没回，普通问题就按默认值处理，项目开跑。只有你能回答的事（登录、付款、公开发布、删除东西、追加预算）永远不会自动选，会先放着，其他工作照常进行。

## 跑的过程中会发生什么

| 阶段 | lead 做什么 |
|---|---|
| 定章程 | 先用你的原话写下成果拿去做什么、两三种“这样就算没做对”，再把对标对象、数字目标和及格线（例如 78/100 且没有严重问题）写进 `CHARTER.md` |
| 看方向 | 预算用到 15–20%（或第一个能打开的版本出来）时，发预览问你方向对不对；你不回就按推荐继续 |
| 调研 | 派 worker 收集需要的东西：参考、数据、已有做法 |
| 一波一波干活 | 写几行任务说明，同时派多个 worker（默认 balanced 模式最多 4 个）；只读它们的简短总结（≤300 个英文单词） |
| 闸门 | 冻结一个版本，准备证据包，让两位评审独立打分。默认一个项目只审两次：第一个完整版本一次，交付前一次 |
| 修改 | 从评审问题清单的第一条往下改。改完派一个 worker 按原步骤逐条重做，回答“已修好”或“没修好”；修改不再另开一次评审 |
| 交付 | 最终评审没有严重问题时：把列出的问题改完、核对过，然后提交、上线、核对线上版本、写总结 |

它会自己一直跑下去。每当 lead 要停下，停止 hook 就让它继续，直到满足某个停止条件：已经交付；预算用完；或者只有你能解决。

随时问一句"进度"（或 progress），就能看到一份简短汇报：状态面板、lead 自己的判断（包括达标的概率），以及几个需要你拿主意的问题。状态面板下面还有一块，逐项列出最近一轮评审：每位评审自己给的分、最终采用的分（取较低的那个，或 lead 的裁定）、用的是谁的分，再列出实际跑了哪些模型：lead、worker（次数、时长和备用模型）、Codex 走的通道（API 或订阅账号）、子代理和评审。

## 三种模式

| | Codex worker 模式（默认） | Gemini worker 模式 | 全 Claude |
|---|---|---|---|
| lead | 你对话的会话 | 你对话的会话 | 你对话的会话 |
| worker | GPT Astra medium → GPT Sol high → GPT Astra high → Claude Sonnet。如果 Antigravity CLI 已登录，任务也可能改交 Gemini 4 Neon high，哪边订阅的额度更富余就用哪边 | Gemini 4 Neon high → GPT Sol → GPT Astra → Claude Sonnet | Claude Sonnet → Claude Opus |
| 评审闸门 | Claude Fable 5.2 high + GPT Astra high | 同左 | Fable，最终评审再加 Astra |
| 额度 | worker 用你的 ChatGPT/Codex 订阅或 API；lead 和 Fable 用 Claude | worker 通过 Antigravity CLI 用你的 Google 订阅 | 几乎全部用 Claude |

随时用一句话就能改："worker 换成 Astra"、"切到 Gemini 模式"、"改成全 Claude"、"闸门用 Sonnet 加 Astra"。从下一个 worker 开始生效。实测把 worker 换成 Codex 后，每活跃小时的 Claude 花费少了 59–72%。

只有 worker 启动不了时（登录过期、额度用完、崩溃、还没开始干就超时）才按顺序换模型。结果不好不是换模型的理由：lead 会把任务说明写得更清楚，让 worker 返工。

## 评审闸门

评审时，由两位没有参与构建的评审按章程给同一个冻结版本独立打分：Claude Fable 5.2 和 GPT Astra（需要时仍可指定 Opus 评审）。默认一个项目只审两次：第一个完整版本一次，交付前一次。早先的版本每改一轮就审一次，项目被拉得很长，评审花的钱和干活差不多。第三次可以审；再多，Marathon 会先问你。

两次评审之间，修改由“修复核对”来确认：一个 worker 拿到评审的问题清单和新版本，把每个严重和重要问题的步骤重做一遍，回答“已修好”或“没修好”。它不打分，也不找新问题。

两位分歧很大时（某一项差 3 分、总分差 10 分，或者严重问题只有一方报了），`marathon.py score` 会停在 **ADJUDICATE**。lead 必须逐条用证据（测试、复现的 bug、截图）裁决，这一轮才算数。最终轮一定要两个模型都完整审过。

每份评审先列问题清单（严重、重要、小问题），每条写清在哪里、用的人会怎么想、怎么改，最后写一行 `USE: yes|no`：评审会不会直接拿去用。两位评审都没有严重或重要问题、都写了 `USE: yes`，总分和每项底线也都够，才算一次干净的通过。但交付不必等到干净通过：最终评审没有严重问题时，lead 把列出的问题全部改掉，重要问题经修复核对确认，然后直接交付，不再评审，也不把遗留清单丢给你。最终评审还有严重问题，就改、核对，再做一次最终评审。游戏、网站和工具，评审要像第一次用的人那样上手用 10 分钟再打分。评分标准按作品类型（讲课、报告、工具、影片、游戏、论文）放在 `templates/scoring/`。

## 项目会留下哪些文件

| 文件 | 内容 |
|---|---|
| `STATE.md` | 状态、阶段、进度、下一步和最近 5 条决定；每次上下文被压缩后，lead 从这里接着做 |
| `DECISIONS.md` | 更早的决定和日志，自动从 STATE.md 移过来 |
| `CHARTER.md` | 对标对象、目标、及格线、假设 |
| `PROMPTS.md` | 你说过的话，一字不差，保证你提的要求不会丢 |
| `audits/scores.csv` | 每一轮闸门的分数 |
| `audits/workers.csv` | 每个 worker 一行：模型、用时、token、结果 |
| `.tmp/reports/` | worker 和评审的完整报告 |

## 命令

一般用不到，lead 会自己运行。想自己看一下项目时有用：

| 命令 | 作用 |
|---|---|
| `marathon.py status <dir>` | 简短状态；`--full` 看全部，`--report` 看完整报告；不带目录 = 它能找到的所有项目的总览（见 `status -h`） |
| `marathon.py config <dir>` | 当前模式、worker、闸门；`--models` 看 worker 顺序 |
| `marathon.py set <dir> workers=astra` | 改一项设置（也可以 `profile=claude`、`gate=sonnet+astra`） |
| `marathon.py set <dir> --status paused --reason "…"` | 暂停或结束 |
| `marathon.py usage <dir>` | 按部分统计的 Claude 花费 |
| `marathon.py worker list <dir>` | worker 质量表 |
| `marathon.py ask <dir> --status` | 有没有未回答的问题、离按默认处理还剩多久 |

脚本在 `~/.claude/skills/marathon/scripts/`（或 `~/.codex/skills/marathon/scripts/`）。

## 模型和花费

Codex worker 通过 Codex CLI 运行，默认用你登录的 ChatGPT 订阅。想改用 API，在开始前设置两个环境变量：

```text
MARATHON_API_BASE_URL = https://api.openai.com/v1   （或任何 OpenAI 兼容的 Responses 接口）
MARATHON_API_KEY      = 你的 key
```

两个都设了，worker 会先用 API，不行再用订阅。key 只传给 worker 进程，不会写进提示词、日志或文件。

`marathon.py usage <dir>` 按项目自己的对话记录计算 Claude 这边的花费，缓存读写分开算，可以看出钱主要花在 lead、评审还是 worker 上。

## 常见问题处理

| 现象 | 怎么办 |
|---|---|
| 项目停了，不再继续 | 看 `marathon.py status <dir>`：多半有一个放着的问题或必须你定的事在等你，回答它 |
| worker 每次都换成了 Claude | 没装 Codex CLI 或没登录：先安装，再用 `codex login` 登录，或者设置那两个 API 变量 |
| 停在 "ADJUDICATE" 不动 | lead 欠一份裁决文件；让它对这一轮闸门做裁决 |
| 想马上停 | 说"暂停"或"停止 marathon"，它会保存状态后停下 |

Marathon 免费，MIT 许可。源代码和问题反馈在 [GitHub](https://github.com/washingtonshao-web/marathon)。
