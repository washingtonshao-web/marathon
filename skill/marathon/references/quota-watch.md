# Quota watch: continue after a Claude usage limit

Claude lead only. Codex has no background wake; an outside resume tool, if you run one, stays as the backstop.

## Kickoff question

Add this to the intake ask set unless the user already said. It does not count toward the 5-question budget (`ask` allows it as a sixth):

```json
{"id":"auto_resume","text":"Claude 额度用完后，额度恢复时自动接着跑？","options":["on","off"],"default":"on"}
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
- Keep Fable for the gates. Reviews that are not gates (a step's own check, a picture or take review, a skill review, a fix confirmation) run on a fresh Opus 5.5 high. When Fable is at its limit, switch the gate setting to opus instead of waiting for the reset (the user's rule): `marathon.py set <dir> gate=opus` (`gate=opus+astra` where Astra was configured), then a fresh gate under gate.md's opus rules: opus* labels and paths, Opus 5.5 xhigh; a fable round is not reused or late-merged (gate-prompt.md). The REVIEWER line and the delivery note say so; offer a Fable re-check after the reset.
