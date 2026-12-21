# Project worker rules template

Generate docs/WORKER-RULES.md before wave 1 and link it from briefs. Copy the worker-facing brief, fix, permission, scratch, browser-lock, heavy-command and reporting rules from workers.md, then add the project values:

- Project, stack, benchmark, STATE/audit paths and exact owned files; contracts, formatter/linter and numeric acceptance/performance/payload budgets.
- Separate server ports; stop own servers. Gates leave the snapshot read-only. A native Claude reviewer may write only its authorized audit. Repeat the paid cap.
- Headless only. For 3D use hardware-accelerated headless Chrome and the platform-appropriate graphics backend; record it. Respect hardware limits and measure on quiet hardware. The marathon lease permits only one browser across projects.
- Output that may run past 40 lines (tests, builds, logs, scraping) goes to a file; report only the result and the failing lines. The project's digest scripts, when it has them, do this for tests and walks.
- Check scripts (ai_tells.py and the like) are hints, not targets: never rewrite text just to move a script's number. Reading it aloud like a colleague is the test.
- Reader-facing text (pages, captions, slides, narration) follows the design skill's writing.md when it is installed; if available, run de-ai scripts/ai_tells.py (--spoken for narration) and report the summary line with the work, so voice problems surface in the build, not at the gate. Check the context before changing a flagged passage.
- One contact sheet with scripts/contact_sheet.py; inspect individual shots for specific defects. Save generated images in-project; follow the user's asset policy.

Use project-specific templates when available. Follow the current brief and permissions.
