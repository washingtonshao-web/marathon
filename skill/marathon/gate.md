# Gate and stop

Freeze one clean commit after hard checks. Give fresh reviewers the candidate SHA, CHARTER, PROMPTS, benchmark and [review principles](references/review-principles.md). Builders never assess their own work. Use the [profile](modes.md) selected for this project.

A single-platform profile requires both reviewers on its platform in separate sessions each round, including the final. Use the exact labels in modes.md. Never substitute providers, use a missing-reviewer exception or defer one reviewer in these profiles.

## When to gate

Review the first complete version and review before delivery. Log a reason for any extra gate in DECISIONS. Beyond `max_gates` (default 3), get approval before raising the limit.

A fix is confirmed by a **fix check**, not by another gate: one external worker (class test) gets the gate's problem list and the new candidate, repeats the steps for each critical and major problem and each unmet G row, and answers FIXED or NOT FIXED with what it saw. No scores, no new problems; NOT FIXED goes back to the builder. Minors need no check. `marathon.py status` shows the open problems and the commits since the last gate.

## Running a gate

Run `marathon.py evidence <dir> --round N` and follow the printed steps. Fill the evidence pack without changing the candidate. Build the [gate prompt](references/gate-prompt.md) for each reviewer. Give them the same pinned evidence, keep their reports separate and capture actual model and session IDs.

For codex-only and gemini-only use [wrapper gates](references/codex-workers.md). In claude-only launch two native Claude reviews. In mixed runs register the Claude reviewer before running Astra. Save each full audit unchanged in audits/round-N/<label>.md. Reviewers must leave the snapshot untouched, use no MCP servers and never publish, commit or start reviewers.

`score` merges the reports: the lower score per key and the higher problem counts. It also lists each reviewer's `BETTER:` proposals (unscored, never blocking); the lead decides each under [better.md](better.md). INVALID (exit 2) means a report or the evidence must be corrected.

- **Adjudication.** A split of 3 or more on a key, 10 or more on the total, or a critical problem only one reviewer found returns ADJUDICATE (exit 3). Reproduce or check the evidence on the same frozen candidate, write audits/round-N/ADJUDICATION.md in the format `score` prints (every disputed key and the critical count, each with its evidence) and rescore with `--adjudication <file>`. Only a fresh reviewer outside the dispute may lower the critical count.
- **Reuse.** `score <dir> --final --reuse-round N` makes a passing dual round the final gate when HEAD, the rules and the targets are unchanged and the evidence still applies; otherwise run fresh reviews with `--final`.
- **Mixed profiles only, Astra late or unavailable.** When a positive astra_wait has elapsed, score Claude alone with `--astra-pending` and merge Astra with `--late` when it arrives; the final gate waits for both. If Astra fails at the final gate, two fresh configured Claude reviewers score with `--missing-reason "Astra unavailable: <failure>"`, disclosed as same-model reviews in independent contexts.

## Pass and final

Fix the rubric before round 1. It may change later when it proves wrong: add `RUBRIC_CHANGE: <date> <why>` to CHARTER and tell the user in the next progress report; `score` refuses changed rules without that line. Anchors: 10 = the user would show it to its audience unchanged (same-format benchmark), 8 professional, 6 below benchmark, 4 major gaps, 2 or less broken.

A clean pass (TARGET MET, or FINAL PASS at the final gate) needs all of these: neither report lists a critical or a major problem, both reviewers end with `USE: yes`, the total is at least 85 (or PASS_TOTAL), every key is at or above its FLOOR, and every G row is ✅. Shipping does not wait for a clean pass. When the final gate finds no critical problem, `score` prints FIX THEN SHIP: fix every listed problem, let one fix check confirm the major problems and any unmet G row, fix the minor problems without a check, then ship with no further gate and no list of leftovers handed to the user. A critical problem at the final gate (FINAL FAIL): fix, fix check, then one more final gate. Only authorized keys may be n/a, and at least 60% of the weight must be scored. Trust `score`, not VERDICT. A `USER_SCORE` below the pass total turns a pass into USER CHECK.

**Report-only** (CHARTER `REPORT_ONLY: max_rounds=N`, `PASS_TOTAL: none` or `Format: paper`): scores, floors, majors, USE and the user's score are reference only; PASS = critical 0 and every G row ✅. Stop when the reviewers' mean `publishable` gains under 1.0 (or total/10) over the previous scored round, or after max_rounds, the final gate included. A pass at the stop is DELIVER (report-only): ship, no extra gate; the summary lists open majors and the user's score first. A failed stop is PLATEAU.

Fix the problem list from the most serious down. A problem of a class (a stock phrase on many pages, every empty state) is fixed across the whole work, the user's included. Log compromises.

The final gate needs a clean committed HEAD, untracked product files included, even with --artifact. Bookkeeping files (STATE, DECISIONS, PROMPTS, CHARTER, REPORTS.md, audits/, research/) may change; keep audits uncommitted until final scoring so the SHA stays the same.

## Stop and memo

The budget stop (SKILL.md §5) holds whatever the score says.
- TARGET MET → final gate (or `--final --reuse-round N` when nothing changed), ship, done. FIX THEN SHIP → fix, fix check, ship, done.
- USER CHECK → keep working: provide a local or previously authorized preview, say how each of the user's reasons was fixed and ask only whether it may go live (`marathon.py ask`, default: keep improving). Going live waits for USER_GO or a new USER_SCORE at or above the bar; nothing else waits, and `set --status paused` refuses that reason.
- PLATEAU (the gates the user allowed beyond the default stopped gaining): `score` puts the review first in next. Send 2–3 options (hours, expected gain) with a recommendation through `marathon.py ask` (default: the recommendation), keep working on it and `set <dir> plateau_review=sent`.
- BUDGET → strategic review, decision memo, paused. BLOCKED only when a user-only obstacle remains and nothing useful is left.

A limited release at plateau, budget or blocked needs critical=0 and the exact-artifact hard checks, not FINAL PASS; otherwise keep the last verified release. For a stop memo, use an available reviewer on the selected platform within the authorized budget.

The memo gives progress, the link, round scores (and the user's), limits, 2–3 options with hours, gains and a recommendation, and the checks only a person can do. Questions and parked choices go through `marathon.py ask` ([intake](intake.md)). Save sent reports with `status <dir> --report --mark --save <file>`. `set <dir> --status ... --reason "..."` closes the run.
