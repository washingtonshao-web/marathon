# Gemini workers (agy)

For non-review work use the same run/steer, footer, scratch, report and ledger rules as Codex workers. The prompt goes in as one stream-json message; the conversation ID is the row's thread, and steer resumes it on the same account. For gemini-only use separate fresh Neon sessions for both [reviews](codex-workers.md). Supply the evidence from the build and acceptance tests in the review pack. Gemini plan mode cannot run shell checks. No capacity auto-resume (agy retries itself).

## Account

A Gemini worker uses this computer's own Antigravity sign-in (`agy-local`). Install the Antigravity CLI and sign in once (`agy login`); `codex_worker.py agy-accounts` shows whether the sign-in is there, and `agy login --status` decides (agy keeps the sign-in in the system keyring; a missing token file means nothing). When the account fails before any tool ran, or runs out of quota, the worker can only use a fallback allowed by the project. In gemini-only record the blocker and stay on Gemini.

## Quota

Use `agy usage` for Gemini allowance and reset times. Check only the selected provider in gemini-only. Mixed profiles may compare quotas using `codex_worker.py quota [dir]`.

## MCP servers and skills

Reviewers run without MCP. For other Gemini work keep the default minimal setup and use `--mcp` for required servers and `--skills` for needed skills.

Gemini uses `--mode accept-edits` for regular work and `--mode plan` for gates and read-only tasks. Do not write to the review snapshot. If an isolated view cannot be prepared, the launch fails.

- `--mcp name[,name]` selects servers. `--mcp all` keeps every server. Only `--skills all --mcp all` uses the original directory. Do not expand permissions to work around a failed launch.
- A rejected schema is named as such with the property, and the same account runs once more without MCP; it is not treated as a dead account.
- Verify the requested names and account before launching. Keep the profile unchanged for the entire review.

## Briefs for Neon

- **Skills.** The agent reads skills from `~/.gemini/config/skills/<name>/` (the installer copies Marathon and de-ai there when `~/.gemini` exists) and opens one only when the brief names it.
- **Images.** It opens images with its file tools (`--image` passes paths). Every opened image stays in the conversation: name the few that matter, and ask for one contact sheet instead of many screenshots.
- **Status line.** The footer asks for the status word alone on the first line of the final reply. agy returns every message of the turn, so progress sentences can still come first: the harness takes the last status line, delivers the report from there, and keeps the whole text in the attempt file.
- **Size.** Keep briefs focused. Name the relevant files and avoid resending unrelated model context.
