#!/usr/bin/env python
"""Claude Code Stop hook: keep a running marathon project going.

Acts only for a session registered by `marathon.py set <dir> --status running` (or `claim`) whose STATE.md says
`status: running`. Every other session and status: exit 0 silently.
The registry file is per session (`active/<session_id>.json`), so the folder the lead works in does not matter: a lead
that changes folders is still the same session. To use the window for other work, pause the project first.
Every time a registered session is allowed to stop, one line goes to ~/.claude/marathon/hook-log.txt with the reason.
- waiting_on set (lead waits for background workers or commands, which notify the session when they finish or fail) and
  younger than WAIT_MAX_MIN, with budget left → allow the turn to end. The limit only applies at the next Stop event; it is
  not a timer.
  Exception: at ANCHOR_MIN_K+ context with a Handoff block older than the last worker or user change, block once (per
  change) so the lead refreshes it before going idle: Claude Code compacts a session left idle for an hour (2026-11-17).
  Same for quota watchers: fewer than 2 armed for this Claude Code process → block once (per process, then every
  WATCH_RETELL_MIN) with the command. A restarted process inherits no watcher that can wake it (2026-11-17).
- budget reached (work hours ≥ budget_hours) → block once: ship the best verified version, write the decision memo.
- otherwise block and tell Claude to continue. Progress = a change in the key STATE fields; after STALE_LIMIT
  continues without progress, block one last time asking for the decision memo, then allow stops (recorded as
  released=stale in the registry; progress re-arms it). The MAX_BLOCKS-th continue asks for the memo; after that, stops pass.
Errors never break the session: they are logged to ~/.claude/marathon/hook-errors.log and the stop is allowed.
API failures fire StopFailure, not Stop; your runtime handles quota recovery.
"""
import datetime as dt
import hashlib
import json
import os
import re
import sys
import tempfile
import traceback
from pathlib import Path

MAX_BLOCKS = 200
STALE_LIMIT = 3
WAIT_MAX_MIN = 90
BASE = Path(os.environ.get("MARATHON_CLAUDE_HOME") or Path.home() / ".claude") / "marathon"  # override for tests
REGISTRY = BASE / "active"
KEYS = ("phase", "progress", "targets_met", "gate_round", "last_score", "next", "changed", "link", "waiting_on")
IDLE_MIN = 30        # a gap longer than this without activity is not work time ...
WAIT_IDLE_MIN = 90   # ... or this long while the lead has said it waits for background work (waiting_on)
# A Claude lead stays in one session and Claude Code compacts it: when left idle ~1 h at 200k+ context (idle compaction,
# Claude Code 2.1.309+) or at its auto-compact window. Above this many thousand tokens the lead keeps STATE.md's Handoff
# block newer than its last worker or user change, so whatever the summary drops can be found again (2026-11-17).
ANCHOR_MIN_K = int(os.environ.get("MARATHON_ANCHOR_MIN_K") or 150)
WATCH_RETELL_MIN = 30    # repeat the missing-watcher command at most this often within one Claude Code process
HANDOFF_WAIT_MIN = 15    # an unclaimed hand-off older than this is aborted and the old lead continues (user, 2026-11-17)
TERMINAL = {"done", "partial", "failed", "timeout", "fallback", "asking"}
# What to do now, per phase: shown when the hook continues the lead and at the end of `marathon.py status`.
PHASE_TODO = {
    "intake": ("Write CHARTER 'What the user will do with it' in the user's words, with 2-3 ways it could be wrong.",
               "Ask at most 5 questions with marathon.py ask (one line: ask <dir> \"question\" --options \"A|B\"); defaults apply after 10 minutes.",
               "Start research while the questions are open."),
    "research": ("Put 3-5 of the best examples of the same kind in research/benchmark/ and write BORROW.md before the first build worker.",
                 "Researchers write notes to disk; read only the short summary."),
    "build": ("Every brief carries 'What the user will do with it'; a fix brief names its files and the problems to fix.",
              "At 15-20% of the budget send the direction preview (marathon.py ask, default keep going).",
              "Wait for workers in the background (marathon.py wait <dir> --for <ids>); when the user writes, answer in a sentence or two first."),
    "gate": ("Fix the problem list from the most serious down, and fix whole classes, not single instances.",
             "Two gates by default; confirm fixes with a fix check, not another gate. Final gate with no critical: fix everything, fix-check the majors, ship.",
             "Never pause to wait for the user's score; only going live waits for the user."),
    "ship": ("Release the final fixed commit after its hard checks pass and the fix check confirms the majors; go live on the user's word where CHARTER says so.",
             "Report what changed, what is left and the links."),
}


