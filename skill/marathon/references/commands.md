# CLI and maintenance

Use `python <installed-skill>/scripts/marathon.py -h` and subcommand -h; never live launches for syntax checks.

status is compact; --full expands, --report includes archived history. Directory-free status lists projects (--days/--json/--sessions/--widget/--markdown). usage defaults to totals; --full/--by-role expand. Worker list: `marathon.py worker list <dir>` or `worker <dir>` without ID. log keeps stdin -, --lead, --at.

Forms live in each command's help: `ask -h` (questions, timer, replies), `worker -h` (ledger rows), `score -h` (flags; gate.md says when), `handoff -h`. `evidence` prints the gate's next commands, and `score` prints the adjudication format when reviewers disagree.

Tests: run each scripts/test_*.py (and, in a source checkout, tools/test_package.py); they fake network and models and isolate MARATHON_CLAUDE_HOME, MARATHON_REPOS_ROOT and MARATHON_OVERVIEW_GLOBS. Optional load gate: a load_limits.py next to marathon.py with check(kind) -> (ok, why, details) and describe() makes new Codex workers wait while the PC is busy; MARATHON_NO_LOAD_GATE=1 skips it. A ready one ships as scripts/load_limits.example.py (whole-PC CPU and RAM at most 80%, MARATHON_LOAD_CAP to change; standard library only): copy it to load_limits.py to turn the gate on.
