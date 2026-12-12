# Gemini workers (agy)

The same run/steer, footer, scratch, report and ledger rules as Codex workers. The prompt goes in as one stream-json message; the conversation ID is the row's thread, and steer resumes it on the same account. Read-only Gemini workers get a write_file deny rule. No capacity auto-resume (agy retries itself).

## Account

A Gemini worker uses this computer's own Antigravity sign-in (`agy-local`). Install the Antigravity CLI and sign in once (`agy login`); `codex_worker.py agy-accounts` shows whether the sign-in is there, and `agy login --status` decides (agy keeps the sign-in in the system keyring; a missing token file means nothing). When the account fails before any tool ran, or runs out of quota, the worker passes to the next model in the chain.

## Quota

`agy usage` prints the account's weekly and 5-hour allowance and the reset times; `codex_worker.py quota [dir]` sets it beside the ChatGPT subscription's (read from the newest Codex session log) and names the model `workers=auto` would pick now. `MARATHON_WORKERS_AUTO=sol|neon` fixes the pick for one launch.

## MCP servers: off by default

A worker runs with the account's MCP servers off: agy starts every configured server at each launch, and one tool schema Google rejects kills every request before any work. Rules, skills, sign-in and conversations stay the account's own.

- `run --mcp name[,name]` keeps the named servers (ledger note `mcp=…`; steer reuses it). `--mcp all` runs in the account's own home with every server. `MARATHON_AGY_MCP` sets the default.
- A rejected schema is named as such with the property, and the same account runs once more without MCP; it is not treated as a dead account.
- Check a view: `agy mcp list` with `USERPROFILE` set to it (`~/.agy-profiles/<account>-mcp-off`) prints the servers that worker gets.

## Briefs for Neon

- **Skills.** The agent reads skills from `~/.gemini/config/skills/<name>/` (the installer copies Marathon and de-ai there when `~/.gemini` exists) and opens one only when the brief names it.
- **Images.** It opens images with its file tools (`--image` passes paths). Every opened image stays in the conversation: name the few that matter, and ask for one contact sheet instead of many screenshots.
- **Status line.** The footer asks for the status word alone on the first line of the final reply. agy returns every message of the turn, so progress sentences can still come first: the harness takes the last status line, delivers the report from there, and keeps the whole text in the attempt file.
- **Size.** Each model request resends the whole conversation. The final line shows the request count and the largest request. Keep a brief to about 25 requests of work (two halves cost roughly a third less than one whole), give exact paths and line ranges, and say which files not to open.