def record_activity(project, waiting):
    """Mark the project active now. If the last activity (.tmp/activity or STATE.md, whichever is newer) is older than the
    allowed idle time, first append the uncounted part of the gap to .tmp/idle-gaps ("<start> <end>" epoch seconds), so
    every later reading of the budget clock leaves it out, whoever touched first."""
    tmp = Path(project) / ".tmp"
    mark, state = tmp / "activity", Path(project) / "STATE.md"
    times = [p.stat().st_mtime for p in (mark, state) if p.exists()]
    t_now = dt.datetime.now().timestamp()
    tmp.mkdir(parents=True, exist_ok=True)
    if times:
        allow = (WAIT_IDLE_MIN if waiting else IDLE_MIN) * 60
        last = max(times)
        if t_now - last > allow:
            with (tmp / "idle-gaps").open("a", encoding="utf-8") as f:
                f.write(f"{last + allow:.0f} {t_now:.0f}\n")
    mark.touch()


def idle_hours_since(project, start_ts):
    """Uncounted idle hours recorded after start_ts (the start of the open running segment)."""
    total = 0.0
    try:
        for line in (Path(project) / ".tmp" / "idle-gaps").read_text(encoding="utf-8").splitlines():
            a, _, b = line.partition(" ")
            total += max(0.0, float(b) - max(float(a), start_ts))
    except (OSError, ValueError):
        pass
    return total / 3600


def last_activity(project):
    times = [p.stat().st_mtime for p in (Path(project) / ".tmp" / "activity", Path(project) / "STATE.md") if p.exists()]
    return max(times) if times else None


def phase_key(phase):
    p = (phase or "").lower()[:30]  # the phase name, not the notes after it
    for key, words in (("intake", ("intake", "准备")), ("research", ("research", "研究", "调研")),
                       ("ship", ("ship", "release", "deliver", "发布", "交付", "上线")), ("gate", ("gate", "review", "评审", "终审"))):
        if any(w in p for w in words):
            return key
    return "build"


def context_tokens(path):
    """Context size of the latest assistant turn, read from the tail of the session transcript (0 when unknown)."""
    try:
        p = Path(path)
        size = p.stat().st_size
        with p.open("rb") as f:
            f.seek(max(0, size - 400_000))
            tail = f.read().decode("utf-8", "replace")
    except (OSError, TypeError, ValueError):
        return 0
    for line in reversed(tail.splitlines()):
        if '"usage"' not in line:
            continue
        try:
            u = (json.loads(line).get("message") or {}).get("usage") or {}
        except (ValueError, AttributeError):
            continue
        n = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        if n:
            return n
    return 0


def workers_running(project):
    p = Path(project) / "audits" / "workers.csv"
    try:
        import csv
        with p.open(encoding="utf-8", newline="") as f:
            return any(r.get("started") and not r.get("ended") and r.get("status") not in TERMINAL for r in csv.DictReader(f))
    except OSError:
        return False


def workers_asking(project):
    """Ids of workers that stopped with questions for the lead (status asking in audits/workers.csv)."""
    p = Path(project) / "audits" / "workers.csv"
    try:
        import csv
        with p.open(encoding="utf-8", newline="") as f:
            return [r["id"] for r in csv.DictReader(f) if r.get("status") == "asking"]
    except (OSError, KeyError):
        return []


