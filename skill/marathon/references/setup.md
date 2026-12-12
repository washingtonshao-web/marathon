# Setup: what this computer needs

For the AI that installs or first runs Marathon. Check each item, fix what you can yourself, and ask the user only for what needs their hands: a sign-in, a key, a payment. Never print, log or commit a key.

| Need | Used for | Check | If missing |
|---|---|---|---|
| Python 3.10+ and Git | everything | `python --version` (on macOS often `python3`, on Windows also `py -3`), `git --version` | install them; use the launcher that works in every command below |
| Claude Code, signed in | the Claude reviewer in every mode, and usually the lead | one short reply: `claude -p "reply ok"` | the user runs `claude` and signs in |
| Codex CLI, signed in to a ChatGPT plan | default-mode workers and the Astra reviewer | `codex --version`, `codex login status` | `npm i -g @openai/codex`, then the user runs `codex login` |
| or an OpenAI-compatible API in place of that sign-in | the same | both variables below are set | see Keys |
| Antigravity CLI (`agy`), signed in | Gemini workers only | `agy login --status`, `codex_worker.py agy-accounts` | optional: without it Gemini is simply not used |
| Node, Playwright, Pillow, Chrome | browser checks, screenshots, contact sheets | `marathon.py preflight --type site` lists what is missing | install the free ones the project needs |

No Codex and no API key: use Claude mode (`marathon.py set <dir> profile=claude`); the final review then has two Claude reviewers and says so.

## Keys

Marathon reads two environment variables and stores nothing itself:

- `MARATHON_API_BASE_URL`: the base URL of an OpenAI-compatible Responses endpoint, for example `https://api.openai.com/v1`. No credentials, query or fragment in it.
- `MARATHON_API_KEY`: the key for that endpoint.

Set both in the user's own environment, then open a new terminal. Windows: `setx MARATHON_API_BASE_URL "https://..."` and `setx MARATHON_API_KEY "<key>"`. macOS / Linux: two `export` lines in the shell profile. Have the user paste the key into their own terminal or settings, not into the chat. With both set, Codex workers and the Astra reviewer use the API first and the ChatGPT sign-in second; `marathon.py backends` shows the order, and `marathon.py backends subscription` puts the sign-in first.

Model ids: the scripts carry a default id for each role; `marathon.py config --models` shows the worker chain and `marathon.py config --models --name luna` (or sol, astra, neon) shows one role. To use other ids, write `~/.claude/models/roles.json` (or `~/.codex/models/roles.json`) as `{"roles": {"sol": {"model": "<id>"}, "astra": {"model": "<id>"}}}`.

## First run

1. `python <skill>/scripts/marathon.py preflight --type site` (or game, research; `python3` or `py -3` where that is the launcher) and read what it reports as missing.
2. Probe only what the project will use, each in under three minutes: one short reply from a Codex worker, one from the reviewer model. A blocked probe counts as not checked, never as available.
3. Tell the user in one message what works, what is missing and what you need from them, then start.
