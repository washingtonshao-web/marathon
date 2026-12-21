# Lead context

Claude leads keep the same session. Their PreCompact and SessionStart hooks complement the Stop hook. Registered leads recover state from the project files.
- PreCompact: Automatic backfill of missing user prompts is off by default. Set `MARATHON_SAVE_PROMPTS=1` before launch only when the user wants transcript recovery and local storage is appropriate. Keep secrets out of project notes.
- During compaction: the summary keeps unfinished instructions verbatim, running workers with report paths, phase and next, and names files instead of copying them.
- SessionStart(compact): the lead re-reads STATE.md (Handoff first), CHARTER.md, PROMPTS.md above ledger_through and workers.csv, runs claim, and trusts the files over the summary.
- Other sessions: a re-read reminder for STATE.md files they used (compact_hook.py).

Handoff block: past 150k context, before going idle, run `handoff <dir> --save-only --note "pending: <instructions not yet done, verbatim, or none>" --note "believe: <judgments not written anywhere else, or none>"`. It adds running workers and next and stamps handoff_at. `wait` and `wait --for` refuse while it is older than the last change to workers.csv or PROMPTS.md; the stop hook blocks a waiting lead once per change.

Fresh-lead transfer, only when the user asks (for example to change the lead's model): `handoff <dir> --why "..."`, start the successor with the printed prompt, run `handoff <dir> --watch 15` in the background; the successor's claim completes it. No claim in 15 min: `handoff-abort <dir>`, withdraw the card, keep leading. Never --force past live workers.

Codex and Gemini leads checkpoint with `handoff <dir> --save-only --why "checkpoint"`. Save the thread identifier if available. Resume in the same host, re-read the project files and claim the run. Neither relies on Claude hooks or promises an automatic wake.
