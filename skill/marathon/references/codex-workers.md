# External Codex and Gemini workers

Run from the Marathon scripts folder with Python and replace the example paths with project paths.

~~~text
codex_worker.py run <dir> --id W12 --brief .tmp/briefs/W12.md --class build --minutes 60
codex_worker.py steer <dir> --id W12 "correction" --minutes 30
~~~

Follow [profiles](profiles.md). For a single-platform gate, run twice on the same commit in fresh sessions. Example for Codex:

~~~text
codex_worker.py run DIR --class gate --id G1a --sha SHA --brief BRIEF --out audits/round-1/astra-a.md
~~~

Use G1b and astra-b.md for the second. Gemini uses neon-a.md and neon-b.md. The filename supplies the reviewer label. Omit --model. Claude-only uses native Claude Code with fable-a and fable-b.

Use minimal integrations by default. For non-gate work select required servers with `--mcp`, and Gemini skills with `--skills`. Reviews use no MCP servers.

Gemini (`neon`) workers: [agy-workers](agy-workers.md).

Classes: build/ui/test/data/research/ops/gate; gate needs --sha (gate.md). --model overrides. --brief: caller-relative/absolute; --out: project-relative. Repeatable --image on run. IDs: letters/digits/_/-, consistent case, unique/task.

Regular Codex workers use workspace-write. Gemini uses `--mode accept-edits`. Gates and `--read-only` use Codex read-only or Gemini `--mode plan`. Do not write to the snapshot, including .scratch/. Leave report writes to the wrapper.

Harness deletes .tmp/<id>/ after non-gate DONE/FAILED; TIMEOUT/PARTIAL/infra or --keep-scratch retains it. Shared folders excluded; leftovers reported. Unrelated integrations stay unused.

Attempts: .tmp/reports/<id>.a<N>.md/events/errors. Only zero-exit DONE/PARTIAL/FAILED/ASKING promotes <id>.md/--out (or turn.completed + 60 s: killed). Failed attempts retain old output; see ledger/report.

`codex_backends`: subscription by default; both MARATHON_API_BASE_URL and MARATHON_API_KEY enable api,subscription. Use a Responses-compatible base URL (e.g. https://api.openai.com/v1). --backend api overrides the start once. Keys stay in the child environment; no permanent config edits. Gates use identical routing.
Retry infrastructure failures only within the selected profile. Before tool use a Codex worker can retry the model on another configured backend. Check the ledger after any fallback. A weak result calls for clearer instructions. Only mixed profiles can hand work to Claude as a fallback or use the missing-Astra procedure in gate.md.

Allow 60 minutes per run attempt, 30 for steer unless configured otherwise. Check status as well as the exit code. Steer a completed non-gate attempt using its saved thread. For a single-platform gate use a new run and unique ID each time. Do not steer a reviewer.
