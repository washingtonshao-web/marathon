#!/usr/bin/env python
"""Wake a Claude Code session once its usage limit has reset.

Start it from the session as a background Bash command (run_in_background). While it waits it uses no tokens and
talks to nothing: every --poll seconds it reads the tail of this session's transcript. When the session's newest
usage-limit error has no normal reply after it (notifications and notes in between don't count) and that error's reset
time plus --grace has passed, it prints one line and exits; the exit is what wakes the idle session, and that turn is
the continuation.

Each session keeps SLOTS watchers. Each error is claimed once, so the second watcher covers a wake that hit the limit
again; the woken turn starts a replacement (`--status` says how many are missing). A watcher lives at most
--max-hours. Claude only: Codex has no such wake.

Only the Claude Code process that started a watcher (its owner) hears it exit. So a watcher leaves once its owner has
ended, a watcher whose owner is gone never counts as armed, and starting a watcher ends such orphans first. On
2026-11-17 a 401 ended four leads' processes; the sessions came back in new processes at 04:03, the old watchers ran on
as orphans (Windows keeps them), held both slots ("already armed; nothing started"), fired at 07:23 into processes that
no longer existed, and the leads sat 14-39 h until someone pressed Try again.
"""
import argparse
import glob
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

SLOTS = 2
STATE = Path(os.environ.get("MARATHON_CLAUDE_HOME") or Path.home() / ".claude") / "quota-watch"  # override for tests
OWNER_NAMES = ("claude", "node", "bun")  # Claude Code's own process, in this order of preference, nearest first
WAKE_WINDOW = 600     # a first reply this soon after a watcher fired is that watcher's wake; a later one is not
UNKNOWN = "unknown"   # ancestry can't be read here (no psutil off Windows): behave as before ownership existed

p = argparse.ArgumentParser()
p.add_argument("--session", default=os.environ.get("CLAUDE_CODE_SESSION_ID"))
p.add_argument("--transcript", help="transcript path (tests); default: found from --session")
p.add_argument("--grace", type=int, default=180, help="seconds after the reset before waking")
p.add_argument("--poll", type=int, default=60)
p.add_argument("--state", default=str(STATE))
p.add_argument("--max-hours", type=float, default=7 * 24)
p.add_argument("--status", action="store_true", help="print how many watchers are armed for this session, then exit")


# ---------- processes: which Claude Code process started a watcher, and does it still run ----------
def _win():
    import ctypes
    from ctypes import wintypes as w
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.restype, k.CreateToolhelp32Snapshot.argtypes = w.HANDLE, (w.DWORD, w.DWORD)
    k.OpenProcess.restype, k.OpenProcess.argtypes = w.HANDLE, (w.DWORD, w.BOOL, w.DWORD)
    k.CloseHandle.argtypes = (w.HANDLE,)
    k.GetExitCodeProcess.argtypes = (w.HANDLE, ctypes.POINTER(w.DWORD))
    k.GetProcessTimes.argtypes = (w.HANDLE,) + (ctypes.POINTER(w.FILETIME),) * 4

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("th32ProcessID", w.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", w.DWORD), ("cntThreads", w.DWORD), ("th32ParentProcessID", w.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", w.DWORD), ("szExeFile", ctypes.c_wchar * 260)]
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = (w.HANDLE, ctypes.POINTER(Entry))
    return ctypes, w, k, Entry


def processes():
    """{pid: (parent pid, lower-case name without .exe)}; None when this platform can't say."""
    if os.name == "nt":
        ctypes, w, k, Entry = _win()
        snap = k.CreateToolhelp32Snapshot(2, 0)  # TH32CS_SNAPPROCESS
        if not snap or snap == w.HANDLE(-1).value:
            return None
        out, e = {}, Entry()
        e.dwSize = ctypes.sizeof(Entry)
        ok = k.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            out[e.th32ProcessID] = (e.th32ParentProcessID, e.szExeFile.lower().removesuffix(".exe"))
            ok = k.Process32NextW(snap, ctypes.byref(e))
        k.CloseHandle(snap)
        return out
    try:
        import psutil
    except ImportError:
        return None
    return {q.info["pid"]: (q.info["ppid"] or 0, (q.info["name"] or "").lower()) for q in psutil.process_iter(["pid", "ppid", "name"])}


