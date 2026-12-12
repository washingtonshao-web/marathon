# Intake and questions

1. Pick repo/slug; `marathon.py init <dir> --type game|site|research --title "..."` starts intake.
2. Log user messages verbatim (--at ISO for older ones). Start the [expert playbook](expert.md) lens; its questions feed step 4, and the user's words win over it. ≤10 minutes on inputs/lessons/tooling; predecessor reuse needs authorization.
3. Run `marathon.py preflight --type <type>`/needed probes. Reuse logins; batch missing access/paid proposals.
4. Send through ask: status/config, direct answers, unattended-run note, ≤5 questions led by improvement proposals (SKILL.md §4; settled execution choices become stated assumptions) + [auto_resume](references/quota-watch.md); log --lead. If told not to ask, record authorized ordinary defaults and start. Start independent research while waiting.
5. Before research starts, write CHARTER's "What the user will do with it" from PROMPTS.md: the user's own words, what they will do with the result, and two or three concrete ways the result could be wrong. Every brief and gate prompt carries it unchanged. Put resolved choices/assumptions/targets in CHARTER; apply profile/overrides, show config, then `marathon.py set <dir> --status running --reason "intake resolved"`. Research finalizes targets without another approval.

An existing site, app or data set in the request is reference only: write the ideal version before reading it, use it as parts and baseline, and re-check every number taken from it.

Propose the format (--format, or none), the benchmark, scope, budget, output and what to reuse. Defaults: codex mode (gemini or claude when they fit), 12 h/balanced, reference-only inputs, output in the user's language; private unless the user asks to publish, no paid tools. Omit settled choices.

## Asking (intake, phase ends, decision memo)

Always use `marathon.py ask` while the project runs, also for one quick question: the built-in question tool waits for an answer and stops the run, and Codex has none. `marathon.py ask -h` has the forms: one question, a file of several, the timer, replies.

Write questions the user can answer at a glance: each option says in one sentence what happens if it is chosen, and no internal codes or abbreviations (S19, HK Edge, G7) appear without a plain explanation. More than five questions, or options that need explaining: make a choice page instead (an Artifact the user clicks through and saves).

Ordinary defaults are preselected and apply at the deadline (ask_wait, 10 minutes). Must-decide items (SKILL.md §4) are marked must_decide: their default is never applied, and unanswered they become Parked. Never store passwords; reuse prior authorization.

After sending, start the timer: `marathon.py ask <dir> --resolve --at-deadline` (Claude: in the background, its exit wakes the lead; Codex: [codex.md](references/codex.md)). On a reply run `marathon.py ask <dir> --resolve --answers "<reply>"`, then apply the choices to CHARTER and the configuration. A reply to a set that has closed is recorded for the lead, not applied.
