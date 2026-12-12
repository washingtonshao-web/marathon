# Review principles: score the way the user does

For anything people read, watch, hear, use or play. `ai_tells.py` comes from the de-ai skill, which installs with Marathon; `writing.md` comes from an optional design skill. Without de-ai, reviewers quote the machine-sounding sentences themselves and skip the script cap. Scoring is set per kind of deliverable in `templates/scoring/<format>.json` (talk, report, tool, film, game, paper); edit those files to match your own judgment. The same profile goes to the builders at kickoff and to the reviewers at the gate. Reason: two model reviewers passed a site at 87.5 and 89 that the user scored 60–65. The rubric weighed verifiability, not whether the user would use it; the reviews quoted no prose as evidence of voice; nobody listened to the narration.

## 1. Pick the profile at intake
- Decide what the deliverable is from the user's words: **talk** (they present it: 讲课, 分享会, 汇报), **report** (colleagues read it), **tool** (site, atlas, database: they look things up), **film**, **game**, **paper** (a journal manuscript). "分享给同事" alone does not say talk or report: ask in the intake batch.
- `marathon.py init <dir> --type <type> --format <format>` writes `Format:`, the profile's RUBRIC/FLOOR/PASS_TOTAL and a **Scoring card** into CHARTER. Every worker brief copies the Scoring card, so builders know before they start what is scored, what loses points and what to self-check.
- When the deliverable fits no profile, or two equally, use none: omit `--format`; the generic `rubric-<type>.txt` applies. Reviewers still quote `ai_tells.py` as evidence. Write in CHARTER which profiles were considered and why none fits.
- `score` holds a CHARTER with `Format:` to its profile. Only the user changes a profile: edit its JSON file (or regenerate the files with `scripts/scoring_profiles.py` from exported settings), run the tests and commit.

## 2. Profiles in brief
- **share_ready** ("愿意拿给同事看 / 同事用 / 给朋友玩") is the heaviest key in every profile but paper (25–30): would the user show it to that audience tomorrow, unchanged. It is the reviewer's overall judgment, so it is never capped: a cap on it would count the same problem twice.
- **Floors** are percentages of each key's full marks, written on the 0–10 scale (80% = 8): share_ready and accuracy-type keys 80%, secondary keys 70%.
- **Caps** are ceilings, never deductions; when several apply to one key only the lowest counts. The Scoring card lists them in the user's order with the key each one limits: too many notes, the judgment apparatus itself, first-screen tallies, the `ai_tells.py` suggestion, a talk built as a report, missing content a colleague would ask for, a user reason still open.
- **No fixed list of expected sections** and no format_fit key: checklists make builders write to a template, which reads as AI. The reviewer names the missing content instead.
- **The narration voice** is the builder's choice (2–4 samples, the most natural one) and an ordinary score inside narration or voice: no user sign-off and no release hold.
- **paper** is report-only: totals, floors, majors, USE and the user's score are printed for reference, and the gate passes on critical = 0 and every G row ✅ (`init --format paper` writes the profile's hard checks as G rows; sources are a hard check, not a score). Stop rule: Stop when the mean `publishable` score of the reviewers gains less than 1.0 (of 10) over the previous scored round, or after max_rounds (default 3; the final gate counts within them); when the project ran a blind panel, also require its rank to be unchanged. A pass when the rule says stop is DELIVER (report-only); the delivery summary lists the open majors and the user's score first. `publishable` plays share_ready's role (Pass A, never capped).

## 3. The user's score is the reference
- Record a score or a verdict ("只能给 60–65 分") the moment the user gives one. Never ask for one: the user said being sent back to score is wrong (2026-11-05). The direction check asks about direction only.
- It goes in CHARTER: `USER_SCORE: 62.5 sha=<sha7> date=2026-11-04` (the last valid line counts; a range counts as its midpoint), or `USER_GO: sha=<sha7>` when the user says to ship that artifact; and a **User calibration** table: date, artifact, score, the reasons verbatim, per reason open / fixed (evidence), and the `ai_tells.py` summary line.
- `score` prints the user's score beside the reviewers' total on that artifact and the gap; report it in those terms ("reviewers 88 · user 62 · gap 26"). A user score below PASS_TOTAL on this exact artifact cannot pass. On an earlier artifact a reviewer pass becomes USER CHECK (gate.md); once USER_GO or a new USER_SCORE at the bar exists on that commit, the round can be reused as the final. A limited plateau or budget release never ships a commit the user scored below the bar.
- Each open user reason becomes a G row ("user's reasons fixed: n/3") and caps its key (never share_ready) at 70%.
- The user outranks two models that agree: shared blind spots make model consensus no evidence on voice or fit. When reviewers and the user differ by 15 or more, the user's reasons lead the next wave and the next gate checks each one. After two such gates, send 2–3 options with a recommendation (change the profile, the format, or the brief) through `marathon.py ask` and continue on the recommendation.

## 4. Reviewer steps (paste into the gate prompt with the CHARTER Scoring card)
**Pass A, cold, as the audience (first ~10 minutes, before CHARTER, INTENT, PLAN, fix reports or earlier reviews):**
1. From PROMPTS.md only, write the audience and occasion in one line, in the user's words.
2. Open the deliverable as that person: desktop and phone first screens, two random sections, 30 s of each film with its transcript.
3. Write a three-line first impression, the content that person would ask about and not find (named, specific), and five sentences quoted verbatim that sound machine-written or that no colleague would say.
4. Score `share_ready` now (and `voice` where the profile has it). Pass B may lower them, never raise them.

**Pass B, the rubric:** read CHARTER (Scoring card, User calibration), PROMPTS, evidence. Run `python <de-ai skill>/scripts/ai_tells.py <build>` on the main pages and `--spoken` on narration scripts, quote the summary line. Score every key, apply the Scoring card's caps (the `ai_tells` cap unless you quote the hits and show they are false positives), mark each user reason fixed / not fixed. If your total is more than 10 above the latest USER_SCORE, name the keys that make up the gap and why the user's reasons no longer apply; if you can't, lower them. Pass A skipped or `ai_tells` not run: report PARTIAL.

Builder documents (INTENT inferred lines, PLAN, CONTRACT, fix reports, worker notes) are evidence to check, not the standard. The prompt quotes the user's words on audience and occasion, not a summary. Every round, including bounded rescores, starts with Pass A; a rescore limited to "your own earlier items" is not a gate.

## 5. Benchmark and anchors
10 = the user would show it to its audience unchanged. The benchmark is the best example of the same kind (for a talk: an excellent internal talk by a senior colleague), not of another genre. A style reference ("像券商报告那样精致") sets polish, not format.
