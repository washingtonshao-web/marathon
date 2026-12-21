# Marathon 1.6.1

Marathon coordinates multi-hour projects in Claude Code, the Codex CLI or Gemini through the Antigravity CLI. Describe a result, set the scope and let the lead distribute the work. Two fresh reviewers check the same version. You can run every step on one platform.

[Download the installer](https://toolkits.falconshire.com/marathon/marathon-skill.zip) · [GitHub release](https://github.com/washingtonshao-web/marathon/releases/latest) · [Guide](https://toolkits.falconshire.com/marathon/docs/) · [中文说明](README.zh-CN.md)

## Choose a profile

You need Python 3.10+, Git and access to the models for your chosen profile. The skill is free. Model use draws on your own account or authorized API budget.

| Profile | Required clients | Workers | Two independent reviews |
|---|---|---|---|
| `codex-only` | Codex CLI | Astra medium, then Astra high | Two fresh Astra sessions |
| `claude-only` | Claude Code | Sonnet, then Opus | Two fresh Fable sessions |
| `gemini-only` | Antigravity CLI (`agy`) | Gemini Neon | Two fresh Neon sessions |
| `codex` (mixed default) | Codex CLI and Claude Code | Astra or optionally Neon, then Astra high and Sonnet | Fable and Astra |

An `-only` profile stays on the chosen platform for workers and reviewers. Both reviewers use the same model in separate sessions, without the builder's history. If that model is unavailable, the review waits. The older `claude`, `gemini` and `classic` profiles still work and can involve other platforms.

## Install

1. Download the ZIP and extract the whole folder.
2. On Windows double-click `install.cmd`. On macOS or Linux run `sh install.sh` in the extracted folder.
3. Open the selected client. Ask it to read Marathon's setup guide and check the worker and review models for your profile. The installer can locate executables. It cannot verify account access or quota.

For a targeted installation, use the Python launcher for your system. From the extracted folder, the first command checks local requirements without writing files. The second installs only in Gemini's skill directory. Substitute your profile as needed.

```text
python install/install.py --check --profile gemini-only
python install/install.py --profile gemini-only
```

The installer backs up the previous Marathon and includes [de-ai](skill/de-ai/SKILL.md), an optional writing check. It preserves an existing de-ai unless you choose `--replace-de-ai`. To remove a targeted installation, run `python install/install.py --uninstall --profile gemini-only` with the same profile. Omit the profile if you used automatic discovery.

## Try it

In a Gemini session, for example, ask:

> Use Marathon in gemini-only mode to build a local task list. I need keyboard navigation, saved edits after a reload and a phone layout. Test these three behaviors. Keep the project local.

The lead records requirements and checks in `CHARTER.md`, assigns tasks and tracks progress in `STATE.md`. At the first complete version and before delivery it freezes the commit, collects two reviews and verifies fixes. Ask for progress, pause or resume by project folder. Only a running Claude Code lead uses the Claude continuation hooks. Other hosts resume from project files.

## Upgrading and configuration

- Use the [setup guide](skill/marathon/references/setup.md) for credentials, optional tools and the Codex Responses API. An API key still requires the Codex CLI. No private server or shared account is needed.
- Complete active scored projects with the version that created their scoring cards before upgrading. Version 1.6 changes the example scoring criteria and paper weights. For new projects select a format, or use an unformatted project with a custom rubric.
- Automatic prompt recovery before Claude compaction is off by default. Enable `MARATHON_SAVE_PROMPTS=1` only if the project may retain that text. Keep private prompts and review evidence out of public artifacts.
- [Revising existing work](skill/marathon/references/revamp.md) uses a local baseline, two blind comparisons and a rollback record. No separate revamp skill is required.
- The [source repository](https://github.com/washingtonshao-web/marathon) includes offline tests under `skill/marathon/scripts/`, `skill/de-ai/scripts/` and `tools/test_package.py`. These use fixtures for model calls. Live model access must be checked separately.
