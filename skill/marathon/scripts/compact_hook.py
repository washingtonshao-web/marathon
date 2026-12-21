#!/usr/bin/env python
"""Claude Code PreCompact and SessionStart(compact) hook for marathon leads (installed with the Stop hook, 2026-11-17).

A Claude lead stays in one session and Claude Code compacts it: at its auto-compact window, or after about an hour idle at
200k+ tokens (idle compaction). This hook acts only for a session registered as the lead of a running project
(~/.claude/marathon/active/<session_id>.json, the Stop hook's registry); every other session, and every subagent event
(it carries agent_id with the parent's session_id), exits at once with no output, with one exception below.
- PreCompact with MARATHON_SAVE_PROMPTS=1: append missing user messages from the current project session to PROMPTS.md. Then provide
  instructions for the summary (Claude Code caps them at 10,000 characters): keep unfinished
  instructions verbatim, the running workers with their report paths, phase and next; name files instead of copying them;
  end with the resume line. Never blocks a compaction.
- SessionStart, source "compact": additionalContext tells the lead it was compacted and to re-read its files and claim
  before anything else, with the running workers and the Handoff block inline.
- Any other session (not a subagent) that read or wrote a STATE.md before the compaction (global CLAUDE.md asks sessions
  over ~1 hour to keep one) gets a short SessionStart(compact) reminder to re-read that file. Which
  file comes from the session's own tool calls, not its folder: one workspace folder holds hundreds of sessions. It adds
  about 100 tokens plus the file read, and nothing for sessions that never used a STATE.md.
Every event, lead or not, adds one line to ~/.claude/marathon/compact-log.txt, so it can be checked afterwards whether the
hook ran for a given compaction (idle compactions are prepared in the background). Errors go to hook-errors.log; the hook
always exits 0.
"""
import csv
import datetime as dt
import json
import os
import re
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stop_hook as sh  # noqa: E402  (same registry, front-matter parser, context reader and terminal statuses)

MAX_CHARS = 9500   # under Claude Code's 10,000-character cap for PreCompact instructions
HANDOFF_CHARS = 3000
TOOL = "python ~/.claude/skills/marathon/scripts/marathon.py"


def lead_of(data):
    """(project, front matter, body) when this event belongs to the registered lead of a running project, else None."""
    if data.get("agent_id"):
        return None
    sid = data.get("session_id")
    reg = sh.REGISTRY / f"{sid}.json" if sid else None
    if not reg or not reg.exists():
        return None
    project = Path(json.loads(reg.read_text(encoding="utf-8"))["project"])
    try:
        text = (project / "STATE.md").read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    except OSError:
        return None
    fm = sh.front(text)
    if fm.get("status") != "running":
        return None
    body = text.split("\n---", 1)[1] if text.startswith("---") and "\n---" in text else text
    return project, fm, body


def running(project):
    try:
        with (project / "audits" / "workers.csv").open(encoding="utf-8", newline="") as f:
            rows = [r for r in csv.DictReader(f) if r.get("started") and not r.get("ended") and r.get("status") not in sh.TERMINAL]
    except OSError:
        return []
    return [f"- {r.get('id')} · {r.get('model') or '?'} · since {r.get('started')} · report {r.get('report') or '?'}" for r in rows]


def section(body, title):
    head, _, tail = body.partition(f"## {title}\n")
    if not _:
        return ""
    end = tail.find("\n## ")
    return (tail if end == -1 else tail[:end]).strip()


def resume_line(project):
    return (f"Resume: read STATE.md (Handoff, Now, Next 3 steps), CHARTER.md, PROMPTS.md entries above ledger_through and "
            f"audits/workers.csv in {project}, then run `{TOOL} claim \"{project}\"` and follow its next.")


def handoff_text(fm, body):
    text = section(body, "Handoff")
    if not text:
        return "Handoff block: none written yet."
    if len(text) > HANDOFF_CHARS:
        text = text[:HANDOFF_CHARS] + "\n… (rest in STATE.md)"
    return f"Handoff block (written {fm.get('handoff_at') or 'at an unknown time'}):\n{text}"


MACHINE_PREFIXES = ("<task-notification", "<side-sessions-event", "<ci-monitor-event", "<command-name>", "<command-message>",
                    "<command-args>", "<local-command", "<agent-message", "<bash-input>", "<bash-stdout>", "<bash-stderr>",
                    "<user-memory-input>", "[Artifact comment", "[Request interrupted", "Caveat: The messages below",
                    "This session is being continued", "[handoff]")
REMINDER_RE = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)


