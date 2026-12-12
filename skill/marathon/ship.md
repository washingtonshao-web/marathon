# Ship and close

gate.md owns release eligibility, including the limited plateau/budget/blocked path. Publish only the exact committed artifact whose hard checks pass. Delegate the authorized live operation to ops under workers.md.

## Release

Follow your existing deploy workflow and global instructions; preserve host access and canonical URLs. Commit source before authorized publication. If needed, create a repository under your account. Keep large assets in object storage or Releases, with manifests in Git.Verify production, not only local: the desktop and phone render (layout, type, spacing, contrast, clipping, image quality); the main click path, load and console; logged-out access matches CHARTER (a login page for a private site, content for a public one; never blank or 404); Safari-compatible HTTPS. Open the final link in Chrome.

Record measured metrics and resources in STATE. Record every deliverable with `marathon.py deliver <dir> "<name>" <url or path>` at the first release and when a new kind of output appears (a glob such as `renders/cut-v*.mp4` keeps pointing at the newest version); progress reports list them as links.

## Delivery

In chat give status first, then the live link, scores, the R/Q checklist and the lead's pick for the next round; the rest below goes in the summary (item 2), linked from chat. Include:
1. Verified link as a labelled markdown link (`[站点名](https://…/)`; never Chinese text or full-width punctuation straight after a bare URL), and the deployed commit/release ID in a separate sentence.
2. Summary in the site or SUMMARY.md: result, scores, gaps, compromises.
3. Continuation files: CHARTER, STATE, DECISIONS history when present, PROMPTS and README with build/test/publish steps.
4. Source repo and pushed commit hash.
5. Every R/Q item marked ✅ done / ❌ not done / ⚠️ changed.
6. Running hours, marathon.py usage `<dir>` totals and approved spend. Missing lead-token baseline is unknown, not zero; do not present API-equivalent estimates as subscription charges.
7. Next round: the three changes most worth doing next to make it better ([better.md](better.md): the lead's own, unadopted ones and the last gate's `BETTER:` lines), each with hours and the expected gain, the lead's pick first.

For a stop memo, use gate.md's memo structure.

## Close

Keep dated process notes in the project; merge rules worth reusing into lessons.md (at most 3,000 characters), and move reusable files under 10 MB to your own assets folder.

After successful shipping: marathon.py set `<dir>` --status done --reason "shipped `<link>`". Other stop statuses follow gate.md. This closes Marathon continuation, not an external Codex goal.