def started(pid):
    """Start time of a running process, None once it has ended (or can't be opened)."""
    if os.name == "nt":
        ctypes, w, k, _ = _win()
        h = k.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return None
        try:
            code, t = w.DWORD(), [w.FILETIME() for _ in range(4)]
            if not k.GetExitCodeProcess(h, ctypes.byref(code)) or code.value != 259:  # STILL_ACTIVE
                return None
            if not k.GetProcessTimes(h, *(ctypes.byref(x) for x in t)):
                return None
            return (t[0].dwHighDateTime << 32) | t[0].dwLowDateTime
        finally:
            k.CloseHandle(h)
    try:
        import psutil
        return psutil.Process(int(pid)).create_time()
    except Exception:
        return None


def owner_of(pid):
    """[pid, start] of the Claude Code process `pid` runs under; None when there is none (an orphan); UNKNOWN when this
    platform can't tell. Each step up must have started no later than its child, so a reused parent id is no parent."""
    table = processes()
    if table is None:
        return UNKNOWN
    chain, cur, t = [], int(pid), started(pid)
    while t is not None and cur in table and len(chain) < 40:
        parent = table[cur][0]
        pt = started(parent) if parent in table and parent != cur else None
        if pt is None or pt > t:
            break
        chain.append((parent, table[parent][1], pt))
        cur, t = parent, pt
    for want in OWNER_NAMES:
        for q, name, qt in chain:
            if name == want:
                return [q, qt]
    return None


def alive(owner):
    return isinstance(owner, list) and started(owner[0]) == owner[1]


def read_slot(slot: Path):
    """(watcher pid, owner) from a slot file. Owner is [pid, start], "none" (started outside Claude Code: tests) or
    UNKNOWN; a slot written before owners were recorded holds only the pid, and its owner is looked up now."""
    try:
        text = slot.read_text(encoding="utf-8").strip()
    except OSError:
        return None, None
    try:
        rec = json.loads(text)
    except ValueError:
        return None, None
    if isinstance(rec, dict):
        return rec.get("pid"), rec.get("owner", UNKNOWN)
    return (rec, owner_of(rec)) if isinstance(rec, int) else (None, None)


def fresh(slot: Path, poll: int) -> bool:
    try:
        return time.time() - slot.stat().st_mtime < 3 * poll + 30
    except FileNotFoundError:
        return False


def live(slot: Path, poll: int = 60) -> bool:
    """A watcher holds this slot and can still wake its session: it polled lately and its Claude Code process runs."""
    if not fresh(slot, poll):
        return False
    owner = read_slot(slot)[1]
    return owner in ("none", UNKNOWN) or alive(owner)


def armed(state_dir: Path, poll: int = 60) -> int:
    return sum(live(state_dir / f"slot-{i}", poll) for i in range(1, SLOTS + 1))


def reap(state_dir: Path, poll: int = 60) -> list:
    """End the watchers in this session's slots that still poll but whose Claude Code process is gone: they can wake
    nothing, hold a slot, and could claim the next error before a live watcher does. Returns their pids."""
    ended, table = [], None
    for slot in (state_dir / f"slot-{i}" for i in range(1, SLOTS + 1)):
        if not fresh(slot, poll) or live(slot, poll):
            continue
        pid = read_slot(slot)[0]
        if table is None:
            table = processes() or {}
        if pid and pid != os.getpid() and "python" in table.get(pid, (0, ""))[1]:
            try:
                os.kill(pid, 15)   # TerminateProcess on Windows
                ended.append(pid)
            except OSError:
                pass
        slot.unlink(missing_ok=True)
    return ended


# ---------- transcripts ----------
def find_transcript(session):
    hits = glob.glob(str(Path.home() / ".claude" / "projects" / "*" / f"{session}.jsonl"))
    return max(hits, key=os.path.getmtime) if hits else None


def transcript(a):
    return a.transcript or find_transcript(a.session)


def open_limit(path):
    """(error id, reset epoch) of the newest usage-limit error that no normal reply has followed, else None (reads only
    the tail). Records in between don't end the stop, the same rule as events(): on 2026-11-19 a task notification
    written 7 s after bioinfo's limit error hid it from the old rule, which read only the last record."""
    with open(path, "rb") as f:
        f.seek(0, 2)
        f.seek(max(0, f.tell() - 400_000))
        lines = f.read().decode("utf-8", "replace").splitlines()
    for line in reversed(lines):
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("type") != "assistant" or d.get("isSidechain"):
            continue
        hit = reset_of(d)
        if hit or not d.get("isApiErrorMessage"):  # a limit error: still stopped; a normal reply: resumed
            return hit
    return None


def reset_of(d):
    """(error id, reset epoch) when the record is a usage-limit error, else None."""
    if not d or not d.get("isApiErrorMessage"):
        return None
    q = d.get("quotaLimits") or {}
    if q.get("resetsAt"):
        return d.get("uuid"), float(q["resetsAt"])
    if d.get("error") == "rate_limit":  # no reset time recorded: try 30 minutes after the error
        return d.get("uuid"), stamp(d) + 1800
    return None


