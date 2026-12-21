# Revise an existing deliverable

Use the installed Marathon scripts, Git and the project's own build tools. No separate revamp package is required.

1. Start with `init <dir> --type site --profile <name> --revamp hold --title "..."` for a site. Change the type and profile as needed. Use `--revamp go --go-quote "..."` only with explicit permission to publish that revision. Keep the existing files and unrelated changes intact.
2. Read CHARTER's generated G rows. Describe the requested improvements and measurable acceptance criteria in `revamp/INTENT.md` before editing. Include the tasks the current version already handles well.
3. Keep a recoverable baseline. Keep a read-only copy at revamp/baseline/full/ or separate storage. Record the original commit or immutable build ID, backup path, SHA-256, baseline tests and tested restore procedure in `revamp/freeze.json`. Make no public or destructive changes while freezing the original.
4. Build a separate local preview. Have two fresh reviewers from the selected profile independently compare old and new versions in randomized order using the same tasks and criteria. Save both reviewers' observations, verdicts and the mapping after both reviews in `revamp/review-<n>.md`. Repeat failed cases after fixes. This comparison supplements the project's gate reviews.
5. Verify the exact candidate against the G rows and end-to-end tests. Under hold, share the local preview and wait for explicit permission before replacing anything live. Under go, use the authorized deployment path, verify it and keep the previous version recoverable. If the checks fail, preserve the last working version.
