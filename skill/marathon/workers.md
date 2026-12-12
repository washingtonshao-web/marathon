# Build waves

Workers do the bulk and live jobs within SKILL.md's caps. Generate docs/WORKER-RULES.md from [worker-rules](references/worker-rules.md). A brief at .tmp/briefs/<id>.md gives the task, owned files, inputs, CHARTER's "What the user will do with it" and Scoring card, numeric acceptance, class, time, token and paid budgets, and the report path. Workers re-read shared files and return exact patches for files they do not own.

A fix brief names the files to change and the problems to fix, quoting the reviewer or the user; the worker reads only those files and what they directly reference.

Workers never commit, push or start reviewers. Only an ops worker performs a live operation, and its brief must explicitly name and authorize it; this overrides the general shipping rules. Scratch goes to .tmp/<id>/ (the harness cleans it up; workers leave it in place); deliverables and evidence go to audits/ or .tmp/reports/. Leave unrelated integrations unused.

**Browser.** Before a browser run that drives or measures a page (screenshots, visual checks, fps or timing, UI automation) take the lease: `marathon.py lock <dir> browser --owner <id>`; if it is held, do other work. Close the browser and release with --release. The lease is per PC with a 30-minute TTL; renew with the same owner, and never steal a live lease. Reading pages for research needs no lease: web search/fetch, curl or scrapling first; close a browser opened only to read once the page is read.

**Load.** A new Codex worker waits by itself while an optional load gate reports the PC busy (references/commands.md); RAM alone does not hold it while 8 GB is free (`MARATHON_CODEX_MIN_FREE_GB`). A busy PC is never a reason to move worker tasks to native Claude agents, which use no less RAM and cost Claude quota. Every brief says: heavy commands (video renders, speech recognition, big ffmpeg batches) run one at a time, never a second copy of a running render, and a batch is sized by its total (count × time each) before it starts.

Worker chain and models: [profiles](references/profiles.md). [codex-workers](references/codex-workers.md) covers launches. For a Claude-model worker, a Claude lead uses a native agent and a Codex lead the [bridge](references/codex.md). Steer weak output.

Every worker has a row in audits/workers.csv. The wrapper records its own workers; record native and bridge workers yourself, with measured values (`marathon.py worker -h` has the forms). `marathon.py worker <dir>` shows finished-worker statistics by model and class, `usage` does the accounting, and `status` lists workers without new output for 30 minutes.

Writable non-gate workers save .tmp/reports/<id>.full.md and return at most summary_words (default 300), starting DONE, PARTIAL or FAILED (or ASKING, below): items, files, checks, contact sheet, patches, gaps. Read-only workers return full reports. Read summaries, then specific evidence.

**Questions from workers.** A non-gate worker may stop with ASKING instead of guessing, when two requirements conflict or an open choice would waste the work if wrong: up to three questions, each with options and its pick, after finishing what the answer does not affect (the footer says when). It keeps its thread and scratch; `wait --for` returns at once and `status` lists it. Answer from CHARTER, PROMPTS, STATE and research with `codex_worker.py steer <dir> --id <id> "<answer>"`, before other work. A question only the user can decide goes through `marathon.py ask`; unless it is must-decide, steer the worker on with its pick meanwhile. Claude workers' briefs carry the same rule; answer them with SendMessage. ASKING is not a result: score first_pass on the final report.

Finish a thread before steering it; long jobs run as resumable scripts with STATUS.md and a STOP file. Stop your own servers and browsers. Integrate, check and update STATE; a gate follows only where gate.md says (When to gate).
