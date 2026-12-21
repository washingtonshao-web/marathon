# Quota watch: continue after a Claude usage limit

Claude lead only. Codex and Gemini rely on explicit project checkpoints.

## Kickoff question

Adapt this question to the user's language and include it at intake unless already settled. It does not count toward the 5-question budget (`ask` allows it as a sixth):

```json
{"id":"auto_resume","text":"Resume automatically when Claude quota resets?","options":["on","off"],"default":"on"}
```

Apply the answer with `marathon.py set <dir> auto_resume=<on|off>`. A missing value means on, so projects started before this option are covered.

## What the lead does

- Every `claim` (start, resume, after compaction, `set --status running`) ends with `quota watch: n/2 armed`. When fewer than 2 are armed it gives the command; start each missing watcher as its own Bash call with `run_in_background`. The Stop hook asks for the same when watchers are missing.
- Three minutes after the reset a watcher prints one line and exits. The exit wakes the idle session, and that turn is the continuation: start one replacement watcher, run `claim`, continue from `next`. The wake is the automatic resume itself; it never waits for an answer to something asked at the pause.
- `auto_resume: off` makes claim report `off` and ask for none.

## At the limit

Claude Code's last-allowance note asks the lead to tell the user the limit was reached. Do that, and say what is done, what is left, and that the quota watcher resumes the run about 3 minutes after the reset. Don't ask whether to continue and don't mark the session blocked (wrap_up with no `ask`, `actions` or `blocked`): a stop that asks is read as waiting on the user. With `auto_resume: off` nothing resumes by itself, so say that instead.

## Limits

- A watcher can wake only a session whose Claude Code process still runs. Closing Claude or restarting the PC leaves nothing to wake until the session gets a message.
- A model limit ("You've hit your Fable limit") resets on its own clock, up to days later; the watcher waits for it like any other reset. Switching the session to another model continues sooner, which only the user or a coordinator can do.
- A missing review model leaves the gate incomplete. Keep the selected profile and resume when it is available. Only change the review configuration with authorization and repeat that gate in fresh sessions.