def owner_text(content):
    """The typed words of a user turn's content; None for a tool result, app text or nothing typed."""
    if isinstance(content, str):
        text = content
    else:
        parts = []
        for b in content or []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_result":
                return None
            if b.get("type") == "text":
                parts.append(b.get("text", ""))
            elif b.get("type") == "image":
                parts.append("[image]")
        text = "\n".join(parts)
    text = REMINDER_RE.sub("", text or "").strip()
    return None if not text or text.startswith(MACHINE_PREFIXES) else text


def owner_messages(transcript, since):
    """(local ISO time, text) of every message the owner typed in this transcript at or after `since` (epoch seconds):
    typed turns and messages queued while a turn ran. Not tool results, app or hook turns, other sessions' messages, or a
    brief another session started this one with."""
    out = []
    if not transcript:
        return out
    try:
        f = open(transcript, encoding="utf-8", errors="replace")
    except OSError:
        return out
    with f:
        for line in f:
            if '"user"' not in line and "queued_command" not in line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            text, ts = None, d.get("timestamp") or ""
            if d.get("type") == "user" and not (d.get("isMeta") or d.get("isCompactSummary") or d.get("isSidechain")):
                if (d.get("origin") or {}).get("kind") == "peer" or "host_synthetic" in (d.get("promptSource"), d.get("turnOrigin")) \
                        or d.get("turnOrigin") not in (None, "", "human"):
                    continue
                text = owner_text((d.get("message") or {}).get("content"))
            elif d.get("type") == "attachment":
                a = d.get("attachment") or {}
                if a.get("type") == "queued_command" and (a.get("origin") or {}).get("kind") == "human" and not a.get("isMeta"):
                    text, ts = owner_text(a.get("prompt")), a.get("timestamp") or ts
            if not text:
                continue
            try:
                when = dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
            except ValueError:
                continue
            if when >= since:
                out.append((dt.datetime.fromtimestamp(when).isoformat(timespec="seconds"), text))
    return out


def squash(text):
    return re.sub(r"\s+", " ", text).strip()


def save_owner_words(project, fm, transcript):
    """Append to PROMPTS.md, word for word, the owner's messages it does not hold yet; return how many were added."""
    prompts = project / "PROMPTS.md"
    try:
        since = dt.datetime.fromisoformat(fm.get("started") or "").timestamp()
    except ValueError:
        return 0  # no safe boundary between this project and earlier sessions
    try:
        current = prompts.read_text(encoding="utf-8-sig")
    except OSError:
        return 0
    if prompts.is_symlink():
        return 0
    held, added = squash(current), []
    for at, text in owner_messages(transcript, since):
        if squash(text) not in held:
            held += " " + squash(text)
            added.append((at, text))
    if not added:
        return 0
    n = len(re.findall(r"^## #\d+ ", current, re.M))
    with prompts.open("a", encoding="utf-8") as f:
        for at, text in added:
            n += 1
            f.write(f"\n## #{n} · {at} · user\n{text.strip()}\n(saved before compaction by compact_hook: the lead had not logged it)\n")
    return len(added)


def precompact(project, fm, body, saved=0):
    workers = running(project)
    parts = [
        f"This session is the lead of the running marathon project {project.name} ({project}). Its files are the source of "
        "truth; this summary only has to let the lead find its place again. In the summary:",
        "- Keep word for word every user or coordinator instruction that has not been carried out yet, in time order with when it was given.",
        "- When a later message changes or cancels an earlier one, the latest wins: keep the latest wording, say which earlier "
        "instruction it replaced, and never list a replaced instruction as still to do.",
        "- Keep the phase, gate round, the step in progress and the next step, and any decision made since STATE.md was last written.",
        "- Keep every worker or background command still running, with its id and report or output path (workers listed below).",
        "- Do not copy file contents, logs, tool output or worker reports that are on disk: name the file path instead.",
        f"- End the summary with this line: {resume_line(project)}",
        f"Phase: {fm.get('phase', '?')}; next: {fm.get('next', '?')}; waiting on: {fm.get('waiting_on') or 'nothing'}.",
        "Workers running now (audits/workers.csv):\n" + ("\n".join(workers) if workers else "- none"),
        handoff_text(fm, body),
    ]
    if saved:
        parts.insert(1, f"- {saved} message(s) the user typed were not in PROMPTS.md; this hook has just appended them word for "
                        "word. Say so in the summary: after compaction, reconcile them like any entry above ledger_through.")
    out = "\n".join(parts)
    return out if len(out) <= MAX_CHARS else out[:MAX_CHARS - 40] + "\n… (truncated; see STATE.md)"


