# Pack: research and strategy (with or without code), usually delivered as a site

Craft: the literature sweep uses bounded researchers (parallel researchers, notes on disk, source counts); marathon owns targets, gate, output and follow-ups (for biology the lead proposes gate=sonnet+astra); the output is a readable HTML long-read with sourced charts and a glossary; use your preferred design and chart tools.

## What the user keeps asking for

- **Numbers and a decision.** Estimate when data is thin, and label it. Give probabilities, scores, ranges and a recommendation. A method without a result is not an answer.
- **A recommendation in every section** of a report, brief or talk (not a journal paper): what you recommend, why, and what would change your mind. A list of evidence without your own judgment counts as a major problem. State a caveat once, where it first matters.
- **Literature before your own work.** Read what the field does before modelling, simulating or downloading. Use industry-standard terms and never invent labels; a glossary defines every term a colleague might not know.
- **Answer the question asked.** Every research question in the authorized brief is a Q-n row in CHARTER, answers start directly, and the gate checks every Q-n.
- **Talk or report: ask.** "分享给同事" can mean either; CHARTER `Format:` records which. A talk is a spoken flow (headline studies first, a primer for unfamiliar technology, what it means for us, what to watch) in the user's "we" voice, not a consulting report.
- **Colleague-readable.** Conclusions first; method, assumptions and references at the end. When the reader must act, give an SOP: steps, inputs and decision thresholds.
- **Own your view.** Disagree with the user when the evidence says so, with the numbers. Don't flip-flop to agree. When another model or session has the same brief, leave its output unread unless the user asks for a comparison.

## Code and data verification (when the brief asks for working code)

- Set hard targets (G rows) with measured numbers, e.g. sensitivity and precision against a truth set at stated depths. With a generic rubric (no `Format:`), also add the `verified_on_data` key (15, rebalanced).
- **Data**: download only the public datasets the verification needs into the project (gitignored); record each source, version and checksum.
- **Benchmark honesty**: choose and freeze the truth set and the test samples in phase 1. Tune on separate samples, never on the test set, and report the held-out result.
- **Compute**: Use native Linux/macOS tools or WSL on Windows. Respect your resource limits. Estimate run time before long jobs, and run them as resumable scripts with a STATUS file.
- **Code** ships with a README, pinned versions, one command per stage, and a small test that runs in minutes.

## Journal papers (`Format: paper`)

The writer works journal-first: genre and journal chosen first, every source logged with how far it was read (`sources.csv`), novelty checked (`NOVELTY.md`), claims calibrated to the evidence (`CLAIMS.md`), and the field's writing conventions studied. The gate uses the report-only `paper` profile and its stop rule ([review-principles](../references/review-principles.md) §2). Reviewers read as referees of the target journal; a blind comparison against matched human papers is optional and reference only.

## Facts and parameters

- The user's own parameters (purity, enrichment, input mass, depth, prices) go into CHARTER with their date; changing one means recomputing everything that depends on it (`followups.md`).
- Every headline number has ≥2 independent sources, or is marked as an estimate with its derivation. Regulatory status, approvals, prices and company facts are checked fresh.
- The gate samples 10 claims against their sources. de-ai `scripts/ai_tells.py` runs on the built pages before each gate; voice problems are fixed with the de-ai skill.

## Targets to put in CHARTER (typical)

Every Q answered (n/n); every headline number sourced or derived; the glossary covers every term used; a recommendation with probabilities; ≥N primary sources read; with code, the measured performance on the held-out truth set.

## Human-only checklist

Would you present this to your colleagues tomorrow? Would a colleague in the field accept the terms and numbers? Do the recommendations fit the company's real constraints, which the user knows? A score the user gives becomes `USER_SCORE` in CHARTER; never ask for one.
