# External Codex and Gemini workers

Installed paths:

~~~text
codex_worker.py run <dir> --id W12 --brief .tmp/briefs/W12.md --class build --minutes 60
codex_worker.py steer <dir> --id W12 "correction" --minutes 30
~~~

Chains: [profiles](profiles.md). Gates default to Astra high and stay GPT-only.

Gemini (`neon`) workers: [agy-workers](agy-workers.md).

Classes: build/ui/test/data/research/ops/gate; gate needs --sha (gate.md). --model overrides. --brief: caller-relative/absolute; --out: project-relative. Repeatable --image on run. IDs: letters/digits/_/-, consistent case, unique/task.

run/steer lower their own priority before Codex starts (below-normal / nice 10; the whole tree inherits it); `MARATHON_NORMAL_PRIORITY=1` opts out, only for a worker that measures fps or timing. Non-gates: full access unless --read-only; gates: pinned snapshot, scratch-only writes.

Harness deletes .tmp/<id>/ after non-gate DONE/FAILED; TIMEOUT/PARTIAL/infra or --keep-scratch retains it. Shared folders excluded; leftovers reported. Unrelated integrations stay unused.

Attempts: .tmp/reports/<id>.a<N>.md/events/errors. Only zero-exit DONE/PARTIAL/FAILED/ASKING promotes <id>.md/--out (or turn.completed + 60 s: killed). Failed attempts retain old output; see ledger/report.

`codex_backends`: subscription by default; both MARATHON_API_BASE_URL and MARATHON_API_KEY enable api,subscription. Use a Responses-compatible base URL (e.g. https://api.openai.com/v1). --backend api overrides the start once. Keys stay in the child environment; no permanent config edits. Gates use identical routing.
The harness retries automatically. Before tools, infrastructure failures try other backends for the same model; a backend that does not offer the model yet first runs the role's previous id once (noted in the ledger). After tools, quota can move the same model to another backend. Capacity or stream failures can resume on the current backend up to twice, using the next Codex model or retrying the same model after 60 s. Inspect or steer when recovery ends. weak/PARTIAL/FAILED are task results. Chains only advance; in-chain overrides start there, others keep Claude fallbacks only. FALLBACK: lead launches Claude with the same brief. Gates try subsequent configured GPT models only; only astra* satisfies score. ASTRA UNAVAILABLE: gate.md. worker_fallback=none disables model fallback.

run: 60 min/attempt; steer: 30. Zero exit may mean FAILED/TIMEOUT/FALLBACK. steer waits for exit, resumes saved thread/model/effort/read-only/backend (legacy blank = subscription), adds usage/time, no model fallback. Gates recreate pinned SHA; absent SHA needs new run. Claude: each run/steer gets its own run_in_background Bash call (never nohup/&) to wake lead on exit. Codex: check `marathon.py worker <dir>` between steps.