def reanchor(project, fm, body):
    workers = running(project)
    return "\n".join([
        f"This session was just compacted. You are still the lead of the running marathon project {project.name} ({project}).",
        "Before any other step: " + resume_line(project),
        "Where the summary and the files differ, the files win. Do not restart work a running worker is doing.",
        "Workers running now (audits/workers.csv):\n" + ("\n".join(workers) if workers else "- none"),
        handoff_text(fm, body),
    ])


STATE_TOOLS = {"Read", "Write", "Edit", "MultiEdit"}
MAX_STATE_FILES = 2


def session_state(data):
    """STATE.md files this session itself read or wrote (Read/Write/Edit tool calls in its transcript), newest use first.
    Not the folder's: many sessions share one workspace folder whose STATE.md belongs to a single task.
    The transcript keeps the lines from before a compaction, so the calls are still there afterwards."""
    tp = data.get("transcript_path")
    if data.get("agent_id") or not tp:
        return []
    used = {}
    try:
        with open(tp, encoding="utf-8", errors="replace") as f:
            for n, line in enumerate(f):
                if "STATE.md" not in line or '"tool_use"' not in line:
                    continue
                try:
                    content = (json.loads(line).get("message") or {}).get("content") or []
                except ValueError:
                    continue
                for c in content if isinstance(content, list) else []:
                    fp = (c.get("input") or {}).get("file_path") if isinstance(c, dict) and c.get("type") == "tool_use"                         and c.get("name") in STATE_TOOLS else None
                    if isinstance(fp, str) and Path(fp).name.lower() == "state.md":
                        used[str(Path(fp)).lower()] = (n, Path(fp))
    except OSError:
        return []
    files = [p for _, p in sorted(used.values(), key=lambda v: v[0], reverse=True) if p.is_file()]
    return files[:MAX_STATE_FILES]


def state_reminder(paths):
    listed = "; ".join(f"{p} (last changed {dt.datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec='minutes')})"
                       for p in paths)
    what, it = ("these state files", "them") if len(paths) > 1 else ("this state file", "it")
    return (f"This session was just compacted. Before that it worked with {what}: {listed}. "
            f"Before your next step, re-read {it} and any file named there as the place to resume from. Where a state file "
            "and the summary differ, the file wins, except for user messages newer than the file. Update it at the next milestone.")


def log(data, event, lead, chars, note=""):
    try:
        sh.BASE.mkdir(parents=True, exist_ok=True)
        ctx = sh.context_tokens(data.get("transcript_path")) // 1000
        with (sh.BASE / "compact-log.txt").open("a", encoding="utf-8") as f:
            f.write(f"{dt.datetime.now().isoformat(timespec='seconds')} {data.get('session_id')} {event} "
                    f"trigger={data.get('trigger') or data.get('source') or '?'} ctx={ctx}k "
                    f"{'lead ' + lead.name if lead else 'not-lead'}{note} out={chars}\n")
    except OSError:
        pass


def main():
    data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig") or "{}")
    event = data.get("hook_event_name") or ""
    if event == "SessionStart" and data.get("source") != "compact":
        return
    found = lead_of(data)
    out, note = "", ""
    if found and event == "PreCompact":
        saved = 0
        try:
            if os.environ.get("MARATHON_SAVE_PROMPTS") == "1":  # PROMPTS.md may be tracked or published.
                saved = save_owner_words(found[0], found[1], data.get("transcript_path"))
        except Exception:  # saving the words never stops the summary instructions; the error is logged
            with (sh.BASE / "hook-errors.log").open("a", encoding="utf-8") as f:
                f.write(f"{dt.datetime.now().isoformat(timespec='seconds')} save_owner_words\n{traceback.format_exc()}\n")
        note = f" saved={saved}" if saved else ""
        out = precompact(*found, saved=saved)
        print(out)
    elif event == "SessionStart":
        if found:
            out = reanchor(*found)
        else:
            states = session_state(data)
            if states:
                out, note = state_reminder(states), " state=" + ",".join(p.parent.name for p in states)
        if out:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": out}}))
    if not data.get("agent_id"):
        log(data, event, found[0] if found else None, len(out), note)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        main()
    except Exception:
        try:
            sh.BASE.mkdir(parents=True, exist_ok=True)
            with (sh.BASE / "hook-errors.log").open("a", encoding="utf-8") as f:
                f.write(f"{dt.datetime.now().isoformat()} compact_hook {traceback.format_exc()}\n")
        except OSError:
            pass
    sys.exit(0)
