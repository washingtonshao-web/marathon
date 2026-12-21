---
name: marathon
description: "Run multi-hour projects through intake, research, worker waves and gates to delivery or a decision memo. Use for marathon / 马拉松 / 大项目 / resume; not small tasks."
---

# Marathon

Read [modes](modes.md) and [setup](references/setup.md) first. A run ends at delivery, its budget limit or an obstacle only the user can resolve. Follow the project and host permissions.

## Must survive compaction

1. **State files.** After a resume or compaction read STATE.md and CHARTER.md, reconcile PROMPTS.md entries above ledger_through into R/Q, run `marathon.py claim <dir>` and follow next. STATE keeps the latest 5 Decisions and Log entries; older history is in DECISIONS.md. Never resume from memory, and a retired lead never reclaims a completed transfer. Check current availability before reusing a prior workaround.
2. **Gates.** Fresh reviewers assess one committed SHA against CHARTER, PROMPTS and the benchmark; builders never review their own work. [gate.md](gate.md) owns scoring, the final review and limited stop releases. Gates are for the moments that matter: by default the first complete version and before delivery ([gate.md](gate.md), When to gate). A fix is confirmed by a fix check, never by another gate. Done: the final gate finds no critical problem, its major problems are fixed and confirmed by the fix check, and its minor problems are fixed; then ship without another review. A release also needs the exact-artifact hard checks. Workers never commit, push or start reviews; only an authorized ops worker deploys.
3. **Context.** Keep STATE.md's Handoff block current, especially past 150k tokens. Read [rotation](references/rotation.md) for Claude hooks and Codex or Gemini checkpoints.
4. **Questions.** Ask how to make the result better, not how to finish it: every ask leads with up to three proposals the lead worked out itself ([better.md](better.md)), never a request for ideas; execution choices with an ordinary default become stated assumptions. Questions go through `marathon.py ask`, at most five; [intake.md](intake.md) covers its forms, the 10-minute timer and replies. Answer-only progress uses the runtime question tool without STATE writes. Login, password, CAPTCHA, payment, public publishing, deletion and more budget or hours are must-decide and never default. Reuse earlier authorization; block only when nothing else can proceed.
5. **Budget and stops.** Check time before each wave and gate. At the budget limit stop new work. Allow at most 20% extra to finish the step underway. Pause on request. Use `marathon.py set <dir> --status done|paused|blocked --reason "..."` per gate.md. Register a background wait with `wait <dir> "<what>"`, then use `wait <dir> --clear`. Only Claude leads can use the [quota watcher](references/quota-watch.md).
6. **Workers.** Respect STATE's profile throughout. Start Astra and Neon through `codex_worker.py run`, Claude through native Claude Code. In a single-platform profile all work and both independent reviews stay on that platform.

## Files and phases

Use the assigned project repository or a new folder the user controls. Keep scratch in .tmp/ outside version control. For existing work see [revamps](references/revamp.md).

| File | Purpose |
|---|---|
| PROMPTS.md | User requests and lead questions with sensitive details redacted |
| CHARTER.md | Goal and use, the user's problems, benchmark, G targets, rubric, intake, R/Q, parameters |
| STATE.md / DECISIONS.md | Configuration, Now/Next/Parked, recent entries / older history |
| research/ | Sources, notes, BRIEF.md ≤5,000 words, benchmark |
| audits/ / REPORTS.md | Evidence, score/worker CSVs, compromises / reports sent |

Run the installed scripts/ with Python; examples use project-relative paths. Read each phase's file on entry: [intake](intake.md), [preflight](preflight.md), [profiles](references/profiles.md) → [expert playbook](expert.md) and [research](research.md), the pack, [lessons](lessons.md) → direction check → [build](workers.md) and hard checks → the first-version [gate](gate.md) → fixes with fix checks → the final gate → [ship](ship.md) or a stop memo. [Follow-ups](followups.md) cover later answers and requested changes.

The direction check: at 15–20% of the budget, or as soon as the user can open a first version, send a preview with `marathon.py ask`: three sentences (what was done, what comes next, is this the right direction) and one to three proposals, the lead's picks preselected. The default is to keep going on those picks, so the run never waits for it. Record it with `set <dir> direction="sent <date> <link>"`, and later the reply.

Show the configuration at kickoff, before each wave or gate and after changes. Check capacity before launching workers.

## Making it better

Targets are the floor. The lead and the final gate's reviewers propose changes that would make the result clearly better for its use; [better.md](better.md) says how each is decided.

## Lead practice

- Defaults: 12 running hours, balanced, no new paid tools. Stay within the user's scope and permissions.
- Questions, opinions and "先不要动 / just discussing" get an answer only. For authorized work, log user requests faithfully, redacting secrets, reconcile R/Q and update ledger_through.
- When the user writes during a run, answer in a sentence or two first, then continue. Otherwise keep chat short: speak fully at kickoff, waves, gates, questions or blockers and delivery; between steps write one short line or nothing, and nothing on a wake that changes nothing.
- Keep foreground commands under two minutes; run waits and long jobs in the background. Wait for workers with `marathon.py wait <dir> --for <ids>` (never a waiter on a report file). Recheck registered workers before resuming a wait.
- A loop or driver the lead waits on fails loud and runs as one copy only: read [references/loops.md](references/loops.md) before writing or starting one.
- When the user asks about progress (进度, progress, 怎么样了, 还要多久), answer with `marathon.py status <dir> --report` (or the progress skill, if installed), opening with its RUN line (mode, models, hours left). Save a sent implementation report with --mark --save <file> --forecast "..."; answer-only requests authorize no writes.
- Keep progress, targets_met, next, changed and Now current. `note <dir> now "..."` replaces Now and logs the old bullets; --add records concurrent work. Record measured metrics and resources at release; unknown is not zero.
- Before a gate, note in STATE in one line what the lead itself opened and checked and which hard checks passed: a gate is asked for judgment, not to do the lead's checking.
- The lead assigns clear tasks, integrates changes and verifies evidence. Prefer summaries and relevant excerpts over long logs. Reuse material within the user's permissions.
- Use headless tests where possible and avoid disrupting the user's session. Follow the browser lock in workers.md and local resource limits. Only open interactive sessions or change logins with authorization.

| Project | Pack / craft |
|---|---|
| Game | [game](packs/game.md) / threejs-game-director if installed |
| Site / atlas / tool | [site](packs/site.md) / design + your deploy workflow |
| Research / strategy | [research](packs/research.md) / research + design if installed; otherwise the lead dispatches research workers per research.md |
| Film / animation | your video and QC tools; check generation credits before moving shots |

See [commands](references/commands.md) for CLI help and offline tests.
