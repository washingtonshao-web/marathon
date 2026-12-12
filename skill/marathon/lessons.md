# Best practices from earlier marathons

Read at kickoff. Keep reusable rules here and project-specific observations in the project; keep this file concise (at most 3,000 characters).

- Resume from STATE/CHARTER and the R/Q ledger; keep working, park user-only blockers, ask at decisions, answer directly, keep the link visible. User silent >1 day: status paused (budget is wall time).
- Trust computed scores, not PASS labels. Keep the cross-model final gate, one grader model, a fix wave after round 1. Targets and scope grow when an improvement is worth it (better.md); report added targets apart from the total. Reviewers >10 points apart twice: ask the user.
- Judge outcomes, not paperwork: a rendered repro per defect; tests use the real UI, check amounts, fail on refusals, cover natural phrasing and the first ten minutes. Sweep defect classes; rerun affected scenarios after rule changes.
- Release: prove freshness, bundle identity and budgets; build each release from a clean committed tree; verify production logged out; never hand over a repair command.
- Workers: bounded, on the worker subscription; lead thin. Reports and evidence in .tmp/reports/ (scratch is deleted). Measure usage, poll silent workers every 30 min, steer codex_worker only after it exits.
- Keep the PC usable (respect your hardware limits; one heavy job at a time): one browser/perf job at a time, reruns recorded, timed-out jobs settled. Check user decisions before changing setup.
- Games: art direction before assets; inspect rendered frames at play distance. Test onboarding and boot time. Sourced start state before balance, a persona playtest each fix wave, content frozen before final balance.
- Sites: frozen coverage samples, random primary-source audits, a mobile check after visual changes.
- Research: reconstruct the user's original questions; define each rate, the scope rule and "critical" in the reviewer prompt before gate 1. Deliver numbers, labelled estimates, probabilities, source counts and a decision.
- Stalled scores: attack the reviewer's largest gap, or send the user options with a recommendation and keep working; polish is not evidence.
