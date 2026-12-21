# Ship and close

gate.md owns release eligibility, including the limited plateau/budget/blocked path. Publish only the exact committed artifact whose hard checks pass. Delegate the authorized live operation to ops under workers.md.

## Release

Deliver locally by default. For an approved public release, use the project's deployment workflow, access policy and canonical URLs. Check the built artifact and live version. Verify desktop and mobile layouts where relevant, load time, interactions, console output and expected signed-out access. Keep a rollback path.

Record measured metrics and resources in STATE. Record every deliverable with `marathon.py deliver <dir> "<name>" <url or path>` at the first release and when a new kind of output appears (a glob such as `renders/cut-v*.mp4` keeps pointing at the newest version); progress reports list them as links.

## Delivery

Tailor the delivery note to the project. Include relevant details from this list.
1. A verified local path or live link, plus the release ID if published.
2. Summary in the site or SUMMARY.md: result, scores, gaps, compromises.
3. Continuation files: CHARTER, STATE, DECISIONS history when present, PROMPTS and README with build/test/publish steps.
4. Source location and commit hash where applicable.
5. Every R/Q item marked ✅ done / ❌ not done / ⚠️ changed.
6. Running hours, marathon.py usage `<dir>` totals and approved spend. Missing lead-token baseline is unknown, not zero; do not present API-equivalent estimates as subscription charges.
7. Any next step that would materially improve the result, with cost or timing where known.

For a stop memo, use gate.md's memo structure.

## Close

Keep dated notes, reusable lessons and asset locations in the project. Remove only authorized temporary files. Preserve sources, decisions and rollback materials. Do not change shared skills or other projects during closeout.

After successful shipping: marathon.py set `<dir>` --status done --reason "shipped `<link>`". Other stop statuses follow gate.md. This closes Marathon continuation, not an external Codex goal.
