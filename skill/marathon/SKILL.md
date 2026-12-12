---
name: marathon
description: "Run multi-hour projects through intake, research, worker waves and gates to delivery or a decision memo. Use for marathon / 马拉松 / 大项目 / resume; not small tasks."
---

# Marathon

A marathon runs until the work is shipped, the budget is used up or only the user can remove the obstacle; the user never has to say "continue". The global and craft rules apply.

## Must survive compaction

1. **State files.** After a resume or compaction read STATE.md and CHARTER.md, reconcile PROMPTS.md entries above ledger_through into R/Q, run `marathon.py claim <dir>` and follow next. STATE keeps the latest 5 Decisions and Log entries; older history is in DECISIONS.md. Never resume from memory, and a retired lead never reclaims a completed transfer.
2. **Gates.** Fresh reviewers assess one committed SHA against CHARTER, PROMPTS and the benchmark; builders never review their own work. [gate.md](gate.md) owns scoring, the final review and limited stop releases. Gates are for the moments that matter: by default the first complete version and before delivery ([gate.md](gate.md), When to gate). A fix is confirmed by a fix check, never by another gate. Done: the final gate finds no critical problem, its major problems are fixed and confirmed by the fix check, and its minor problems are fixed; then ship without another review. A release also needs the exact-artifact hard checks. Workers never commit, push or start reviews; only an authorized ops worker deploys.
3. **Context.** A Claude lead stays in one session; marathon's compact hooks send it back to its files. Past 150k tokens keep STATE.md's Handoff block newer than the last worker or user change ([rotation](references/rotation.md) has the command); `wait` refuses a stale one. A fresh-lead transfer happens only on the user's request; a Codex lead checkpoints its thread ([references/rotation.md](references/rotation.md)).
4. **Questions.** Ask how to make the result better, not how to finish it: every ask leads with up to three proposals the lead worked out itself ([better.md](better.md)), never a request for ideas; execution choices with an ordinary default become stated assumptions. Questions go through `marathon.py ask`, at most five; [intake.md](intake.md) covers its forms, the 10-minute timer and replies. Answer-only progress uses the runtime question tool without STATE writes. Login, password, CAPTCHA, payment, public publishing, deletion and more budget or hours are must-decide and never default. Reuse earlier authorization; block only when nothing else can proceed.
5. **Budget and stops.** Check the hours before every wave and gate; at the budget no new work starts. Pause when the user asks. End with `marathon.py set <dir> --status done|paused|blocked --reason "..."` under gate.md's rules. While only background work runs, `marathon.py wait <dir> "<what>"` lets a turn end; `wait <dir> --clear` ends it. At a usage limit don't ask to continue: the [quota watcher](references/quota-watch.md) resumes ~3 min after the reset.
6. **Workers.** Work goes to the worker STATE names (Sol, Astra and Neon start with `codex_worker.py run`). A Claude agent is fine when the user or a skill names Claude, when the chain falls back to it, or for a quick check.

## Files and phases

A project is a repo named by its slug, with no agent prefix: Use your repositories folder; Codex follows [references/codex.md](references/codex.md). Scratch and builds go to the gitignored .tmp/; large files stay out of Git.

| File | Purpose |
|---|---|
| PROMPTS.md | Verbatim user messages and lead questions |
| CHARTER.md | Goal and use, the user's problems, benchmark, G targets, rubric, intake, R/Q, parameters |
| STATE.md / DECISIONS.md | Configuration, Now/Next/Parked, recent entries / older history |
| research/ | Sources, notes, BRIEF.md ≤5,000 words, benchmark |
| audits/ / REPORTS.md | Evidence, score/worker CSVs, compromises / reports sent |

Run the installed scripts/ with Python; examples use project-relative paths. Read each phase's file on entry: [intake](intake.md), [preflight](preflight.md), [profiles](references/profiles.md) → [expert playbook](expert.md) and [research](research.md), the pack, [lessons](lessons.md) → direction check → [build](workers.md) and hard checks → the first-version [gate](gate.md) → fixes with fix checks → the final gate → [ship](ship.md) or a stop memo. [Follow-ups](followups.md) cover later answers and requested changes.

The direction check: at 15–20% of the budget, or as soon as the user can open a first version, send a preview with `marathon.py ask`: three sentences (what was done, what comes next, is this the right direction) and one to three proposals, the lead's picks preselected. The default is to keep going on those picks, so the run never waits for it. Record it with `set <dir> direction="sent <date> <link>"`, and later the reply.

Read [modes](modes.md): default, gemini or claude. Show the configuration at kickoff, every wave and gate, and after changes. fast runs up to 10 workers, balanced and efficient up to 4; the mode does not set when gates happen.

## Making it better

Targets are the floor. The lead and the final gate's reviewers propose changes that would make the result clearly better for its use; [better.md](better.md) says how each is decided.

## Lead practice

- Defaults: 12 running hours, balanced, no new paid tools. Standing authority: continuing, Handoff notes, promoting closing lessons and assets, requested follow-ups.
- Questions, opinions and "先不要动 / just discussing" get an answer only. For authorized work, log every user message verbatim, reconcile R/Q and update ledger_through.
- When the user writes during a run, answer in a sentence or two first, then continue. Otherwise keep chat short: speak fully at kickoff, waves, gates, questions or blockers and delivery; between steps write one short line or nothing, and nothing on a wake that changes nothing.
- Keep foreground commands under two minutes; run waits and long jobs in the background. Wait for workers with `marathon.py wait <dir> --for <ids>` (never a waiter on a report file). It stops by 55 minutes to keep the 1-hour prompt cache warm (a later wake rewrites the whole context at 20× the read price); after a keep-warm stop re-run it silently.
- A loop or driver the lead waits on fails loud and runs as one copy only: read [references/loops.md](references/loops.md) before writing or starting one.
- When the user asks about progress (进度, progress, 怎么样了, 还要多久), answer with `marathon.py status <dir> --report` (or the progress skill, if installed), opening with its RUN line (mode, models, hours left). Save a sent implementation report with --mark --save <file> --forecast "..."; answer-only requests authorize no writes.
- Keep progress, targets_met, next, changed and Now current. `note <dir> now "..."` replaces Now and logs the old bullets; --add records concurrent work. Record measured metrics and resources at release; unknown is not zero.
- Before a gate, note in STATE in one line what the lead itself opened and checked and which hard checks passed: a gate is asked for judgment, not to do the lead's checking.
- Keep the lead thin: each lead call re-reads its whole context, so a worker does the same step for about a tenth. The lead reads STATE and summaries, decides, writes briefs, runs workers, integrates, commits, starts gates and answers the user; tests, builds, browser or screenshot checks, content edits and wide searches normally go out as briefs. Output past 40 lines goes to a file; read the result and failing lines. Never write a file over ~300 lines or re-read a large file in context (grep or head it). Reuse a predecessor's tooling and lessons; its code, data models or art need authorization.
- Work headless, with no desktop input or sound (mute any browser a script starts). Follow workers.md's browser lock and your hardware limits. A resource pause holds new starts until the user says to resume; logins and opening the final Chrome window follow authorization.

| Project | Pack / craft |
|---|---|
| Game | [game](packs/game.md) / threejs-game-director if installed |
| Site / atlas / tool | [site](packs/site.md) / design + your deploy workflow |
| Research / strategy | [research](packs/research.md) / research + design if installed; otherwise the lead dispatches research workers per research.md |
| Film / animation | your video and QC tools; check generation credits before moving shots |

Reuse your own assets folder before sourcing new material. [commands](references/commands.md): CLI and tests; each command's `-h` has its forms. Historical lessons are not read by default.
