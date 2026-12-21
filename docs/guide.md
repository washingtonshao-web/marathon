# The Marathon guide

You can run a project with one account. Choose a platform, check that it can run the required models and tell Marathon what you want to deliver.

## Install

1. Install Python 3.10 or newer, Git and the client for your platform. Sign in with your own account.
2. Download [marathon-skill.zip](https://toolkits.falconshire.com/marathon/marathon-skill.zip) and unzip it. On Windows double-click `install.cmd`. On macOS or Linux run `sh install.sh` from the extracted folder.
3. Check the suggested profile. Open the client and ask it to read Marathon's setup guide and verify model access. A program can be installed even when your account lacks a particular model or has run out of quota.

The installer backs up an existing Marathon. It includes the optional de-ai writing skill and keeps an existing de-ai unless you request replacement with `--replace-de-ai`. Complete any ongoing reviews before upgrading. Version 1.6.0 revises the example scoring criteria and paper weights.

## Choose the platform

| Profile | Client | Tasks and reviews |
|---|---|---|
| `codex-only` | Codex CLI | Astra medium for tasks with Astra high as backup. Two fresh Astra reviewers. |
| `claude-only` | Claude Code | Sonnet for tasks with Opus as backup. Two fresh Fable reviewers. |
| `gemini-only` | Antigravity CLI (`agy`) | Gemini Neon for tasks and two fresh Neon reviewers. |
| `codex` | Codex CLI and Claude Code | Mixed default. Astra or optional Gemini workers. Fable and Astra each review the work. |

Choose the matching host for a single-platform run. Each reviewer starts separately without the builder's history or the other review. Two sessions of one model give you independent readings but do not give you two different models. If the required model is unavailable, the project keeps its profile and waits for access.

The older `gemini`, `claude` and `classic` profiles still support existing projects. They can involve other platforms. Use the full `-only` name to limit the project to one platform.

## Start a project

For example, in the Antigravity CLI ask:

```text
Use Marathon with gemini-only to build a local task list.
Make it work with the keyboard and on a phone.
Save edits across page reloads. Test those features and keep it local.
```

The session you are talking to leads the project. It records your objective, measurable checks, assumptions and the available budget. The usual starting point is 12 active hours in balanced mode with up to four workers. Specify a different limit in your request. The lead asks at most five planning questions together. It can apply ordinary defaults after ten minutes. Actions such as signing in, paying, deleting work or publishing require authorization.

## Follow a run

| Stage | What to expect |
|---|---|
| Plan | The lead agrees on the scope, acceptance tests and benchmark, then sends focused briefs to workers. |
| Preview | At about 15–20% of the budget or when a first version is ready, you can check the direction. |
| Build | The lead combines each batch of work and verifies it against the agreed tests. |
| Review | At the first complete version and again before delivery, two fresh reviewers examine the same commit and supporting evidence. |
| Fix | A separate worker repeats the steps that exposed serious problems. |
| Deliver | The lead checks the final artifact, identifies the tested version and gives you the files or an authorized link. |

Ask for progress or pause at any point. When time runs out, no new step starts. The current step may finish within a further 20% of the original time budget. The lead then records what was completed, what remains and a recommended next step.

## How reviews work

Reviewers list problems by severity and score against the project's rubric. Marathon takes the lower score on each dimension. If reviewers differ by at least three points on a dimension, ten overall or disagree about a critical defect, scoring pauses for an evidence-based decision.

A clean pass requires every hard target, the agreed total and minimum scores, no critical or major defects and two affirmative usability verdicts. A final review with no critical issues may return `FIX THEN SHIP`. The lead fixes the outstanding items and verifies major repairs and unmet targets before delivery. Critical issues require another final review. Paper and revision projects have separate rules in the project charter.

## Resume or revise

Keep the project folder. `STATE.md` contains the next step, `CHARTER.md` holds the acceptance criteria and `audits/` records reviews and worker activity. Tell the corresponding client to resume Marathon from that folder. The Claude continuation hooks require a running Claude Code session. Codex and Gemini resume from checkpoints.

For an existing deliverable, request a local revision. The lead freezes the original, records how to restore it and compares old and new versions in two independent blind reviews. Publishing stays on hold unless authorized. No separate revision tool is required.

## Configuration

For a profile-specific check, run the first command in the extracted installer folder with the local Python launcher. The second installs the skills for that platform only. Use the same profile with `--uninstall` to remove it and restore the latest backup if present.

```text
python install/install.py --check --profile codex-only
python install/install.py --profile codex-only
```

The installation target and the project's profile are separate. Specify the profile again when starting a project. To check settings, ask the lead to show `marathon.py config <dir> --models`.

Codex can use a ChatGPT sign-in or an authorized Responses API endpoint. For API use, set both `MARATHON_API_BASE_URL` and `MARATHON_API_KEY` privately in the host environment. The CLI is still required. With both variables set, the default order is API first, subscription second. Review charges and model availability with your provider.

Automatic transcript recovery before Claude compaction is off by default. Set `MARATHON_SAVE_PROMPTS=1` only if the project may store that text. Keep secrets and private review materials out of public deliverables.

## If a run stalls

| Symptom | What to check |
|---|---|
| Missing executable | Check the client's location and reopen the terminal after installation. |
| Reviewer unavailable | Confirm access to the named model and available quota. Keep the existing commit and resume on the selected platform. |
| ADJUDICATE | Ask the lead to reproduce the disagreement and record its decision. |
| Session closed | Open the same client and name the project folder to resume. |

See the [source and issue tracker](https://github.com/washingtonshao-web/marathon) for updates.
