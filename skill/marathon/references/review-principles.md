# Review principles: score the way the user does

Use the same scoring criteria for builders and reviewers. The six profiles in `templates/scoring/` are examples. Adapt them before starting a project or use the generic rubric and custom targets. Keep each project's rubric stable throughout its reviews. The optional de-ai script can flag passages for inspection. Without it, assess the writing directly.

## 1. Pick the profile at intake
- Decide what the deliverable is from the user's words: **talk** (they present it: 讲课, 分享会, 汇报), **report** (colleagues read it), **tool** (site, atlas, database: they look things up), **film**, **game**, **paper** (a journal manuscript). "分享给同事" alone does not say talk or report: ask in the intake batch.
- `marathon.py init <dir> --type <type> --format <format>` writes `Format:`, the profile's RUBRIC/FLOOR/PASS_TOTAL and a **Scoring card** into CHARTER. Every worker brief copies the Scoring card, so builders know before they start what is scored, what loses points and what to self-check.
- When the deliverable fits no profile, or two equally, use none: omit `--format`; the generic `rubric-<type>.txt` applies. Reviewers cite examples from the actual work. Write in CHARTER which profiles were considered and why none fits.
- `score` holds a CHARTER with `Format:` to its profile. Only change a shared profile with approval. Avoid updating a skill in the middle of a scored project.

## 2. Profiles in brief
- **share_ready** asks whether the intended audience could use the work as delivered. Evaluate the actual use case before reading the builder's notes. Never cap this key.
- **Floors** are percentages of each key's full marks, written on the 0–10 scale (80% = 8): share_ready and accuracy-type keys 80%, secondary keys 70%.
- **Caps** are ceilings. Apply only those in the project's Scoring card. Cite the defect, affected task and supporting evidence. Where several apply to a key, take the lowest applicable ceiling.
- **No fixed list of expected sections** and no format_fit key: checklists make builders write to a template, which reads as AI. The reviewer names the missing content instead.
- Assess narration only when it is part of the requested deliverable. Check clarity, pronunciation and pacing.
- **paper** is report-only: totals, floors, majors, USE and the user's score are printed for reference, and the gate passes on critical = 0 and every G row ✅ (`init --format paper` writes the profile's hard checks as G rows; sources are a hard check, not a score). Stop rule: Stop when the mean `publishable` score of the reviewers gains less than 1.0 (of 10) over the previous scored round, or after max_rounds (default 3; the final gate counts within them); when the project ran a blind panel, also require its rank to be unchanged. A pass when the rule says stop is DELIVER (report-only); the delivery summary lists the open majors and the user's score first. `publishable` plays share_ready's role (Pass A, never capped).

## 3. The user's score is the reference
- Record a score when the user provides one. Direction checks can proceed without a numeric score.
- It goes in CHARTER: `USER_SCORE: <score> sha=<sha7> date=<YYYY-MM-DD>` (the last valid line counts; a range counts as its midpoint), or `USER_GO: sha=<sha7>` when the user says to ship that artifact; and a **User calibration** table: date, artifact, score, the reasons verbatim, per reason open / fixed (evidence), and any relevant evidence.
- `score` prints the user's score beside the reviewers' total on that artifact and the gap; report it in those terms ("reviewers 88 · user 62 · gap 26"). A user score below PASS_TOTAL on this exact artifact cannot pass. On an earlier artifact a reviewer pass becomes USER CHECK (gate.md); once USER_GO or a new USER_SCORE at the bar exists on that commit, the round can be reused as the final. A limited plateau or budget release never ships a commit the user scored below the bar.
- Each open user reason becomes a G row ("user's reasons fixed: n/3") and caps its key (never share_ready) at 70%.
- Check user feedback even when reviewers agree. Multiple reviewers can share a blind spot. When reviewers and the user differ by 15 or more, the user's reasons lead the next wave and the next gate checks each one. After two such gates, send 2–3 options with a recommendation (change the profile, the format, or the brief) through `marathon.py ask` and continue on the recommendation.

## 4. Reviewer steps (paste into the gate prompt with the CHARTER Scoring card)
**Pass A, cold, as the audience (first ~10 minutes, before CHARTER, INTENT, PLAN, fix reports or earlier reviews):**
1. From PROMPTS.md only, write the audience and occasion in one line, in the user's words.
2. Open the deliverable as that person: desktop and phone first screens, two random sections, 30 s of each film with its transcript.
3. Write a three-line first impression, the content that person would ask about and not find (named, specific), and any specific examples of unclear wording.
4. Score `share_ready` now (and `voice` where the profile has it). Pass B may lower them, never raise them.

**Pass B, the rubric**. Read CHARTER, PROMPTS and the evidence. Optionally use `ai_tells.py` on reader-facing content. Quote the actual passages that need work. Score each key, apply relevant caps and verify whether the user's concerns were resolved. Explain material gaps between the user's score and yours. Mark a skipped required check PARTIAL.

Builder documents (INTENT inferred lines, PLAN, CONTRACT, fix reports, worker notes) are evidence to check, not the standard. The prompt quotes the user's words on audience and occasion, not a summary. Every round, including bounded rescores, starts with Pass A; a rescore limited to "your own earlier items" is not a gate.

## 5. Benchmark and anchors
10 = the user would show it to its audience unchanged. The benchmark is the best example of the same kind (for a talk: an excellent internal talk by a senior colleague), not of another genre. A style reference ("像券商报告那样精致") sets polish, not format.