def stamp(d):
    return datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00")).timestamp()


def events(path, claimed=None):
    """Every usage-limit stop in a transcript and how it ended, oldest first: dicts with error, reset, stopped, resumed
    (epoch of the first normal reply after it, None while still stopped), fired (when a watcher claimed it, else None),
    by (watcher only when that reply came within WAKE_WINDOW of the watcher firing, else outside tool or user) and again (the
    wake hit the limit again)."""
    out, open_ = [], None
    if not path or not os.path.exists(path):
        return out
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if "isApiErrorMessage" not in line and (open_ is None or '"assistant"' not in line):
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("type") != "assistant" or d.get("isSidechain") or not d.get("timestamp"):
                continue
            hit = reset_of(d)
            if hit:
                if open_:
                    open_["again"] = True
                mark = Path(claimed) / str(hit[0]) if claimed else None
                open_ = {"error": hit[0], "reset": hit[1], "stopped": stamp(d), "resumed": None, "again": False,
                         "fired": mark.stat().st_mtime if mark and mark.exists() else None, "by": "outside tool or user"}
                out.append(open_)
            elif open_ and not d.get("isApiErrorMessage"):
                open_["resumed"] = stamp(d)
                if open_["fired"] and -60 <= open_["resumed"] - open_["fired"] <= WAKE_WINDOW:
                    open_["by"] = "watcher"
                open_ = None
    return out


def command():
    return f'python "{Path(__file__).resolve().as_posix()}"'


def main():
    a = p.parse_args()
    if not a.session and not a.transcript:
        sys.exit("no CLAUDE_CODE_SESSION_ID: run this from a Claude Code session")
    state = Path(a.state) / (a.session or "test")
    (state / "claimed").mkdir(parents=True, exist_ok=True)
    if a.status:
        print(f"{armed(state, a.poll)}/{SLOTS}")
        return
    try:  # a watcher is never urgent: below-normal like the workers (gpu.lower_priority)
        import gpu  # noqa: E402  (same folder)
        gpu.lower_priority()
    except Exception:  # noqa: BLE001
        pass
    test_owner = os.environ.get("MARATHON_QUOTA_OWNER")  # tests: stand-in for the Claude Code process
    owner = [int(test_owner), started(test_owner)] if test_owner else owner_of(os.getpid())
    me = json.dumps({"pid": os.getpid(), "owner": "none" if owner is None else owner})
    slots = [state / f"slot-{i}" for i in range(1, SLOTS + 1)]
    slot, reaped, lock = None, [], state / "lock"
    for _ in range(50):  # two watchers started together must not take the same slot
        try:
            lock.mkdir()
            break
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > 10:
                    lock.rmdir()
            except OSError:
                pass
            time.sleep(0.2)
    try:
        reaped = reap(state, a.poll)
        slot = next((s for s in slots if not live(s, a.poll)), None)
        if slot:
            slot.write_text(me, encoding="utf-8")
    finally:
        try:
            lock.rmdir()
        except OSError:
            pass
    if reaped:
        print(f"ended {len(reaped)} orphaned watcher(s) of an earlier Claude Code process: {', '.join(map(str, reaped))}")
    if not slot:
        print(f"quota watch already armed ({SLOTS}/{SLOTS}); nothing started")
        return
    deadline = time.time() + a.max_hours * 3600
    try:
        while time.time() < deadline:
            if isinstance(owner, list) and not alive(owner):
                print("quota watch: the Claude Code process that started this watcher has ended, so it can't wake the "
                      "session; exiting (the lead's next stop asks for new watchers)")
                return
            slot.write_text(me, encoding="utf-8")  # also restores a slot an older watcher removed on its way out
            path = transcript(a)
            hit = open_limit(path) if path else None
            if hit and time.time() >= hit[1] + a.grace:
                try:
                    (state / "claimed" / str(hit[0])).mkdir()  # each error wakes the session once
                except FileExistsError:
                    pass
                else:
                    at = datetime.fromtimestamp(hit[1], timezone.utc).astimezone().strftime("%H:%M")
                    print(f"QUOTA RESET: the usage limit that stopped this session reset at {at}. This wake is the automatic "
                          "resume: don't wait for an answer to anything asked at the pause. Start one replacement watcher "
                          f"(run_in_background): {command()} - then continue the task from where it stopped (a marathon "
                          "lead runs marathon.py claim first).")
                    return
            time.sleep(a.poll)
        print("quota watch expired; start a new one if the session still runs long work")
    finally:
        if read_slot(slot)[0] == os.getpid():
            slot.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
