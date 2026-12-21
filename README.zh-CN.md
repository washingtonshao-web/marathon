# Marathon 马拉松 1.6.1

把一个需要几小时的项目交给 Claude Code、Codex CLI 或使用 Gemini 的 Antigravity CLI。当前会话负责拆分工作、检查结果和记录进度。交付前，两位未参与制作的评审分别检查同一个版本。只有一个平台的账号也能用。

[下载安装包](https://toolkits.falconshire.com/marathon/marathon-skill.zip) · [GitHub 发行版](https://github.com/washingtonshao-web/marathon/releases/latest) · [中文指南](https://toolkits.falconshire.com/marathon/zh/docs/) · [English](README.md)

## 选哪种模式

需要 Python 3.10 或更新版本、Git，以及所选模式使用的客户端和模型权限。Marathon 本身免费，调用模型使用你自己的账号额度或已授权的 API 预算。

| 模式 | 需要的客户端 | 执行任务 | 两次独立评审 |
|---|---|---|---|
| `codex-only` | Codex CLI | Astra medium，备用 Astra high | 两个独立的 Astra 会话 |
| `claude-only` | Claude Code | Sonnet，备用 Opus | 两个独立的 Fable 会话 |
| `gemini-only` | Antigravity CLI（`agy`） | Gemini Neon | 两个独立的 Neon 会话 |
| `codex`（默认混合模式） | Codex CLI 和 Claude Code | Astra 或可选的 Neon，备用 Astra high 和 Sonnet | Fable 和 Astra 各审一次 |

名称带 `-only` 的模式只用指定平台。两位评审使用同一模型，分别从空白会话开始，互相看不到对方的判断。缺少所需模型时，评审会等到该模型可用。旧项目的 `claude`、`gemini` 和 `classic` 模式仍然可用，可能调用其他平台。

## 安装

1. 下载 ZIP，完整解压。
2. Windows 双击 `install.cmd`。macOS 或 Linux 在解压目录运行 `sh install.sh`。
3. 打开要用的客户端，对它说“读一下 Marathon 安装说明，检查这个模式的执行模型和评审模型能不能用”。安装器能找到本机程序，账号权限和剩余额度要另行确认。

如果只想装到一个平台，可在解压目录用本机 Python 启动器运行以下命令。第一行只检查环境，第二行只安装到 Gemini 的技能目录。换用其他平台时，把两处模式名一起改掉。

```text
python install/install.py --check --profile gemini-only
python install/install.py --profile gemini-only
```

安装器会备份原有 Marathon，并附带可选的[文案检查工具 de-ai](skill/de-ai/SKILL.md)。如果已经装了 de-ai，默认保留，只有加上 `--replace-de-ai` 才会替换。卸载时运行 `python install/install.py --uninstall --profile gemini-only`，模式名与安装时一致。自动安装的用户可省略 `--profile` 和模式名。

## 试一个项目

例如，在 Gemini 会话里可以这样说。

> 用 Marathon 的 gemini-only 模式做一个本地待办清单。能用键盘操作，刷新页面后保留修改，手机上也能看。请逐项验证，不要公开发布。

主会话把需求和验收标准写进 `CHARTER.md`，在 `STATE.md` 里记录进度。第一个完整版本和交付前各审一次，发现问题后再验证修改结果。可以随时问进度、要求暂停，或给出项目目录让它接着做。Claude 的自动续跑钩子依赖正在运行的 Claude Code 会话。其他客户端通过项目文件恢复进度。

## 更新与配置

- [安装说明](skill/marathon/references/setup.md)列出了各平台的登录方式、按需安装的工具和 Codex API 设置。使用 API 仍需 Codex CLI。无需原作者的服务器或账号。
- 1.6 调整了示例评分标准和论文权重。建议先用原版本完成正在评分的项目，再升级。新项目可以选择模板，也可以不选格式，自行定义指标。
- Claude 压缩上下文前自动补录用户原话的选项默认关闭，允许在项目中保存原话时才设置 `MARATHON_SAVE_PROMPTS=1`。公开交付物应排除私人对话和内部评审记录。
- [改版流程](skill/marathon/references/revamp.md)使用本地基线、两位独立评审和回退记录，无需额外的 revamp 技能。
- [源码仓库](https://github.com/washingtonshao-web/marathon)提供离线测试，模型调用使用模拟数据。真实账号能否使用指定模型需要另行验证。
