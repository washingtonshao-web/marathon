# Three modes

In every mode the session you are talking to is the lead (in Claude Code: Opus 5.5; in Codex: the current model). It sets the targets, hands out work, reads summaries and rules on disputes; it does not do the long work itself. Lead context: SKILL.md item 3 and references/rotation.md. Balanced runs at most 4 workers at once. Worker chains are written only in references/profiles.md, the gate rhythm in gate.md.

| Mode | Who works | Who reviews | Choose it when |
|---|---|---|---|
| Default (`profile=codex`) | GPT Astra medium through the Codex CLI (falling back to Sol high, Astra high, then Claude Sonnet), on your ChatGPT plan or your own API key (`MARATHON_API_BASE_URL` + `MARATHON_API_KEY`). `workers=auto` also considers Gemini 4 Neon when the Antigravity CLI is signed in, and takes whichever subscription would waste more weekly quota at its reset; say "workers to Sol / Neon / Astra" to fix one. A launch failure moves down the chain; a weak result gets a better brief first | Claude Fable 5.2 high and GPT Astra high score independently. Neither built the work | Almost every long project: code, tests, research, sites |
| Gemini (`profile=gemini`) | Every task goes to Gemini 4 Neon high through the Antigravity CLI (`agy`), with the same briefs, time limits and reports as Codex workers | Same as the default | You want all building done by Gemini, or builder and both reviewers from three vendors |
| Claude (`profile=claude`) | Claude Sonnet 5.5, then Opus 5.5 when Sonnet cannot start | Fable 5.2 high on regular rounds; the final gate adds Astra high | Codex is unavailable or out of quota, the task needs tools only Claude has, or you want Claude to build. Workers are most of a run's Claude usage, so this mode uses the most Claude quota |

What each mode needs on your computer: references/setup.md.
