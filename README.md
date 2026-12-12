# Marathon

**Hand an AI a multi-hour project. Marathon runs it to a scored finish.**

Marathon is a free skill for **Claude Code** and the **OpenAI Codex CLI**. You describe a project that takes hours — a web app, a browser game, a data site, a sourced research report — and the session you are talking to becomes its lead. It agrees numeric targets with you, sends parallel workers to build, has **two different models review the work at the moments that matter**, fixes what they find and ships. If the budget runs out first, it stops and writes you a decision memo. Nobody types "continue".

[**Download the one-click installer**](https://toolkits.falconshire.com/marathon/marathon-skill.zip) · [Website](https://toolkits.falconshire.com/marathon/) · [Guide](https://toolkits.falconshire.com/marathon/docs/) · [中文说明](README.zh-CN.md)

```text
● running · build wave 9 · 47.9 / 57 h
Progress ████████████░░░░░░░░ 58%
Targets  14 / 22 met
Score    73.5 → 76.5 → 77.0   pass 75
Workers  3 running · GPT Astra medium
Gate     Fable 5.2 high + GPT Astra high
```
<sub>Simplified from the status board of a real business-system run (57-hour budget, 47.9 h used).</sub>

## Measured on real runs

| | Result |
|---|---|
| Claude spend per active hour after moving workers to Codex | **−72%** on a business-system run, **−59%** on a browser game |
| A run that had stalled at 65.5–67.5 | passed within three rounds of the switch (76.5, final **77.0**; pass mark 75) |
| Blind re-run of 6 finished tasks, GPT-6-Astra workers vs Claude Opus workers | Codex passed first time **5 of 6** (Opus 3 of 6); critical issues **2 vs 8** |

Costs are priced from the runs' own transcripts by token type; Codex ran on a subscription and is not included.

## What it does

- **Asks once, then works.** At most five kickoff questions, defaults preselected, one click to confirm. Away? After 10 minutes it starts on the defaults.
- **Done means you would use it.** Benchmark, numeric targets and a pass mark are fixed before work starts, but the score is only the floor: a clean pass means neither reviewer lists a critical or major problem and both say they would use the result as is.
- **An early look at the direction.** At 15–20% of the budget you get a preview and one question; if you don't answer, it keeps going.
- **Parallel workers.** Several bounded workers (four at a time in the default balanced mode) write code, research, test and polish; each returns a ≤300-word summary, full reports go to files.
- **Two-model review gate, twice a run.** Claude Fable 5.2 and GPT Astra score the same frozen commit independently (the reviewer is a different model from the Opus lead), by default on the first complete version and before delivery. Fixes in between are confirmed by a worker that repeats each problem's steps, not by another gate. Big disagreements are ruled on with evidence. Each review starts with the problems a colleague would notice, worst first, and reviewers use games, sites and tools hands-on before they score.
- **Never needs "continue".** A stop hook keeps the run going until a stop rule holds.
- **Survives long contexts.** State lives in `STATE.md`; after every context compaction the lead goes back to its files instead of its memory.
- **Counts the cost.** A ledger row per worker and Claude spend priced by token type.
- **Fixes, then ships.** When the final gate finds nothing critical, the lead fixes what it listed, has the fixes checked, deploys and verifies the live version. No list of leftovers is handed to you.
- **Never decides the risky things for you.** Sign-ins, payments, public publishing, deletions and extra budget always wait for your answer.

## Three modes

| | Codex workers (default) | Gemini workers | All Claude |
|---|---|---|---|
| Workers | GPT Astra medium or Gemini 4 Neon high (auto) → GPT Sol high → GPT Astra high → Claude Sonnet | Gemini 4 Neon high, then the Codex chain | Claude Sonnet → Claude Opus |
| Review gate | Fable 5.2 high + Astra high | The same | Fable; Astra at the final gate |
| Quota | Workers on your ChatGPT/Codex plan or your own API; lead and Fable on Claude | Workers on your Google plan through the Antigravity CLI | Almost all on Claude |

Switch any time in plain words ("workers to Astra", "switch to all Claude").

## Install

1. Download [marathon-skill.zip](https://toolkits.falconshire.com/marathon/marathon-skill.zip) (or the latest [release](https://github.com/washingtonshao-web/marathon/releases/latest)) and unzip it.
2. Windows: double-click `install.cmd`. macOS / Linux: `sh install.sh`.
3. In Claude Code or Codex: *"Read Marathon's setup guide and set this computer up"*, then *"Use marathon to build …"*

The setup guide (`skill/marathon/references/setup.md`) is written for the AI: which sign-ins each mode needs, the two environment variables that hold an API key, and how to check each one. Marathon stores no key itself.

The installer also adds **de-ai** (去AI味), a small companion skill. Marathon's reviewers run its `ai_tells.py` to cap the voice score when prose sounds machine-written. You can also call it by itself: say *"de-AI this page"*, *"humanize this"* or *"去AI味"*. It measures the text (tally sentences, notes on every line, talk about the document, stock phrases, Chinese and English sentence tells), rewrites it without changing facts or numbers, and reports the numbers before and after. It is not loaded unless you ask for it.

Requires Python 3.10+ and Claude Code (the Claude reviewer always runs there; the lead can be Claude Code or Codex); the Codex CLI is needed for the default Codex-worker mode and the Astra reviewer. Without Codex, all-Claude mode uses a second fresh Claude reviewer at the final gate and says so. To use an API instead of a ChatGPT sign-in for Codex workers, set `MARATHON_API_BASE_URL` and `MARATHON_API_KEY` (any OpenAI-compatible Responses endpoint). Uninstall with `-Uninstall` / `--uninstall`.

## Repository layout

| Path | What |
|---|---|
| `skill/marathon/` | The skill: `SKILL.md`, workflow docs, `modes.md`, `references/setup.md`, `scripts/marathon.py`, `scripts/codex_worker.py`, tests |
| `skill/de-ai/` | The de-ai (去AI味) companion skill: `SKILL.md`, `patterns.md`, `scripts/ai_tells.py` |
| `install/` | `install.cmd` + `install.ps1` (Windows), `install.sh` (macOS/Linux) |
| `docs/` | The guide in English and Chinese |
| `site/` | Source of the Marathon pages at toolkits.falconshire.com/marathon/ (built with a design kit that is not part of this repo; the published pages are self-contained). |
| `tools/make_zip.py` | Builds the installer zip |

Run the tests with `python skill/marathon/scripts/test_marathon.py` (and the other `test_*.py` files).

## Licence

MIT. Marathon works with Claude Code and the OpenAI Codex CLI; it is not made by or affiliated with Anthropic or OpenAI.
