# Gate and stop

A gate is an independent review of one committed version. Before it the hard checks pass and the candidate SHA is pinned. Fresh reviewers get that candidate, CHARTER, PROMPTS and the benchmark, and for reader-facing work [review-principles](references/review-principles.md). Gate settings: fable+astra (the codex default), fable (regular rounds Claude only, the final adds Astra), sonnet+astra (propose it for biology); opus gates on request or at Fable's usage limit. Reviewers the user names are always used; a mode never removes them.

The Claude reviewer is Fable 5.2 high, Opus 5.5 xhigh or Sonnet 5.5 xhigh, per gate (labels and paths start fable*, opus* or sonnet*). Every gate is a full review by its configured reviewers.

## When to gate

Two gates by default: one when the first complete version exists, and the final gate before delivery. Reason: per-wave gates cost about as much as the work and replaced the lead's own checks (the user, 2026-12-12). Another gate needs the user's request or a reason the lead records in DECISIONS; beyond `max_gates` (default 3) `evidence` refuses until the user agrees and the lead sets `max_gates`.

A fix is confirmed by a **fix check**, not by another gate: one external worker (class test) gets the gate's problem list and the new candidate, repeats the steps for each critical and major problem and each unmet G row, and answers FIXED or NOT FIXED with what it saw. No scores, no new problems; NOT FIXED goes back to the builder. Minors need no check. `marathon.py status` shows the open problems and the commits since the last gate.

## Running a gate

`marathon.py evidence <dir> --round N` builds the evidence pack for the clean committed candidate and prints the steps and commands that follow: an ops worker fills the pack without touching the candidate, the lead writes the prompt from [gate-prompt](references/gate-prompt.md) and registers the Claude reviewer before Astra starts. Both get the same pack and detached snapshot and write only to .scratch/.

The Claude reviewer writes one full audit to audits/round-N/fable.md (or opus.md / sonnet.md) at the original project's absolute path and returns at most 300 words plus the five closing lines (REVIEWER, ARTIFACT, SCORES, VERDICT, USE). Astra returns the full audit, which the wrapper saves. Never rewrite a review; reviewers never start reviewers, commit or publish. Keep a native or bridge reviewer's invocation evidence and ledger row.

`score` merges the reports: the lower score per key and the higher problem counts. It also lists each reviewer's `BETTER:` proposals (unscored, never blocking); the lead decides each under [better.md](better.md). INVALID (exit 2) means a report or the evidence must be corrected.

- **Adjudication.** A split of 3 or more on a key, 10 or more on the total, or a critical problem only one reviewer found returns ADJUDICATE (exit 3). Reproduce or check the evidence on the same frozen candidate, write audits/round-N/ADJUDICATION.md in the format `score` prints (every disputed key and the critical count, each with its evidence) and rescore with `--adjudication <file>`. Only a fresh reviewer outside the dispute may lower the critical count.
- **Reuse.** `score <dir> --final --reuse-round N` makes a passing dual round the final gate when HEAD, the rules and the targets are unchanged and the evidence still applies; otherwise run fresh reviews with `--final`.
- **Astra late or unavailable.** After astra_wait, score Claude alone with `--astra-pending` and merge Astra with `--late` when it arrives; the final gate waits for both. If Astra fails at the final gate, two fresh configured Claude reviewers score with `--missing-reason "Astra unavailable: <failure>"`, disclosed as 同模型独立复核.

## Pass and final

Fix the rubric before round 1. It may change later when it proves wrong: add `RUBRIC_CHANGE: <date> <why>` to CHARTER and tell the user in the next progress report; `score` refuses changed rules without that line. Anchors: 10 = the user would show it to its audience unchanged (same-format benchmark), 8 professional, 6 below benchmark, 4 major gaps, 2 or less broken.

A clean pass (TARGET MET, or FINAL PASS at the final gate) needs all of these: neither report lists a critical or a major problem, both reviewers end with `USE: yes`, the total is at least 85 (or PASS_TOTAL), every key is at or above its FLOOR, and every G row is ✅. Shipping does not wait for a clean pass. When the final gate finds no critical problem, `score` prints FIX THEN SHIP: fix every listed problem, let one fix check confirm the major problems and any unmet G row, fix the minor problems without a check, then ship with no further gate and no list of leftovers handed to the user. A critical problem at the final gate (FINAL FAIL): fix, fix check, then one more final gate. Only authorized keys may be n/a, and at least 60% of the weight must be scored. Trust `score`, not VERDICT. A `USER_SCORE` below the pass total turns a pass into USER CHECK.

**Report-only** (CHARTER `REPORT_ONLY: max_rounds=N`, `PASS_TOTAL: none` or `Format: paper`): scores, floors, majors, USE and the user's score are reference only; PASS = critical 0 and every G row ✅. Stop when the reviewers' mean `publishable` gains under 1.0 (or total/10) over the previous scored round, or after max_rounds, the final gate included. A pass at the stop is DELIVER (report-only): ship, no extra gate; the summary lists open majors and the user's score first. A failed stop is PLATEAU.

Fix the problem list from the most serious down. A problem of a class (a stock phrase on many pages, every empty state) is fixed across the whole work, the user's included. Log compromises.

The final gate needs a clean committed HEAD, untracked product files included, even with --artifact. Bookkeeping files (STATE, DECISIONS, PROMPTS, CHARTER, REPORTS.md, audits/, research/) may change; keep audits uncommitted until final scoring so the SHA stays the same.

## Stop and memo

The budget stop (SKILL.md §5) holds whatever the score says.
- TARGET MET → final gate (or `--final --reuse-round N` when nothing changed), ship, done. FIX THEN SHIP → fix, fix check, ship, done.
- USER CHECK → keep working: publish a preview, say how each of the user's reasons was fixed and ask only whether it may go live (`marathon.py ask`, default: keep improving). Going live waits for USER_GO or a new USER_SCORE at or above the bar; nothing else waits, and `set --status paused` refuses that reason.
- PLATEAU (the gates the user allowed beyond the default stopped gaining): `score` puts the review first in next. Send 2–3 options (hours, expected gain) with a recommendation through `marathon.py ask` (default: the recommendation), keep working on it and `set <dir> plateau_review=sent`.
- BUDGET → strategic review, decision memo, paused. BLOCKED only when a user-only obstacle remains and nothing useful is left.

A limited release at plateau, budget or blocked needs critical=0 and the exact-artifact hard checks, not FINAL PASS; otherwise keep the last verified release. A plateau or budget stop gets a fresh Claude strategy review plus the lead's retrospective.

The memo gives progress, the link, round scores (and the user's), limits, 2–3 options with hours, gains and a recommendation, and the checks only a person can do. Questions and parked choices go through `marathon.py ask` ([intake](intake.md)). Save sent reports with `status <dir> --report --mark --save <file>`. `set <dir> --status ... --reason "..."` closes the run.
