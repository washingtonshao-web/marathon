# The Marathon guide

How to install Marathon, start a run, steer it and read what it tells you. Ten minutes to read; most people only need the first three sections.

## Install

1. Download [marathon-skill.zip](/marathon-skill.zip) and unzip it.
2. Windows: double-click `install.cmd`. macOS or Linux: run `sh install.sh` in the unzipped folder.
3. The installer copies the skill to `~/.claude/skills/marathon` when Claude Code is installed and to `~/.codex/skills/marathon` when the Codex CLI is installed, together with the small **de-ai** (去AI味) skill next to it (`skills/de-ai`). Reviewers run its `ai_tells.py` on anything people read or hear; you can also invoke it on its own ("de-AI this page", "humanize this", "去AI味") to measure and rewrite machine-sounding prose. An older copy is moved to `~/.claude/marathon-backups/` (or `~/.codex/marathon-backups/`), outside the skills folders. Nothing else is changed at install time; while a run is active, Marathon adds its own Stop hook to `~/.claude/settings.json` and removes it again when no run is active (uninstall removes it too).

You need Python 3.10 or newer and Claude Code: the Claude reviewer always runs there, and it is the usual lead (Codex can lead as well). The default mode also needs the OpenAI Codex CLI, signed in to ChatGPT or given your own OpenAI-compatible key (see [Models and costs](#models-and-costs)). Without Codex, choose the all-Claude mode at kickoff; its final review then uses a second fresh Claude reviewer in place of Astra and says so.

The skill carries a setup guide written for the AI itself (`references/setup.md`). Say "read Marathon's setup guide and set this computer up": it checks the sign-ins, tells you which one or which key is missing, and where to put it. Keys go into two environment variables on your own computer; Marathon stores none.

To remove it, run the installer again with `-Uninstall` (Windows) or `--uninstall` (macOS/Linux). It restores the newest backup if there is one.

## Start a run

In Claude Code or Codex, describe the project and say to use marathon:

```text
Use marathon to build a browser game about the Silk Road: one level, a shop,
save/load, playable on a phone. Budget 8 hours.
```

The session you are talking to becomes the **lead**. Within about ten minutes it reads your material, checks which tools and sign-ins it can use, and shows you:

- the run configuration (mode, workers, review gate, budget);
- direct answers to anything you asked;
- at most five questions, each with a default already selected.

Click your choices and Confirm, or reply in text ("agree", "2B"). If you do not answer within 10 minutes, ordinary questions take their defaults and the run starts. Questions that only you can answer (sign-ins, payments, publishing publicly, deleting things, more budget) never default; they are parked while everything else proceeds.

## What happens during a run

| Phase | What the lead does |
|---|---|
| Charter | Writes, in your own words, what the result is for and two or three ways it could miss; then the benchmark, numeric targets and the pass mark (for example 78/100 with no critical issues) into `CHARTER.md` |
| Research | Sends workers to collect what the build needs: references, data, prior art |
| Direction check | At 15–20% of the budget, or with the first version you can open, sends you a preview and one question; no answer means it keeps going |
| Waves | Writes short briefs and launches workers in parallel (four at a time in the default balanced mode); reads only their ≤300-word summaries |
| Gate | Freezes a commit, prepares an evidence pack, and has two reviewers score it independently. By default twice in a run: on the first complete version and before delivery |
| Fix | Works through the reviewers' problem list from the top. A worker then repeats each problem's steps and answers fixed or not fixed; there is no new gate for a fix |
| Ship | When the final gate finds nothing critical: fixes what it listed, has the fixes checked, then commits, deploys, checks the live version and writes the summary |

It keeps going on its own. A stop hook resumes the lead whenever it would otherwise stop, until one stop rule holds: the work is shipped, the budget is used, or only you can unblock it.

Ask "progress" (or "进度") at any time for a short report: a status board, the lead's own assessment with a probability of reaching the target, and at most a few steering questions. Under the status board, a second block shows the last gate round key by key: each reviewer's own score, the score that was used (the lower one, or the lead's ruling) and whose it was, then which models actually ran: lead, workers with runs, hours and fallbacks, the Codex route (API or subscription), sub-agents and reviewers.

## Three modes

| | Codex workers (default) | Gemini workers | All Claude |
|---|---|---|---|
| Lead | The session you talk to | The session you talk to | The session you talk to |
| Workers | GPT Astra medium → GPT Sol high → GPT Astra high → Claude Sonnet. With the Antigravity CLI signed in, a task may go to Gemini 4 Neon high instead, whichever plan has more quota to spare | Gemini 4 Neon high → GPT Sol → GPT Astra → Claude Sonnet | Claude Sonnet → Claude Opus |
| Review gate | Claude Fable 5.2 high + GPT Astra high | The same | Fable; Astra added at the final gate |
| Quota | Workers on your ChatGPT/Codex plan or API; lead and Fable on Claude | Workers on your Google plan through the Antigravity CLI | Almost all on Claude |

Change at any time in plain words: "workers to Astra", "switch to Gemini mode", "switch to all Claude", "gate Sonnet plus Astra". Changes apply from the next worker. On measured runs, moving workers to Codex cut Claude spend per active hour by 59–72%.

The fallback order is used only when a worker cannot start (sign-in expired, quota exhausted, crash or timeout before any work). A weak result is not a reason to switch models; the lead tightens the brief and sends the worker back.

## The review gate

At a gate, two reviewers who did not build anything score the same frozen commit against the charter: Claude Fable 5.2 and GPT Astra (Opus gates remain available on request). A run has two gates by default, one on the first complete version and one before delivery. Earlier versions reviewed after every round of fixes, which stretched runs and cost about as much as the work itself. A third gate is allowed; beyond that Marathon asks you first.

Between gates a fix is confirmed by a fix check: a worker gets the gate's problem list and the new version, repeats the steps for each critical and major problem, and answers fixed or not fixed. It gives no scores and does not look for new problems.

When the two disagree a lot (a key 3 points apart, totals 10 apart, or a critical issue seen by only one), `marathon.py score` stops with **ADJUDICATE**. The lead must rule on each point with evidence (a test, a reproduced bug, a screenshot) before the round counts. The final gate always needs a full review from both models.

Each review starts with a problem list (critical, major, minor), each with where it is, what a person using it would think and the fix, and ends with `USE: yes|no`: would the reviewer use it as is. A clean pass needs no critical or major problem from either reviewer, `USE: yes` from both, and the total and per-key floors met. Shipping does not wait for a clean pass: when the final gate finds nothing critical, the lead fixes every listed problem, has the major ones confirmed by a fix check and ships, with no further review and no list of leftovers handed to you. A critical problem at the final gate means fix, check, and one more final gate. Reviewers use games, sites and tools for ten minutes like a first-time user before scoring. Scoring is set per kind of work (talk, report, tool, film, game, paper) in `templates/scoring/`.

## Files a run keeps

| File | What it holds |
|---|---|
| `STATE.md` | Status, phase, progress, the next step and the latest five decisions. The lead goes back to it after every context compaction |
| `DECISIONS.md` | Older decisions and log entries, moved out of STATE.md automatically |
| `CHARTER.md` | Benchmark, targets, pass mark, assumptions |
| `PROMPTS.md` | Your messages, word for word, so nothing you asked gets lost |
| `audits/scores.csv` | Every gate round's scores |
| `audits/workers.csv` | One row per worker: model, minutes, tokens, result |
| `.tmp/reports/` | Full worker and reviewer reports |

## Commands

You rarely need these; the lead runs them. They are useful for checking a run yourself.

| Command | Does |
|---|---|
| `marathon.py status <dir>` | Short status; `--full` for everything, `--report` for the full report; no dir = an overview of the runs it can find (see `status -h`) |
| `marathon.py config <dir>` | Current mode, workers, gate; `--models` shows the worker chain |
| `marathon.py set <dir> workers=astra` | Change one setting (also `profile=claude`, `gate=sonnet+astra`) |
| `marathon.py set <dir> --status paused --reason "…"` | Pause or end a run |
| `marathon.py usage <dir>` | Claude spend by part of the run |
| `marathon.py worker <dir>` | Worker quality table |
| `marathon.py ask <dir> --status` | Whether a question set is open and how long until defaults apply |

The scripts live in `~/.claude/skills/marathon/scripts/` (or `~/.codex/skills/marathon/scripts/`).

## Models and costs

The Codex workers run through the Codex CLI. By default they use your ChatGPT sign-in. To use an API instead, set two environment variables before starting the run:

```text
MARATHON_API_BASE_URL = https://api.openai.com/v1   (or any OpenAI-compatible Responses endpoint)
MARATHON_API_KEY      = your key
```

With both set, workers try the API first and fall back to your subscription. Keys are passed only to the worker process; they are never written into prompts, logs or files.

`marathon.py usage <dir>` prices the Claude side from the run's own transcripts, separating cache reads and writes, so you can see whether the lead, the reviewers or the workers cost the most.

## Troubleshooting

| Symptom | Fix |
|---|---|
| The run stopped and does not resume | Check `marathon.py status <dir>`: a parked question or a must-decide item is waiting; answer it |
| Workers fall back to Claude every time | The Codex CLI is not installed or not signed in: install it, then sign in with `codex login` or set the two API variables |
| "ADJUDICATE" and nothing moves | The lead owes a ruling file; ask it to adjudicate the gate round |
| You want to stop now | Say "pause" or "stop the marathon"; it saves state and stops |

Marathon is free and MIT-licensed. Source and issues are on [GitHub](https://github.com/washingtonshao-web/marathon).