def last_change(project):
    """Epoch seconds of the newest real change: a worker starting or ending (the started/ended columns of
    audits/workers.csv) or a user message (PROMPTS.md mtime); 0 if neither. Not the ledger's mtime: running workers
    rewrite their minutes and token counts there every few minutes, which made the handoff reminder repeat with
    nothing new to record (user, 2026-11-29)."""
    import csv
    times = []
    try:
        times.append((Path(project) / "PROMPTS.md").stat().st_mtime)
    except OSError:
        pass
    ledger = Path(project) / "audits" / "workers.csv"
    try:
        with open(ledger, encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                for key in ("started", "ended"):
                    try:
                        times.append(dt.datetime.fromisoformat((row.get(key) or "").strip()).timestamp())
                    except ValueError:
                        pass
    except OSError:
        pass
    return max(times, default=0.0)


def handoff_stale(project, fm):
    """'' when STATE.md's Handoff block (front-matter handoff_at) is at least as new as the last change, else why not."""
    changed = last_change(project)
    try:
        written = dt.datetime.fromisoformat(fm.get("handoff_at") or "").timestamp()
    except ValueError:
        return "no Handoff block written yet"
    return "" if written + 1 >= changed else "the Handoff block is older than the last worker or user change"


def anchor_reminder(project, fm, info, transcript, tool):
    """One reminder per change while context is past ANCHOR_MIN_K and the Handoff block is stale; '' otherwise."""
    why = handoff_stale(project, fm)
    if not why:
        return ""
    stamp = f"{last_change(project):.0f}"
    if info.get("anchor_told") == stamp:
        return ""
    used = context_tokens(transcript)
    if used < ANCHOR_MIN_K * 1000:
        return ""
    info["anchor_told"] = stamp
    return (f"Context is {used // 1000}k tokens and {why}. Claude Code compacts this session by itself (left idle ~1 h, or at "
            f"its window), and this lead continues in the same session. Before going idle, refresh it: `{tool} handoff \"{project}\" "
            "--save-only --note \"pending: <user or coordinator instructions not yet done, verbatim, or none>\" --note "
            "\"believe: <judgments not written anywhere else, or none>\"` (running workers and next are added for you).")


def watch_note(sid, fm, info):
    """The command to start missing quota watchers when fewer than SLOTS can wake this Claude Code process, once per
    process and then every WATCH_RETELL_MIN; '' when armed, told already, or auto_resume is off."""
    if fm.get("auto_resume", "on").strip().lower() in ("off", "no", "false", "0"):
        return ""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import quota_watch as qw  # noqa: E402
        n = qw.armed(qw.STATE / sid)
        if n >= qw.SLOTS:
            return ""
        me, now, told = str(qw.owner_of(os.getpid())), dt.datetime.now().timestamp(), info.get("watch_told") or {}
        if told.get("owner") == me and now - told.get("at", 0) < WATCH_RETELL_MIN * 60:
            return ""
        info["watch_told"] = {"owner": me, "at": now}
        return (f"Quota watch: {n}/{qw.SLOTS} armed for this Claude Code process (watchers started by an earlier process can't "
                f"wake it). Start {qw.SLOTS - n} now, each as its own Bash call with run_in_background: {qw.command()}")
    except Exception:  # never let the watcher check break the hook
        return ""


def save(path, info):
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".reg.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(info, f)
    os.replace(tmp, path)


def front(text):
    text = text.lstrip("﻿").replace("\r\n", "\n")
    m = re.match(r"^---\n(.*?)\n---", text, re.S)
    fm = {}
    for line in (m.group(1).splitlines() if m else []):
        if ":" in line:
            k, v = line.split(":", 1)
            fm[k.strip()] = v.strip().strip('"').strip("'")
    return fm


def minutes_since(stamp):
    try:
        return (dt.datetime.now() - dt.datetime.fromisoformat(stamp)).total_seconds() / 60
    except (TypeError, ValueError):
        return 1e9


def release_if_idle():
    """The last running marathon here ended outside marathon.py (STATE edited by hand): take the hook out of settings."""
    if not any(REGISTRY.glob("*.json")):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import marathon  # noqa: E402  (only on this rare path)
        marathon.release_hook_if_idle()


def log_release(sid, project, reason):
    """One line per allowed stop of a registered session, so a stop can be explained afterwards."""
    try:
        BASE.mkdir(parents=True, exist_ok=True)
        with (BASE / "hook-log.txt").open("a", encoding="utf-8") as f:
            f.write(f"{dt.datetime.now().isoformat(timespec='seconds')} {sid} {Path(project).name}: {reason}\n")
    except OSError:
        pass


def block(reason):
    print(json.dumps({"decision": "block", "reason": reason}))


def main():
    data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig") or "{}")
    sid = data.get("session_id")
    if not sid:
        return
    reg = REGISTRY / f"{sid}.json"
    if not reg.exists():
        return
    info = json.loads(reg.read_text(encoding="utf-8"))
    project = Path(info["project"])
    state = project / "STATE.md"
    if not state.exists():
        log_release(sid, project, "STATE.md missing: unregistered")
        reg.unlink()
        release_if_idle()
        return
    fm = front(state.read_text(encoding="utf-8-sig"))
    if fm.get("status") != "running":
        log_release(sid, project, f"status {fm.get('status') or '?'}: unregistered")
        reg.unlink()
        release_if_idle()
        return
    tool = 'python ~/.claude/skills/marathon/scripts/marathon.py'
    try:
        record_activity(project, bool(fm.get("waiting_on")))  # the lead just ended a turn: the project is active
    except OSError:
        pass
    try:
        open_h = 0.0
        if fm.get("running_since"):
            start = dt.datetime.fromisoformat(fm["running_since"]).timestamp()
            open_h = max(0.0, (dt.datetime.now().timestamp() - start) / 3600 - idle_hours_since(project, start))
        work = float(fm.get("work_hours") or 0) + open_h
        budget = float(fm.get("budget_hours") or 0)
    except ValueError:
        work, budget = 0.0, 0.0
    if fm.get("waiting_on") and minutes_since(fm.get("waiting_since")) < WAIT_MAX_MIN and not (budget and work >= budget):
        # The wait is where Claude Code's idle compaction strikes, so the context check runs here too (it used to run
        # only on the continue path below, which a waiting lead never reaches: 0 of 48 stops on 2026-11-17).
        note = " ".join(x for x in (anchor_reminder(project, fm, info, data.get("transcript_path"), tool), watch_note(sid, fm, info)) if x)
        save(reg, info)
        if note:
            block(f"Marathon project {project.name}: {note} Then end the turn; the wait ({fm.get('waiting_on')}) still holds.")
            return
        log_release(sid, project, f"waiting on {fm.get('waiting_on')}")
        return
    if budget and work >= budget and not info.get("budget_told"):
        info["budget_told"] = True
        save(reg, info)
        block(f"Marathon project {project.name}: the work budget ({budget:g} h) is used up ({work:.1f} h). Do the BUDGET stop in the "
              f"marathon skill's gate.md now: ship the best version that passes the release checks, write the decision memo, then "
              f"`{tool} set \"{project}\" --status paused --reason budget` and stop.")
        return
    pending = fm.get("handoff_pending")
    if pending and minutes_since(pending) >= HANDOFF_WAIT_MIN and info.get("handoff_told") != pending:
        # The Claude app shows a lead-started successor as a card that waits for a click; never sit idle on it (2026-11-17).
        info["handoff_told"] = pending
        save(reg, info)
        block(f"Marathon project {project.name}: no successor has claimed the hand-off of {pending} within {HANDOFF_WAIT_MIN} min. "
              f"Don't wait for it: `{tool} handoff-abort \"{project}\"`, withdraw the successor card (dismiss_task), and keep leading "
              "here from STATE.md next; Claude Code compacts the context by itself and marathon's compact hooks re-anchor it. "
              "Keep the Handoff block current instead of handing off again.")
        return
    sig = hashlib.sha1("|".join(fm.get(k, "") for k in KEYS).encode("utf-8")).hexdigest()
    info["stale"] = info.get("stale", 0) + 1 if sig == info.get("sig") else 0
    info["sig"] = sig
    if info.get("blocks", 0) >= MAX_BLOCKS or info["stale"] > STALE_LIMIT:
        info["released"] = "cap" if info.get("blocks", 0) >= MAX_BLOCKS else "stale"
        save(reg, info)
        log_release(sid, project, "auto-continue cap reached" if info["released"] == "cap" else f"no STATE change across {STALE_LIMIT} continues")
        return
    info["blocks"] = info.get("blocks", 0) + 1
    info.pop("released", None)
    extra = []
    note = anchor_reminder(project, fm, info, data.get("transcript_path"), tool)  # replaces the 300k new-session hand-off
    if note:
        extra.append(note)
    watch = watch_note(sid, fm, info)
    if watch:
        extra.append(watch)
    asking = workers_asking(project)
    if asking:
        extra.append(f"Workers waiting for your answer: {', '.join(asking)}. Read the questions in each report and answer with "
                     f"`codex_worker.py steer \"{project}\" --id <id> \"<answer>\"` before anything else; a question only the "
                     "user can decide goes through marathon.py ask.")
    review = fm.get("plateau_review") or ""
    if review.startswith("due") and info.get("plateau_told") != review:
        info["plateau_told"] = review
        extra.append("Plateau review due: write 2-3 options with a recommendation, send them with marathon.py ask, keep going on the recommendation.")
    save(reg, info)
    if info["blocks"] == MAX_BLOCKS:
        block(f"Marathon project {project.name}: this is the last automatic continue ({MAX_BLOCKS}). Finish the current step, write the "
              f"decision memo (gate.md, Stop and memo), then `{tool} set \"{project}\" --status paused --reason \"auto-continue cap\"` and stop.")
        return
    if info["stale"] == STALE_LIMIT:
        block(f"Marathon project {project.name}: STATE.md has not changed across {STALE_LIMIT} continues, so the run looks stuck. "
              f"Do not loop again. Write the decision memo (gate.md, Stop and memo: what blocks progress, options, parked questions), "
              f"then `{tool} set \"{project}\" --status blocked --reason \"...\"` (or paused) and stop.")
        return
    block(f"Marathon project {project.name} is still running (phase {fm.get('phase', '?')}; next: {fm.get('next', '?')}). "
          "Don't stop now; questions for the user go through `marathon.py ask` (defaults apply after ask_wait). Re-read STATE.md, do the next step, and update STATE (marathon.py set / note) as you go. "
          "Park questions with `marathon.py note <dir> parked`. While background workers run and nothing else is useful, "
          "`marathon.py wait <dir> \"<what>\"` lets the turn end until they report. To end the run, use `marathon.py set <dir> --status "
          "done|paused|blocked --reason ...`, and only when a stop condition in gate.md holds. "
          f"Auto-continue {info['blocks']}."
          + "".join(f"\n{x}" for x in extra)
          + f"\nNow ({phase_key(fm.get('phase'))}):" + "".join(f"\n- {x}" for x in PHASE_TODO[phase_key(fm.get('phase'))]))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        try:
            BASE.mkdir(parents=True, exist_ok=True)
            with (BASE / "hook-errors.log").open("a", encoding="utf-8") as f:
                f.write(f"{dt.datetime.now().isoformat()} {traceback.format_exc()}\n")
        except OSError:
            pass
    sys.exit(0)
