# Follow-ups

Ordinary questions, opinions and what-if questions get an answer only: no file or published-deliverable changes. Implement only when the user asks for a change; then apply SKILL.md's logging/status rules and add Q/R rows or parameter-ledger entries.

| Kind | Action |
|---|---|
| Content/what-if question | Answer in chat only |
| Requested scenario | Add a labelled scenario; leave baseline parameters unchanged unless adopted |
| Parameter change | Record date/source; recompute every dependent number, chart and conclusion |
| Small change (roughly <1 h compute) | Implement, run affected hard/visual checks, commit candidate, confirm with a fix check (gate.md; a gate only when the user asks for one), republish only when authorized and release checks pass |
| Large change (new domain/module, doubled coverage, long pipeline) | Resume running with a reason, add targets, full build/gate/final cycle, ship; preserve the old link |

When the user asks for a gate on a small change, run an ordinary gate with the configured reviewers (gate.md), with fresh evidence for the affected behaviour.

Every delivered change gets a dated 更新记录/changelog line: what changed and which conclusions moved, by how much. The parameter ledger in CHARTER is authoritative.

“Resume `<project>`”: keep its assigned repo, follow SKILL.md's resume sequence, inspect the last gate and open Q rows, then set `<dir>` --status running --reason "`<reason>`" if work remains. Use fresh context for a major round; do not reread weeks of transcript.

Parallel forks own separate repos/slugs; do not read another fork's output unless the user requests comparison. When requested, compare what differs and why.
