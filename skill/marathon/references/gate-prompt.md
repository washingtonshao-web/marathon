# Gate prompt

Only the final gate asks for improvement ideas: in the prompt of any other gate, delete the "How to make it better" paragraph and the BETTER line.

Save audits/round-N/prompt.md with the actual paths, SHA, rubric and evidence. With a CHARTER `Format:` paste section 4 of [review-principles](review-principles.md) and the CHARTER Scoring card, and the user's own words on audience and occasion (quoted from PROMPTS, not summarised) together with CHARTER's "What the user will do with it"; leave the User calibration table in CHARTER for Pass B and never send INTENT/PLAN/fix reports as the standard. With a Scoring card, prepend: "Complete cold Pass A first. All instructions to read CHARTER, evidence or prior reports apply after Pass A." Both reviewers get the same snapshot and the same frozen pack at one absolute path (it need not be in Git); do not change a pack in use, and give any supplement a version and to both. Keep evidence and reports until scoring and adjudication finish. For a native Claude reviewer append the two Claude blocks below, using its assigned label in every prompt and report path. In all profiles identify the configured reviewer and verify the actual session.

~~~text
You are a fresh independent gate reviewer with no build history.
Review <full SHA> in <shared snapshot>, never the changing main checkout.
Do not change the snapshot, including .scratch/. Use only read-only checks.
Do not commit, push, publish, deploy or launch independent reviewers.
First read CHARTER "What the user will do with it" (older CHARTERs: Goal) and
say in one line whether this work does that job. If it does not, that is a critical problem.
For a game, site or tool, check the main user journey. When only read access
is available, use the supplied test recordings, interaction logs and screenshots.
Name any action you could not verify. Otherwise test in a headless browser
within the allowed permissions. List each moment you did not know what to
do next, and check: text that is difficult to read, unintended language changes, controls
that obscure content, visible lag (record fps or load time),
and missing onboarding. Each one found is a problem in the list below.
With a CHARTER Format/Scoring card: first do Pass A (review-principles
section 4) cold, from PROMPTS only: audience, first impression, missing
content the audience would expect and any awkward sentences you can quote,
score share_ready (and voice if present). Use de-ai ai_tells.py if available (--spoken
for narration), apply the Scoring card caps, mark each User calibration
reason FIXED / NOT FIXED, and explain any total more than 10 above the
latest USER_SCORE.
Read CHARTER (targets/rubric/R-Q), PROMPTS (dropped requests), BRIEF section 1,
benchmark contact sheet and <versioned checks/screenshots/data>.
First re-check every problem from the last round and every row of CHARTER
"The user's problems" by repeating its steps: FIXED / NOT FIXED with what you
saw. Then look for new problems; new problems lower the score as usual.
Add one line: since the last round, what was fixed, what is new, and why the
score moved.
Score every rubric key 0–10 with evidence and benchmark comparison.
Start the report with the problem list: critical, then major, then minor.
For each give where it is, what the person using it would think, the minimal
fix, hours, and where else the same kind of problem is likely to appear.
Critical blocks the job in "What the user will do with it", core facts or the
core loop; major is visible within 10 minutes; minor is polish (at most five,
one line each). Then one line: "Would I use it as is: yes/no, because ...".
Mark R/Q items met/partly/not and name the largest gap.
If research/EXPERT.md exists, sign off as a senior member of its first
profession: which expert steps were skipped, which beginner mistakes remain.
The user's words in PROMPTS come first: where they chose differently from
expert practice, follow the user; that is not a problem.
Then "How to make it better", as important as the problem list: one to three
changes, beyond the rubric and the targets if needed, that would most raise
the value for "What the user will do with it". Not fixes from the problem
list: ideas the builder has not had. For each: what to change, why the user
would care, hours, and what it looks like done. Concrete, not "improve X".
Scores come after all of this.
Return the complete review, starting DONE/PARTIAL/FAILED. Just before the
closing lines put one line per idea: BETTER: <change and gain> (~<hours> h)
It ends exactly:
REVIEWER: <assigned label from modes.md, matching the actual reviewer>
ARTIFACT: <full reviewed SHA>
SCORES: <every rubric key>=<0-10|n/a>, ...
VERDICT: PASS|FAIL critical=<integer> major=<integer>
USE: yes|no
~~~

With `Format: paper`, prepend: "You are a referee for <target journal>. Read it cold, as a referee of that journal would. Pass A scores publishable. If a compatible genre baseline and script exist, run ai_tells.py with --genre <genre baseline.json>. Otherwise inspect the manuscript directly. Check sources.csv, NOVELTY.md and CLAIMS.md against the manuscript. Critical problems are exactly: a factual error; something already published presented as new; a source cited as read that was not; a conclusion stronger than the strongest CLAIMS.md row; a missing or incomplete sources.csv, NOVELTY.md or CLAIMS.md; an incomplete submission package under the target venue's requirements. Scores are reference only; be exact rather than kind."

Claude block 1, delivery. Save the full audit at `<absolute original-project>/audits/round-N/<label>.md` if allowed. Keep the snapshot read-only. Return ≤300 words of top defects, the BETTER lines and the five closing lines. If no report write is permitted, return the full report for the lead to save verbatim. Astra and Neon deliver through --out.

Claude block 2, scope (replace placeholders):

~~~text
Round <N>; final gate <yes|no>.
Start from <pack>/EVIDENCE.md and CHANGED.md. Read CHARTER and PROMPTS.
Review all common-prompt inputs and every rubric key.
VERDICT counts include every still-open critical/major defect from the last
scored round; silence never closes a defect.
Run your own checks only to verify or refute a specific evidence claim or a
suspected defect. Budget about 150 tool calls; count calls. At the cap stop
and write your report, stating calls used and unchecked areas.
If required scope is unfinished, mark PARTIAL; the lead must complete it before
scoring a complete gate. Never claim unperformed checks or fabricate scores.
~~~

Use n/a only where CHARTER permits it. In single-platform profiles use the exact a/b labels in [modes](../modes.md). In mixed runs use the configured Claude prefix (fable, sonnet or opus) and astra for the GPT reviewer. Labels must be distinct and contain no +. Check identity and freshness against launch evidence. After changing a reviewer model or profile, run a fresh gate.
