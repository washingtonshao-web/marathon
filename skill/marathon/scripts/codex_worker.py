#!/usr/bin/env python
"""Run/steer a bounded Codex or Gemini (Antigravity CLI) worker; retain attempt reports and audits/workers.csv usage.
Run requires --class; gate also requires --sha and reviews a detached worktree in read-only mode,
using the configured reviewer platform. Read-only workers return full reports for parent delivery.
Use run -h or steer -h for options; references/codex-workers.md owns the launch/report protocol.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import re
import shutil
import shlex
import signal
import stat
import subprocess
import sys
import threading
import time
import hashlib
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import marathon as m  # noqa: E402

BACKENDS = {"api": ("MARATHON_API_KEY", ""), "subscription": ("", "")}


def backend_key(backend: str) -> str:
    return os.environ.get("MARATHON_API_KEY", "") if backend == "api" and os.environ.get("MARATHON_API_BASE_URL") else ""


def backend_args(backend: str) -> list[str]:
    if backend == "subscription":
        return []
    url = os.environ.get("MARATHON_API_BASE_URL", "")
    from urllib.parse import urlsplit
    parsed = urlsplit(url)
    if parsed.scheme not in ("https", "http") or not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise SystemExit("MARATHON_API_BASE_URL must be an HTTP(S) base URL without credentials, query or fragment")
    provider = '{name="marathon-api",base_url=' + json.dumps(url) + ',wire_api="responses",env_key="MARATHON_API_KEY"}'
    return ["-c", "model_provider=marathon_api", "-c", "model_providers.marathon_api=" + provider]


def provider(backend: str) -> str:
    """Codex's model provider for a backend. A thread cannot be resumed under another provider, so crossing one
    needs a new thread."""
    return "marathon_api" if BACKENDS.get(backend, ("",))[0] else "openai"


def backend_order(d: Path, start: str | None = None) -> list[str]:
    value = m.run_value(m.read_state(d)[0] if (d / "STATE.md").exists() else {}, "codex_backends")
    m.check_run_key("codex_backends", value)
    order = value.split(",")
    if start:
        order = order[order.index(start):] if start in order else list(m.CODEX_BACKENDS)[m.CODEX_BACKENDS.index(start):]
    return order


def next_backend(d: Path, current: str) -> str | None:
    """The first backend after `current` in this run's order that has a key (subscription needs none)."""
    order = backend_order(d)
    later = order[order.index(current) + 1:] if current in order else []
    return next((b for b in later if b == "subscription" or backend_key(b)), None)


LEAN_FEATURES = ("apps", "multi_agent", "goals")
CODEX_TIER = "default"
_FEATURES: dict[str, frozenset] = {}
PROTECTED_SCRATCH = {"reports", "briefs", "gate", "gpu", "bakeoff", "bakeoff-keys", "bakeoff-logs"}
_HELD = threading.local()


@contextmanager
def worker_lifetime(d: Path, wid: str):
    if not re.fullmatch(r"[\w-]+", wid):
        raise SystemExit("--id must be a filename component")
    key = (m.project_key(d), wid.casefold())
    held = getattr(_HELD, "keys", set())
    if key in held:
        yield
        return
    path = d / ".tmp" / "reports" / ("worker-" + hashlib.sha256(wid.casefold().encode()).hexdigest() + ".lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as f:
        if not path.stat().st_size:
            f.write(b"0"); f.flush()
        f.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise SystemExit(f"{wid}: worker ID already active in this run")
        _HELD.keys = held | {key}
        try:
            yield
        finally:
            _HELD.keys = held
            f.seek(0)
            if os.name == "nt":
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)


def worker_command(fn):
    def locked(a):
        d = Path(a.dir).resolve()
        with worker_lifetime(d, a.id):
            if os.name == "nt" and any(r["id"] != a.id and r["id"].casefold() == a.id.casefold() for r in read_workers(d)):
                raise SystemExit("--id must use the existing worker's letter case on Windows")
            a.cleanup_terminal = False
            return fn(a)
    return locked


def clean_worker(d: Path, wid: str, a) -> None:
    if getattr(a, "cls", None) != "gate" and not getattr(a, "keep_scratch", False):
        note = cleanup_scratch(d, wid)
        if note:
            row = next((r for r in read_workers(d) if r.get("id") == wid), {})
            m.upsert_worker(d, wid, {"note": "; ".join(filter(None, [row.get("note"), note]))})

FALLBACK_ERRORS = re.compile(r"usage limit|rate limit|quota|429|401|403|unauthori[sz]ed|not logged in|log ?in again|"
                             r"\bauth(?:entication|orization)?\b|sign.?in|network|timed? out|timeout|crash|stream (?:error|disconnected)|connection|internal server error|5\d\d ",
                             re.I)
# Errors that end a run early through no fault of the work: resume the same thread instead of waiting for the lead.
CAPACITY_ERRORS = re.compile(r"at capacity|overloaded|try a different model|rate.?limit|too many requests|\b429\b|"
                             r"internal server error|server.?error|(?:status|http|code)[ :=]*5\d\d\b|stream (?:error|disconnected)", re.I)
# Errors that mean this backend's money or plan allowance is spent: move the same thread to the next backend.
QUOTA_ERRORS = re.compile(r"usage limit|quota|insufficient[_ ]?(?:balance|credits?|funds)|billing|payment required|\b402\b|"
                          r"credit balance|spend(?:ing)? limit", re.I)
# The backend does not offer this model: a new release reaches the subscription and each relay on different days.
# attempt() then runs the role's previous id once on the same backend (marathon.previous_model, from roles.json).
MODEL_UNAVAILABLE = re.compile(r"model\b[^\n]{0,300}?(?:is not supported|does not exist)|is not available for this group|"
                               r"not supported by any configured account|model_not_found", re.I)
AUTO_RESUMES = 2
RESUME_MESSAGE = ("The previous attempt stopped on a model capacity, quota or server error, not on your work. Continue the task "
                  "from where it stopped: check what is already in the tree, do not redo finished steps.")
NEW_THREAD_NOTE = ("Note from the marathon lead: a previous attempt at this task stopped on {why} on the {old} backend, not on "
                   "your work, and its thread cannot move to this backend. Partial work may be in the tree and in .tmp/{wid}/; "
                   "check it and continue, do not redo finished steps.\n\n")


def new_thread_prompt(why: str, old: str, wid: str, brief: str) -> str:
    return NEW_THREAD_NOTE.format(why=why, old=old, wid=wid) + brief if brief else ""
FOOTER = """

---
Worker rules (from the marathon lead):
- The project folder is {project}. Work there: it overrides any rule in AGENTS.md or GEMINI.md about where workspaces or repos
  live, so do not create or use another folder. Relative paths in this brief are relative to it.
- Read docs/WORKER-RULES.md first if the project has one; it wins over anything here except this footer.
- Do not start an independent review of your own work (no Claude or sub-agent
  reviewers): the marathon gate reviews it. Run the brief's tests and checks instead.
- Keep your context small: find text with rg and read files by line range, not whole files over ~200 lines; send long
  command output to a file and read only the part you need.
- Web: a few queries or pages per call; save long source text to files (curl or a script) and keep only what you cite.
- Heavy commands (renders, speech recognition, big batches): estimate count x time each before a batch of similar
  commands, run one heavy job at a time, and never start a second copy of a running one.
{report_rules}
- {permissions}, and do not change files outside the ones the brief gives you.
"""


GEMINI_RULES = """- Gemini worker habits:
  - Final reply: its first line is the status word alone, with nothing before it. Send no progress messages on the
    way and do not narrate what you are about to do: everything you say before the status word is cut off.
  - Skills: when the brief names a skill, read this agent's own copy, {skills}/<name>/SKILL.md; a path under
    .claude/skills or .codex/skills in a brief means the same skill.
  - Search before you open: find the place with grep_search, then read only that range. Do not read a file or an
    image a second time unless it changed; take what you need from the first read.
{output}  - Run independent tool calls together in one step.
  - Do not restate the brief or these rules in messages or reports.
"""


ASKING_RULE = ("- Ask the lead only when two requirements in the brief or the project files conflict, or a choice they leave "
               "open would waste much of the work if it went the wrong way. Finish the parts the answer does not affect "
               "first, then end with the status word ASKING: up to three numbered questions, each with its options and "
               "the one you recommend, and a line on what is already done. The lead answers in this same thread and you "
               "continue from there. Anything smaller: decide, write the assumption in the report and finish.\n")


def footer(d: Path, rd: Path, wid: str, cls: str, read_only: bool = False, agent: str = "codex") -> str:
    if cls == "gate" or read_only:
        report = ("- Return the full report in your final message, without a length cap, starting with DONE, PARTIAL or "
                  "FAILED" + ("" if cls == "gate" else " (or ASKING, below)") + "; the parent saves it. Do not edit project files.")
        if cls == "gate":
            report += (f" Review this folder only: {rd}. You may run read-only checks. Do not write files.\n"
                       "- Return the complete review. End with exactly the REVIEWER, ARTIFACT, SCORES, VERDICT and USE lines from gate.md:\n"
                       "REVIEWER: <model>\nARTIFACT: <commit reviewed>\n"
                       "SCORES: <rubric-key>=<0-10|n/a>, ...\nVERDICT: PASS|FAIL critical=<integer> major=<integer>\nUSE: yes|no")
        else:
            report += " This worker is read-only: do not write files."
    else:
        words = m.run_value(m.read_state(d)[0], "summary_words") or 300
        report = (f"- Write the full report (DONE / PARTIAL per item, files changed, measured numbers, open issues, "
                  f"exact patches for files you do not own) to .tmp/reports/{wid}.full.md.\n"
                  f"- Your final message is at most {words} words and starts with one status word: DONE, PARTIAL, FAILED or ASKING.")
        report += (f"\n- Keep scratch files under .tmp/{wid}/; do not delete it yourself "
                   "(the harness removes it after DONE/FAILED). Keep cited evidence in audits/ or .tmp/reports/. Do not report cleanup as unfinished work.")
    if cls != "gate":
        report += "\n" + ASKING_RULE.rstrip("\n")
    permissions = ("Do only the deploy / publish / live operations the brief explicitly authorises (named target and "
                   "operation); never commit or push" if cls == "ops" else "Do not commit, push, publish or deploy")
    if agent == "agy":
        output = "" if cls == "gate" or read_only else (
            f"  - Send command output over 40 lines to a file under .tmp/{wid}/ and read only the part you need.\n")
        report = GEMINI_RULES.format(skills=(Path.home() / ".gemini" / "config" / "skills").as_posix(), output=output) + report
    return FOOTER.format(project=rd, report_rules=report, permissions=permissions)


def output_path(d: Path, value: str | None) -> Path | None:
    if not value:
        return None
    p = Path(value)
    if p.is_absolute() or p.drive or not (d / p).resolve().is_relative_to(d):
        raise SystemExit("--out must be a path relative to the project and inside it")
    target = (d / p).resolve()
    if target.is_dir():
        raise SystemExit("--out must name a file, not an existing directory")
    if target == d / "audits" / "workers.csv" or target.is_relative_to(d / ".tmp" / "reports"):
        raise SystemExit("--out must not overwrite the worker ledger or attempt reports")
    return target


def codex_probe(args, timeout):
    try:
        result = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                timeout=timeout, stdin=subprocess.DEVNULL,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return result.stdout.strip() if result.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def codex_version(exe):
    output = codex_probe([str(exe), "--version"], 10)
    match = re.search(r"^codex(?:-cli)?\s+(\d+\.\d+\.\d+(?:-[\w.-]+)?)(?:\+[\w.-]+)?\s*$", output, re.M)
    return match[1] if match else ""


def codex_version_key(version):
    if not version:
        return ()
    core, sep, prerelease = version.partition("-")
    parts = tuple((0, int(part)) if part.isdigit() else (1, part) for part in prerelease.split(".")) if sep else ()
    return tuple(map(int, core.split("."))), not sep, parts


def store_codex_exes():
    # WindowsApps cannot be listed. Appx returns the registered package's install location.
    locations = codex_probe(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                            "(Get-AppxPackage OpenAI.Codex).InstallLocation"], 20)
    paths = (Path(location.strip()) / "app" / "resources" / "codex.exe" for location in locations.splitlines() if location.strip())
    return [path for path in paths if path.is_file()]


def exe_mtime(exe):
    try:
        return exe.stat().st_mtime
    except OSError:
        return 0


def path_codex(found=None):
    found = found or shutil.which("codex")
    if not found:
        return None
    shim = Path(found)
    if os.name != "nt" or shim.suffix.lower() not in (".cmd", ".bat"):
        return shim
    scope = shim.parent / "node_modules" / "@openai"
    package = scope / "codex"
    if not (package / "bin" / "codex.js").is_file():
        try:
            with shim.open(encoding="utf-8", errors="replace") as file:
                if re.search(r"openai[\\/]+codex[\\/]+bin", file.read(4096), re.I):
                    return None  # The wrapper points back to desktop bins, already examined by version.
        except OSError:
            pass
        return shim
    # Follow npm's native package even when the optional dependency was hoisted.
    node = shim.with_name("node.exe")
    arch = codex_probe([str(node) if node.is_file() else "node", "-p", "process.arch"], 5)
    triple = {"x64": "x86_64-pc-windows-msvc", "arm64": "aarch64-pc-windows-msvc"}.get(arch)
    if not triple:
        return shim
    platform_package = f"codex-win32-{arch}"
    roots = (package / "node_modules" / "@openai" / platform_package, scope / platform_package, package)
    for root in roots:
        exe = root / "vendor" / triple / "bin" / "codex.exe"
        if exe.is_file():
            return exe
    return shim


def path_codex_exes():
    if os.name == "nt":
        # A custom wrapper can shadow an npm installation farther down PATH.
        paths = codex_probe(["where.exe", "$PATH:codex"], 5).splitlines()
        launchers = [path_codex(line.strip()) for line in paths
                     if Path(line.strip()).suffix.lower() in (".exe", ".com", ".cmd", ".bat")]
        if launchers:
            return [path for path in launchers if path]
    on_path = path_codex()
    return [on_path] if on_path else []


def find_codex():
    """Pick the highest CLI version across installations, using file age only for ties."""
    exes = []
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA")
        if local:
            exes.extend(path for path in Path(local).glob("OpenAI/Codex/bin/*/codex.exe") if path.is_file())
        exes.extend(store_codex_exes())
    elif sys.platform == "darwin":
        roots = (Path("/Applications/Codex.app/Contents/Resources"), Path.home() / "Applications/Codex.app/Contents/Resources")
        exes.extend(path for root in roots for path in root.glob("**/codex") if path.is_file() and os.access(path, os.X_OK))
    exes.extend(path_codex_exes())
    candidates = list(dict.fromkeys(exes))
    if len(candidates) < 2:
        return str(candidates[0]) if candidates else None
    return str(max(candidates, key=lambda path: (codex_version_key(codex_version(path)), exe_mtime(path))))


def codex_exe() -> str:
    return os.environ.get("CODEX_WORKER_EXE") or find_codex() or "codex"


def real_path(p: Path) -> Path:
    """Resolve Windows substituted drives for sandbox access."""
    if os.name != "nt":
        return p
    drive = p.drive.upper()
    if not drive:
        return p
    try:
        out = subprocess.run(["subst"], capture_output=True, text=True, timeout=10, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, creationflags=m.NO_WINDOW).stdout
    except (OSError, subprocess.TimeoutExpired):
        return p
    for line in out.splitlines():
        mm = re.match(r"^([A-Z]:)\\: => (.+)$", line.strip())
        if mm and mm.group(1) == drive:
            return Path(mm.group(2).rstrip("\\") + "\\" + str(p)[3:])
    return p


def parse_events(path: Path) -> dict:
    out = {"thread": "", "input": 0, "cached": 0, "output": 0, "errors": [], "turns": 0, "tools": 0, "completed": False}
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return out
    for line in lines:
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        t = ev.get("type", "")
        if t in ("thread.started", "turn.started", "turn.completed") and ev.get("model"):
            out["reported_model"] = ev["model"]
        if t.startswith("turn."):
            out["turns"] += 1
        if t == "turn.completed":
            out["completed"] = True
        if t.startswith("item.") and ev.get("item", {}).get("type") in (
                "command_execution", "file_change", "mcp_tool_call", "web_search", "tool_call", "image_generation"):
            out["tools"] += 1
        if t == "thread.started":
            out["thread"] = ev.get("thread_id", "")
        elif t == "turn.completed" and isinstance(ev.get("usage"), dict):
            u = ev["usage"]
            out["input"] += int(u.get("input_tokens") or 0)
            out["cached"] += int(u.get("cached_input_tokens") or 0)
            out["output"] += int(u.get("output_tokens") or 0) + int(u.get("reasoning_output_tokens") or 0)
        elif t in ("error", "turn.failed"):
            msg = ev.get("message") or (ev.get("error") or {}).get("message") or json.dumps(ev)[:300]
            out["errors"].append(str(msg))
    return out


def rollout_usage(thread: str) -> dict | None:
    """Cumulative usage of a Codex thread from its session log; used when a run ends without turn.completed."""
    if not re.fullmatch(r"[\w-]+", thread or ""):
        return None
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    files = sorted(home.glob(f"sessions/*/*/*/rollout-*-{thread}.jsonl"))
    if not files:
        return None
    total = None
    try:
        for line in files[-1].read_text(encoding="utf-8", errors="replace").splitlines():
            if '"token_count"' in line:
                try:
                    total = (json.loads(line).get("payload", {}).get("info") or {}).get("total_token_usage") or total
                except ValueError:
                    continue
    except OSError:
        return None
    if not total:
        return None
    return {"input": int(total.get("input_tokens") or 0), "cached": int(total.get("cached_input_tokens") or 0),
            "output": int(total.get("output_tokens") or 0) + int(total.get("reasoning_output_tokens") or 0)}


def kill_tree(p, err=None) -> None:
    try:
        if os.name == "nt":
            r = subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, timeout=30, stdin=subprocess.DEVNULL, creationflags=m.NO_WINDOW)
            if r.returncode and err:
                err.write(f"taskkill exit {r.returncode}: {r.stderr.decode('utf-8', 'replace')[-500:]}\n")
        elif hasattr(os, "killpg"):
            os.killpg(p.pid, signal.SIGKILL)
        else:
            p.kill()
    except (OSError, subprocess.TimeoutExpired) as e:
        if err:
            err.write(f"process tree cleanup: {e}\n")
    finally:
        if p.poll() is None:
            try:
                p.kill()
            except ProcessLookupError:
                pass
        p.wait()


def run_codex(cmd: list[str], cwd: Path, prompt: str, events: Path, err: Path, minutes: float, env: dict | None = None, summary: Path | None = None) -> tuple[int | None, float]:
    t0 = time.monotonic()
    p, writer, code, errors, exit_by = None, None, -1, [], None
    with events.open("w", encoding="utf-8") as fo, err.open("w", encoding="utf-8") as fe:
        try:
            p = subprocess.Popen(cmd, cwd=str(cwd), stdin=subprocess.PIPE, stdout=fo, stderr=fe, text=True,
                                 encoding="utf-8", env=env, start_new_session=os.name != "nt", creationflags=m.NO_WINDOW)

            def send() -> None:
                try:
                    p.stdin.write(prompt)
                    p.stdin.close()
                except OSError as e:
                    errors.append(e)

            writer = threading.Thread(target=send, daemon=True)
            writer.start()
            deadline = t0 + minutes * 60
            while True:
                if errors:
                    raise errors[0]
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(cmd, minutes * 60)
                try:
                    code = p.wait(timeout=min(0.2, remaining))
                    break
                except subprocess.TimeoutExpired:
                    pass
                # Codex can stay alive after its final turn, waiting on commands the model left running.
                if not exit_by and summary and summary.stat().st_size and parse_events(events)["completed"]:
                    exit_by = time.monotonic() + float(os.environ.get("CODEX_WORKER_EXIT_GRACE", "60"))
                if exit_by and time.monotonic() >= exit_by:
                    fe.write("Codex did not exit after its completed turn; stopped it\n")
                    kill_tree(p, fe)
                    code = 0
                    break
            writer.join(timeout=max(0, deadline - time.monotonic()))
            if writer.is_alive():
                raise subprocess.TimeoutExpired(cmd, minutes * 60)
            if errors:
                raise errors[0]
        except subprocess.TimeoutExpired:
            code = None
            fe.write("attempt timed out\n")
        except OSError as e:   # includes BrokenPipeError while sending the prompt
            code = -1
            fe.write(f"{type(e).__name__}: {e} ({cmd[0]})\n")
        finally:
            if p is not None:
                if code in (None, -1) or p.poll() is None:
                    kill_tree(p, fe)
                else:
                    p.wait()
                if writer:
                    writer.join(timeout=5)
                if (not writer or not writer.is_alive()) and p.stdin and not p.stdin.closed:
                    try:
                        p.stdin.close()
                    except OSError:
                        pass
    return code, (time.monotonic() - t0) / 60


def read_workers(d: Path) -> list[dict]:
    p = d / "audits" / "workers.csv"
    if not p.exists():
        return []
    with p.open(encoding="utf-8-sig", newline="") as f:
        return [dict(r, backend=r.get("backend") or "") for r in csv.DictReader(f)]


def cleanup_scratch(d: Path, wid: str) -> str:
    root, target = d / ".tmp", d / ".tmp" / wid
    reason = "path changed during cleanup"

    def reparse(p: Path) -> bool:
        s = p.lstat()
        return stat.S_ISLNK(s.st_mode) or bool(getattr(s, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)

    def writable(func, path, exc) -> None:
        p = Path(path)
        if reparse(p):
            raise exc
        p.chmod(p.stat().st_mode | stat.S_IWRITE)
        func(path)

    def walk_error(exc) -> None:
        raise exc

    for n in range(4):
        try:
            if target == root or target.parent != root or target.name.casefold() in PROTECTED_SCRATCH:
                return f"scratch cleanup refused (protected/outside path): {target}"
            if reparse(root) or reparse(target):
                return f"scratch cleanup refused (symlink/junction/reparse point): {target}"
            base, resolved = root.resolve(), target.resolve()
            if resolved == base or not resolved.is_relative_to(base) or resolved.parent != base \
                    or resolved.name.casefold() in PROTECTED_SCRATCH:
                return f"scratch cleanup refused (protected/outside path): {target}"
            # Refuse nested redirectors too, including those on paths retried after a sharing violation.
            for parent, dirs, files in os.walk(target, onerror=walk_error):
                if any(reparse(Path(parent) / name) for name in dirs + files):
                    return f"scratch cleanup refused (nested symlink/junction/reparse point): {target}"
            if sys.version_info >= (3, 12):
                shutil.rmtree(resolved, onexc=writable)
            else:  # 3.10 and 3.11: onerror passes (func, path, exc_info)
                shutil.rmtree(resolved, onerror=lambda f, p, e: writable(f, p, e[1]))
            return ""
        except FileNotFoundError:
            if not os.path.lexists(target):
                return ""
        except (OSError, ValueError, RuntimeError) as e:
            reason = f"{type(e).__name__}: {e}"
        if n < 3:
            time.sleep(0.2 * (n + 1))
    return f"scratch cleanup leftover: {target} ({reason})"


def git(d: Path, *args: str) -> str:
    # worktree add checks out the whole tree: a multi-GB repo on a loaded PC can take minutes (2026-11-29)
    return subprocess.run(["git", *args], cwd=d, check=True, capture_output=True, text=True, timeout=600 if args[:1] == ("worktree",) else 60, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, creationflags=m.NO_WINDOW).stdout.strip()


def remove_snapshot(d: Path, rd: Path) -> None:
    """Best effort: whatever is locked stays for the next gate to retry."""
    try:
        git(d, "worktree", "remove", "--force", str(rd))
    except (OSError, subprocess.SubprocessError):
        pass
    shutil.rmtree(rd, ignore_errors=True)   # half-removed folders; junctions are unlinked, not followed


def snapshot(d: Path, sha: str) -> Path:
    with m.file_lock(d / ".tmp" / "gate-setup.lock", timeout=610, stale=1200, label="gate snapshot"):
        return _snapshot(d, sha)


def _snapshot(d: Path, sha: str) -> Path:
    rd = real_path(d / ".tmp" / "gate" / sha[:7])
    running = [s[4:] for r in read_workers(d) if r.get("class") == "gate" and r.get("status") == "running"
               for s in r.get("note", "").split("; ") if s.startswith("sha=")]
    # Reviewers may outlive Astra, so snapshots go only when the next round starts. A half-removed rd stays if another row uses it.
    if not (rd / ".git").is_file() and rd.parent.is_dir():
        for old in rd.parent.iterdir():
            if old.is_dir() and re.fullmatch(r"[0-9a-f]{7}", old.name) and (
                    old.name not in {s[:7] for s in running} or old.name == rd.name and running.count(sha) < 2):
                remove_snapshot(d, old)
    if not rd.exists():
        rd.parent.mkdir(parents=True, exist_ok=True)
        git(d, "worktree", "add", "--force", "--detach", str(rd), sha)
    if not (rd / ".git").is_file() or git(rd, "rev-parse", "HEAD") != sha:
        raise SystemExit(f"gate snapshot does not match {sha}: {rd}")
    (rd / ".scratch").mkdir(exist_ok=True)
    return rd


def finalize(d: Path, a, status: str) -> None:
    if status in ("done", "failed") and getattr(a, "cleanup_terminal", False):
        clean_worker(d, a.id, a)
    m.upsert_worker(d, a.id, {"status": status, "ended": time.strftime("%Y-%m-%dT%H:%M")})


STATUS_ALONE = re.compile(r"(?m)^[ \t]*(?:[-+*>#]+[ \t]+|\d+[.)][ \t]+)?[*_`]*(DONE|PARTIAL|FAILED|ASKING)[*_`]*[ \t]*[.:!]?[ \t]*\r?$")
STATUS_START = re.compile(r"(?m)^[ \t]*(?:[-+*>#]+[ \t]+|\d+[.)][ \t]+)?[*_`]*(DONE|PARTIAL|FAILED|ASKING)\b")


def status_split(text: str) -> tuple[str, str]:
    """(status word, the report from its status line on). A report that opens with the word is taken whole. Otherwise
    a worker narrated before reporting (progress sentences, then DONE on its own line): the status is the last line
    holding only the word, else the last line that starts with it (capitals only, so prose like "Failed to" is not
    one), and the report starts there. No such line: ("", text)."""
    # Any case for the three result words ("Done: x"); ASKING only in capitals, so prose like "Asking the user..." is not one.
    mm = re.match(r"[\s*#_`>]*((?i:DONE|PARTIAL|FAILED)|ASKING)\b", text)
    if mm:
        return mm.group(1).lower(), text
    found = list(STATUS_ALONE.finditer(text)) or list(STATUS_START.finditer(text))
    if not found:
        return "", text
    return found[-1].group(1).lower(), text[found[-1].start():].lstrip()


def status_word(summary: Path) -> str:
    try:
        return status_split(summary.read_text(encoding="utf-8", errors="replace"))[0]
    except OSError:
        return ""


def deliver(summary: Path, target: Path) -> None:
    """Copy a report from its status line on; the attempt file keeps the worker's whole final message."""
    text = summary.read_text(encoding="utf-8", errors="replace")
    report = status_split(text)[1]
    if report == text:
        shutil.copyfile(summary, target)
    else:
        target.write_text(report, encoding="utf-8")


def save_gate(d, rd, a, model, effort, ev, summary, target):
    """The parent writes the report, never the read-only reviewer. Preserve the raw response separately."""
    text = status_split(summary.read_text(encoding="utf-8", errors="replace"))[1]
    role = next((k for k, x in m.MODEL_ALIASES.items() if x[1] == model), m.model_role(model))
    reviewer = getattr(a, "reviewer", "")
    if ev.get("reported_model") and ev["reported_model"] != model:
        raise OSError(f"Reviewer model mismatch: requested {model}, received {ev['reported_model']}")
    if ev.get("reported_effort") and ev["reported_effort"] != effort:
        raise OSError(f"Reviewer effort mismatch: requested {effort}, received {ev['reported_effort']}")
    if reviewer:
        if reviewer.rsplit("-", 1)[0] != role:
            raise OSError(f"Cannot label {model} as {reviewer}")
        artifacts = re.findall(r"(?im)^ARTIFACT:[ \t]*(\S+)[ \t]*$", text)
        if len(artifacts) != 1 or len(artifacts[0]) < 7 or not a.sha.startswith(artifacts[0].lower()):
            raise OSError("Review must state the pinned commit on its ARTIFACT line")
        if git(rd, "rev-parse", "HEAD") != a.sha or git(rd, "status", "--porcelain"):
            raise OSError("Review snapshot changed during review")
        if not ev.get("thread"):
            raise OSError("Cannot confirm a fresh review without a conversation ID")
        with m.file_lock(d / ".tmp" / "gate-review.lock", label="reviewer identity"):
            if any(r.get("thread") == ev["thread"] and r.get("id") != a.id for r in read_workers(d)):
                raise OSError("The reviewer must use a fresh conversation")
            m.upsert_worker(d, a.id, {"thread": ev["thread"]})
    label = "REVIEWER: " + (reviewer or (f"{role}-{effort}" if effort else role))
    text, n = re.subn(r"(?im)^[ \t]*REVIEWER:.*$", label, text)
    if not n:
        text, n = re.subn(r"(?im)^([ \t]*ARTIFACT:)", label + r"\n\1", text, count=1)
        if not n:
            text = text.rstrip("\n") + "\n" + label + "\n"
    m.atomic_write(target, text)


def codex_mcp_config() -> dict:
    try:
        import tomllib
    except ImportError:  # Python 3.10: identify standard [mcp_servers.name] headers only.
        tomllib = None
    config = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "config.toml"
    if tomllib is None:
        try:
            text = config.read_text(encoding="utf-8-sig")
        except OSError:
            return {}
        return dict.fromkeys(re.findall(r'(?m)^\s*\[mcp_servers\.([\w-]+)\]', text), {})
    try:
        with config.open("rb") as f:
            servers = tomllib.load(f).get("mcp_servers", {})
    except (OSError, tomllib.TOMLDecodeError):
        servers = {}
    return {name: cfg for name, cfg in servers.items() if isinstance(cfg, dict)}


def disabled_mcp_servers(keep=None) -> list[str]:
    """MCP servers to switch off for one launch. keep=None keeps all of them; a list disables
    every configured server it does not name. Only servers in the active config.toml are returned: an override for a
    server that is not there makes Codex refuse to start (invalid transport)."""
    return [name for name in codex_mcp_config() if keep is not None and name not in keep]


def codex_mcp(value: str | None, strict: bool = True) -> list[str] | None:
    """--mcp (or MARATHON_CODEX_MCP) for a Codex launch: [] = no MCP servers (the default), names = keep those, None =
    all of them. strict=False drops names Codex does not have (the same flag names a Gemini worker's servers)."""
    value = (value if value is not None else os.environ.get("MARATHON_CODEX_MCP", "")).strip()
    if value.lower() in ("", "off", "none"):
        return []
    if value.lower() in ("all", "on"):
        return None
    names = sorted({n.strip() for n in value.split(",") if n.strip()})
    known = codex_mcp_config()
    if strict and (unknown := [n for n in names if n not in known]):
        raise SystemExit(f"--mcp: no MCP server named {', '.join(unknown)} in Codex's config.toml "
                         f"(configured: {', '.join(sorted(known)) or 'none'})")
    return [n for n in names if n in known]


def codex_features(exe: str) -> frozenset:
    """Feature names this Codex build knows. --disable with a name it does not know stops the launch, and the PCs do
    not all run the same build; a probe that fails gives no names, so nothing is disabled."""
    if exe not in _FEATURES:
        _FEATURES[exe] = frozenset(line.split()[0] for line in codex_probe([exe, "features", "list"], 20).splitlines() if line.split())
    return _FEATURES[exe]


def tier_args() -> list[str]:
    """The speed tier flag of a sub-call (CODEX_TIER; MARATHON_CODEX_TIER overrides, `inherit` passes none)."""
    tier = os.environ.get("MARATHON_CODEX_TIER", CODEX_TIER).strip()
    return [] if tier.lower() in ("", "inherit") else ["-c", f"service_tier={tier}"]


def lean_args(mcp=(), exe: str = "") -> list[str]:
    """Flags every sub-call uses: the Standard speed tier, and nothing it never uses (LEAN_FEATURES, and the MCP
    servers `mcp` does not name; mcp=None keeps them all)."""
    features = codex_features(exe or codex_exe())
    key = lambda name: name if re.fullmatch(r"[A-Za-z0-9_-]+", name) else json.dumps(name)   # noqa: E731
    return [*tier_args(),
            *[arg for f in LEAN_FEATURES if f in features for arg in ("--disable", f)],
            *[arg for server in disabled_mcp_servers(mcp) for arg in ("-c", f"mcp_servers.{key(server)}.enabled=false")]]


def base_cmd(model: str, effort: str, read_only: bool, summary: Path, mcp=(), exe: str = "") -> list[str]:
    return ["-m", model, "-c", f"model_reasoning_effort={effort or 'high'}",
            "-c", f'sandbox_mode="{"read-only" if read_only else "workspace-write"}"',
            "--skip-git-repo-check", "--json", "-o", str(summary), *lean_args(mcp, exe)]


# ---- Gemini workers: Gemini 4 Neon through the Antigravity CLI (agy) on this computer ----
# One account: this computer's own agy sign-in.
AGY_ACCOUNTS = ("agy-local",)
AGY_TOKEN = "jetski-standalone-oauth-token"   # where agy on Windows keeps its sign-in, under ~/.gemini
AGY_SHADOW = Path.home() / ".agy-profiles"
AGY_SKIP_HOME = {".gemini", ".agy-profiles"}
AGY_QUOTA = re.compile(r"exhausted|quota|usage limit|rate.?limit|resource.?exhausted|\b429\b|insufficient", re.I)
AGY_READ_ONLY = json.dumps({"permissions": {"deny": ["write_file(*)", "replace_file_content(*)", "multi_replace_file_content(*)", "run_command(*)", "send_command_input(*)"]}})
# Google rejects a whole request when one declared tool has a schema it does not accept (an array without `items`):
# every attempt then dies before any tool runs, on any account. Seen 2026-12-11 from one MCP server.
AGY_SCHEMA = re.compile(r"function_declarations\[\d+\]\.parameters\.properties\[([^\]]+)\]")


def agy_exe() -> str:
    if os.environ.get("AGY_WORKER_EXE"):   # tests
        return os.environ["AGY_WORKER_EXE"]
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "agy" / "bin" / "agy.exe"
    return shutil.which("agy") or (str(local) if local.exists() else "agy")


def agy_accounts() -> list[str]:
    """MARATHON_AGY_ACCOUNTS (comma list) changes the order for one launch."""
    names = [n.strip() for n in os.environ.get("MARATHON_AGY_ACCOUNTS", ",".join(AGY_ACCOUNTS)).split(",") if n.strip()]
    return [n for n in names if n in AGY_ACCOUNTS] or list(AGY_ACCOUNTS)


def agy_home(account: str) -> Path:
    if account != "agy-local":
        raise SystemExit("Gemini workers use only the current local sign-in")
    return Path.home()


def agy_token(account: str) -> Path:
    return agy_home(account) / ".gemini" / AGY_TOKEN


def _agy_link(src: Path, dst: Path) -> None:
    """A directory becomes a junction, a file a hard link (no symlink privilege needed); a stale hard link is renewed."""
    try:
        if src.is_dir():
            if not os.path.lexists(dst):
                if os.name == "nt":
                    subprocess.run(["cmd", "/c", "mklink", "/J", str(dst), str(src)], capture_output=True, timeout=30,
                                   stdin=subprocess.DEVNULL, creationflags=m.NO_WINDOW)
                else:
                    os.symlink(src, dst, target_is_directory=True)
        elif src.is_file():
            if os.path.lexists(dst) and not dst.samefile(src):
                dst.unlink()
            if not os.path.lexists(dst):
                os.link(src, dst)
    except (OSError, subprocess.SubprocessError):
        pass   # one missing link (a locked file, another volume) does not stop the worker


def agy_mcp_config() -> dict:
    """The user's MCP servers for agy (~/.gemini/config/mcp_config.json), {} when there are none."""
    try:
        servers = json.loads((Path.home() / ".gemini" / "config" / "mcp_config.json").read_text(encoding="utf-8-sig")).get("mcpServers")
    except (OSError, ValueError, AttributeError):
        return {}
    return servers if isinstance(servers, dict) else {}


def agy_mcp(value: str | None) -> list[str] | None:
    """--mcp (or MARATHON_AGY_MCP) as a list: [] = no MCP servers (the default), names = keep those, None = all
    of them, in the account's own home as before this switch existed. An unknown name stops the launch."""
    value = (value if value is not None else os.environ.get("MARATHON_AGY_MCP", "")).strip()
    if value.lower() in ("", "off", "none"):
        return []
    if value.lower() in ("all", "on"):
        return None
    names = sorted({n.strip() for n in value.split(",") if n.strip()})
    known = agy_mcp_config()
    if unknown := [n for n in names if n not in known or not re.fullmatch(r"[\w.-]+", n)]:
        raise SystemExit(f"--mcp: no MCP server named {', '.join(unknown)} in ~/.gemini/config/mcp_config.json "
                         f"(configured: {', '.join(sorted(known)) or 'none'})")
    return names


def agy_skill_dirs() -> list[Path]:
    """Where agy finds the skills it lists in every request."""
    return [Path.home() / ".gemini" / "config" / "skills", Path.home() / ".agents" / "skills"]


def agy_skills(value: str | None, brief: str = "") -> list[str] | None:
    """--skills (or MARATHON_AGY_SKILLS) for a Gemini worker: None = every skill (`all`), [] = `none`, names = those.
    Default to skills named in the brief to keep the prompt small."""
    value = (value if value is not None else os.environ.get("MARATHON_AGY_SKILLS", "")).strip()
    known = sorted({p.name for d in agy_skill_dirs() if d.is_dir() for p in d.iterdir() if p.is_dir()})
    if value.lower() in ("all", "on"):
        return None
    if value.lower() in ("none", "off"):
        return []
    if value.lower() in ("", "brief"):
        return [n for n in known if re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", brief)]
    names = sorted({n.strip() for n in value.split(",") if n.strip()})
    if unknown := [n for n in names if n not in known]:
        raise SystemExit(f"--skills: no skill named {', '.join(unknown)} in {agy_skill_dirs()[0]}")
    return names


def agy_mcp_label(mcp: list[str] | None) -> str:
    return "all" if mcp is None else ",".join(mcp) or "off"


def agy_view(account: str, mcp: list[str], skills: list[str] | None = None, rules: bool = True) -> Path:
    """agy has no per-session switch for MCP servers: it loads every server in ~/.gemini/config/mcp_config.json, and
    each launch starts them and signs in to the remote ones. A view is a home folder that differs from the account's
    own only in that file (the kept servers, or none): everything else links back, so the sign-in, conversations,
    rules and skills are the account's. One view per account and server set, so parallel workers never rewrite it.
    The same goes for the skills list and the rules file, which agy sends with every request and has no switch for:
    skills = names keeps only those skill folders (None: all of them), rules=False leaves GEMINI.md out."""
    state = agy_home(account)
    real = Path.home()
    view = AGY_SHADOW / (account.removeprefix("agy-") + "-mcp-" + (hashlib.sha256(json.dumps(mcp).encode()).hexdigest()[:12] if mcp else "off")
                         + ("" if skills is None else "-sk-" + (hashlib.sha1("+".join(skills).encode()).hexdigest()[:8] if skills else "none"))
                         + ("" if rules else "-bare"))
    cfg = view / ".gemini" / "config"
    if not (state / ".gemini").is_dir():
        raise OSError(f"{account} has no agy home at {state / '.gemini'}")
    cfg.mkdir(parents=True, exist_ok=True)
    for name in ("antigravity-cli", "antigravity"):   # agy's state must exist in the account's home, never in the view
        (state / ".gemini" / name).mkdir(exist_ok=True)
    def pick(folder: Path, into: Path) -> None:   # a skills folder holding only the named skills
        into.mkdir(parents=True, exist_ok=True)
        for name in skills or []:
            if (folder / name).is_dir():
                _agy_link(folder / name, into / name)

    for src in real.iterdir():
        if src.name == ".agents" and skills is not None and src.is_dir():   # agy lists ~/.agents/skills too
            (view / ".agents").mkdir(exist_ok=True)
            for sub in src.iterdir():
                if sub.name != "skills":
                    _agy_link(sub, view / ".agents" / sub.name)
            pick(src / "skills", view / ".agents" / "skills")
        elif src.name not in AGY_SKIP_HOME and not src.name.lower().startswith("ntuser"):
            _agy_link(src, view / src.name)
    for src in (state / ".gemini").iterdir():
        if src.name != "config" and (rules or src.name != "GEMINI.md"):
            _agy_link(src, view / ".gemini" / src.name)
    if (real / ".gemini" / "config").is_dir():
        for src in (real / ".gemini" / "config").iterdir():
            if src.name == "skills" and skills is not None:
                pick(src, cfg / "skills")
            elif src.name != "mcp_config.json":
                _agy_link(src, cfg / src.name)
    if not (view / ".gemini" / "antigravity-cli").is_dir():
        raise OSError(f"could not link agy's state into {view}")
    servers = agy_mcp_config()
    text = json.dumps({"mcpServers": {n: servers[n] for n in mcp if n in servers}}, indent=2, ensure_ascii=False)
    target = cfg / "mcp_config.json"
    try:
        same = target.read_text(encoding="utf-8") == text
    except OSError:
        same = False
    if not same:
        tmp = cfg / f"mcp_config.{os.getpid()}.tmp"
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, target)
    return view


def agy_env(account: str, mcp: list[str] | None = None, skills: list[str] | None = None, rules: bool = True) -> dict:
    """Keep only requested tools in this process. Leave interactive settings untouched."""
    env = dict(os.environ, AGY_CLI_DISABLE_AUTO_UPDATE="true")
    env.pop("MARATHON_API_KEY", None)
    env.pop("MARATHON_API_BASE_URL", None)
    home = agy_home(account) if mcp is None and skills is None and rules else agy_view(
        account, sorted(agy_mcp_config()) if mcp is None else mcp, skills, rules)
    if home != Path.home():
        env["USERPROFILE"] = env["HOME"] = str(home)
    return env


def agy_login_status() -> str:
    """This PC's own sign-in as agy reports it: newer agy builds keep the sign-in outside ~/.gemini, so a missing
    token file does not mean signed out. Returns the account (or "signed in"), "" when signed out or agy is missing."""
    try:
        r = subprocess.run([agy_exe(), "login", "--status"], env=agy_env("agy-local"), capture_output=True, text=True, timeout=30,
                           stdin=subprocess.DEVNULL, creationflags=m.NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return ""
    if r.returncode != 0:
        return ""
    mm = re.search(r"[\w.+-]+@[\w.-]+", r.stdout or "")
    return mm.group(0) if mm else "signed in"


def agy_account_email(account: str) -> str:
    try:
        return json.loads(agy_token(account).read_text(encoding="utf-8")).get("id_token_email") or "signed in"
    except (OSError, ValueError, AttributeError):
        return agy_login_status() if account == "agy-local" and not os.environ.get("AGY_WORKER_EXE") else ""


# ---- workers=auto: which subscription a task should spend (2026-12-12) ----
# The GPT worker (AUTO_PAIR[1]) and Neon each run on a subscription whose weekly allowance is lost at its reset. A task goes to the one that
# would lose more: the % of the week still unused, divided by the days until the reset.
PICK_ENV = "MARATHON_WORKERS_AUTO"          # astra-medium | neon: fixes the pick for one launch (a batch that must read alike, tests)
PICK_KEEP_S = 600                           # a wave launched together asks once and stays on one model
PICK_MIN_WEEK, PICK_MIN_FIVE = 5.0, 10.0    # below these a subscription is about to run out: use the other one


def _window(left: float, reset: float | None, span_days: float) -> dict:
    if reset is not None and reset <= time.time():   # the window rolled over after this was read
        left, reset = 100.0, None
    days = (reset - time.time()) / 86400 if reset else span_days   # an unopened window starts at the next use
    return {"left": max(0.0, min(100.0, left)), "reset": reset, "days": days}


def quota_neon() -> dict | None:
    """The first Gemini account's allowance from `agy usage`: {"week": window, "five": window, "who": account}."""
    account = agy_accounts()[0]
    try:
        if not (Path.home() / ".gemini").is_dir():
            return None
        env = agy_env(account, [], [], False)
        r = subprocess.run([agy_exe(), "usage"], capture_output=True, text=True, timeout=30, env=env,
                           stdin=subprocess.DEVNULL, creationflags=m.NO_WINDOW)
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return None
    out: dict = {"who": account}
    for line in (r.stdout or "").splitlines() if r.returncode == 0 else []:
        cells = [c.strip() for c in re.split(r"\t|\s{2,}", line.strip())]
        mm = re.fullmatch(r"(\d+(?:\.\d+)?)\s*%", cells[2]) if len(cells) >= 3 else None
        if not mm or "gemini" not in cells[0].lower():
            continue
        key = "week" if "week" in cells[1].lower() else "five" if re.search(r"five|\b5\b", cells[1].lower()) else ""
        reset = None
        try:
            reset = dt.datetime.fromisoformat(cells[3].replace("Z", "+00:00")).timestamp() if len(cells) > 3 and cells[3] else None
        except ValueError:
            pass
        if key:
            out[key] = _window(float(mm[1]), reset, 7 if key == "week" else 5 / 24)
    return out if "week" in out else None


def _find_key(node, key: str):
    if isinstance(node, dict):
        if isinstance(node.get(key), dict):
            return node[key]
        node = list(node.values())
    for child in node if isinstance(node, list) else []:
        if (hit := _find_key(child, key)) is not None:
            return hit
    return None


def quota_sol(d: Path) -> dict | None:
    """The ChatGPT subscription's allowance as Codex last reported it (the newest session log that carries one):
    {"week": window, "five": window, "age_h"}. None when Sol does not start on the subscription in this project
    (an API backend has no weekly allowance to lose) or no recent log has the numbers."""
    if backend_order(d)[0] != "subscription":
        return None
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    try:
        days = sorted((x for x in home.glob("sessions/*/*/*") if x.is_dir()), reverse=True)[:4]
        files = sorted((f for day in days for f in day.glob("rollout-*.jsonl")), key=lambda f: f.stat().st_mtime, reverse=True)[:20]
    except OSError:
        return None
    for f in files:
        try:
            with f.open("rb") as fh:
                fh.seek(max(0, f.stat().st_size - 400_000))
                tail = fh.read().decode("utf-8", errors="replace")
            seen = f.stat().st_mtime
        except OSError:
            continue
        for line in reversed(tail.splitlines()):
            if '"rate_limits"' not in line:
                continue
            try:
                rl = _find_key(json.loads(line), "rate_limits")
            except ValueError:
                continue
            if not rl or not rl.get("plan_type"):   # an API-key run reports no plan
                continue
            out: dict = {"age_h": max(0.0, (time.time() - seen) / 3600)}
            for w in (rl.get("primary"), rl.get("secondary")):
                if not isinstance(w, dict) or w.get("used_percent") is None:
                    continue
                span = float(w.get("window_minutes") or 0) / 1440
                reset = w.get("resets_at") or (seen + float(w["resets_in_seconds"]) if w.get("resets_in_seconds") else None)
                key = "week" if span >= 6 else "five" if span and span <= 0.5 else ""
                if key:
                    out[key] = _window(100 - float(w["used_percent"]), float(reset) if reset else None, span)
            if "week" in out:
                return out
    return None


def _waste(q: dict) -> float:
    """% of the weekly allowance lost per remaining day if nothing more is used."""
    return q["week"]["left"] / max(q["week"]["days"], 0.5)


def _usable(q: dict) -> bool:
    return q["week"]["left"] >= PICK_MIN_WEEK and ("five" not in q or q["five"]["left"] >= PICK_MIN_FIVE)


def quota_text(label: str, q: dict | None, unknown: str = "not readable") -> str:
    if not q:
        return f"{label}: {unknown}"
    w = q["week"]
    return (f"{label}: {w['left']:.0f}% of the week left, " + (f"resets in {w['days']:.1f} d" if w["reset"] else "week not started")
            + f" ({_waste(q):.0f}%/day)"
            + (f", 5-hour window {q['five']['left']:.0f}% left" if "five" in q and q["five"]["left"] < 50 else "")
            + (f", read {q['age_h']:.0f} h ago" if q.get("age_h", 0) >= 1 else ""))


def auto_pick(d: Path, fresh: bool = False) -> tuple[str, str]:
    """The GPT worker (AUTO_PAIR[1]) or Neon for one task of a workers=auto project, and the reason in one line."""
    pinned = os.environ.get(PICK_ENV, "").strip().lower()
    if pinned in m.AUTO_PAIR:
        return pinned, f"{PICK_ENV}={pinned}"
    cache = d / ".tmp" / "worker-pick.json"
    if not fresh:
        try:
            kept = json.loads(cache.read_text(encoding="utf-8"))
            if 0 <= time.time() - kept["at"] < PICK_KEEP_S and kept["pick"] in m.AUTO_PAIR:
                return kept["pick"], kept["why"]
        except (OSError, ValueError, KeyError, TypeError):
            pass
    neon, sol = quota_neon(), quota_sol(d)
    first = backend_order(d)[0]
    pick = "neon" if neon and _usable(neon) and (not sol or not _usable(sol) or _waste(neon) >= _waste(sol)) else m.AUTO_PAIR[1]
    why = (quota_text("Google", neon) + " · "
           + quota_text("ChatGPT", sol, "not readable" if first == "subscription" else f"GPT starts on {first} here, nothing to lose"))
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"at": time.time(), "pick": pick, "why": why}), encoding="utf-8")
    except OSError:
        pass
    return pick, why


def agy_cmd(model: str, effort: str, minutes: float, read_only: bool, conversation: str = "") -> list[str]:
    # agy ends its own turn 30 s before the harness would kill it, so the result line (usage, partial answer) is written
    cmd = [agy_exe(), "--model", model, "--effort", effort or "high", "--input-format", "stream-json",
           "--output-format", "stream-json",
           "--print-timeout", f"{max(60, int(minutes * 60) - 30)}s"]
    if conversation:
        cmd += ["--conversation", conversation]
    if read_only:
        cmd += ["--mode", "plan", "--settings", AGY_READ_ONLY]
    else:
        cmd += ["--mode", "accept-edits"]
    return cmd + ["-p="]


def parse_agy(path: Path) -> dict:
    out = {"thread": "", "input": 0, "cached": 0, "output": 0, "errors": [], "turns": 0, "tools": 0, "completed": False,
           "status": "", "response": "", "finished": "", "requests": 0, "peak": 0}
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return out
    steps = {"input": 0, "cached": 0, "output": 0}
    for line in lines:
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        kind = ev.get("event")
        body = ev.get(kind) if isinstance(ev.get(kind), dict) else {}
        out["thread"] = out["thread"] or body.get("conversation_id", "")
        if kind == "step_update" and body.get("state") == "DONE":
            if body.get("step_type") == "tool":
                out["tools"] += 1
            u = body.get("usage") or {}
            if u.get("total_tokens"):   # one model request: the whole conversation so far goes in again
                out["requests"] += 1
                out["peak"] = max(out["peak"], int(u.get("input_tokens") or 0) + int(u.get("cache_read_tokens") or 0))
            steps["input"] += int(u.get("input_tokens") or 0) + int(u.get("cache_read_tokens") or 0)
            steps["cached"] += int(u.get("cache_read_tokens") or 0)
            steps["output"] += int(u.get("output_tokens") or 0) + int(u.get("thinking_tokens") or 0)
        elif kind == "result":
            out["reported_model"] = body.get("model") or ""
            out["reported_effort"] = body.get("effort") or ""
            out["turns"] = int(body.get("num_turns") or 0)
            out["status"], out["response"] = body.get("status", ""), body.get("response") or ""
            out["finished"] = body.get("finished_reason", "")
            out["completed"] = out["status"] == "SUCCESS" and not out["finished"]
            u = body.get("usage") or {}
            if u.get("total_tokens"):
                steps = {"input": int(u.get("input_tokens") or 0) + int(u.get("cache_read_tokens") or 0),
                         "cached": int(u.get("cache_read_tokens") or 0),
                         "output": int(u.get("output_tokens") or 0) + int(u.get("thinking_tokens") or 0)}
            if body.get("error"):
                out["errors"].append(str(body["error"]))
    out.update(steps)
    return out


def agy_why(r: dict) -> str:
    """A few words on why an attempt did not run on its account, for the final line."""
    if r.get("schema"):
        return "MCP tool schema rejected"
    err = " ".join((r.get("err") or "").split())
    if "not signed in" in err:
        return "not signed in"
    if r.get("quota"):
        return "quota used up"
    return err[:60] or "no completed attempt"


def _agy_attempt(d: Path, rd: Path, wid: str, name: str, prompt: str, a, account: str, conversation: str = "",
                 mcp: list[str] | None = None) -> dict:
    _, model, effort = m.resolve_model(name)
    rep = d / ".tmp" / "reports"
    rep.mkdir(parents=True, exist_ok=True)
    numbers = [int(mm.group(1)) for p in rep.iterdir()
               if (mm := re.fullmatch(re.escape(wid) + r"\.a(\d+)\.(?:md|events\.jsonl|err\.txt)", p.name, re.I if os.name == "nt" else 0))]
    n = max(numbers, default=0) + 1
    summary, events, err = (rep / f"{wid}.a{n}{ext}" for ext in (".md", ".events.jsonl", ".err.txt"))
    summary.touch(exist_ok=False)
    code, minutes, view_note = -1, 0.0, ""
    try:
        try:
            env = agy_env(account, mcp, getattr(a, "agy_skills", []))
        except OSError as e:
            raise RuntimeError(f"Could not isolate the requested Gemini tools: {e}") from e
        if not agy_token(account).exists() and not agy_account_email(account):
            raise RuntimeError(f"{account}: agy is not signed in on this PC (run agy once in a terminal and sign in)")
    except (RuntimeError, OSError, subprocess.SubprocessError) as e:
        err.write_text(str(e), encoding="utf-8")
        events.write_text("", encoding="utf-8")
    else:
        text = prompt
        if getattr(a, "image", None):
            text += "\n\nImages for this task (open them with your file tools): " + ", ".join(a.image)
        line = json.dumps({"event": "user", "message": {"role": "user", "content": text}}, ensure_ascii=False) + "\n"
        code, minutes = run_codex(agy_cmd(model, effort, a.minutes, a.read_only, conversation), rd, line, events, err,
                                  a.minutes, env=env)
    ev = parse_agy(events)
    summary.write_text(ev["response"], encoding="utf-8")
    try:
        err_text = err.read_text(encoding="utf-8", errors="replace")[-4000:]
    except OSError:
        err_text = ""
    word = status_word(summary)
    progress = ev["tools"] > 0
    if code == 0 and ev["completed"] and word:
        kind = word
    elif code == 0 and ev["completed"]:
        kind = "failed"
    elif progress:
        kind = "timeout-partial"
    else:
        kind = "infra"
    if kind in ("done", "partial", "failed", "asking") and word:
        try:
            deliver(summary, rep / f"{wid}.md")
            target = output_path(d, getattr(a, "out", None))
            if target and (not getattr(a, "reviewer", "") or kind == "done"):
                target.parent.mkdir(parents=True, exist_ok=True)
                if getattr(a, "cls", None) == "gate":
                    save_gate(d, rd, a, model, effort, ev, summary, target)
                else:
                    deliver(summary, target)
        except (OSError, subprocess.SubprocessError) as e:
            kind = "failed"
            ev["errors"].append(f"report delivery failed: {type(e).__name__}: {e}")
    why = " ".join(ev["errors"]) + " " + err_text
    message = (ev["errors"] or [err_text.strip()[-300:]])[-1]
    schema = ", ".join(dict.fromkeys(AGY_SCHEMA.findall(why))) if kind == "infra" and "INVALID_ARGUMENT" in why else ""
    if schema:   # say what it is: the account is fine, and another account would send the same tools
        message = (f"a tool schema was rejected before any work (property {schema}: an array needs `items`); the account "
                   "is not the cause." + (" It comes from an MCP server this run kept: fix that server's tool schema or "
                                          "leave it out of --mcp." if mcp is None or mcp else ""))
    return {"name": name, "backend": account, "model": model, "effort": effort, "code": code, "minutes": minutes, "word": word,
            "kind": kind, "infra": kind == "infra", "ev": ev, "summary": summary, "attempt": n, "end": time.strftime("%Y-%m-%dT%H:%M"),
            "err": "; ".join(filter(None, [message, view_note])), "capacity": False, "schema": schema, "mcp": mcp,
            "quota": bool(AGY_QUOTA.search(why)) and not schema, "agent": "agy"}


def agy_attempt(d: Path, rd: Path, wid: str, name: str, prompt: str, a, conversation: str = "", account: str = "",
                fresh_prompt: str = "") -> dict:
    """Run one Gemini turn, moving to the next account when one fails before any work, or runs out of quota after
    some (a new conversation there: conversations belong to one account; fresh_prompt carries the brief and a note)."""
    direct = (m.project_key(d), wid.casefold()) not in getattr(_HELD, "keys", set())
    with worker_lifetime(d, wid):
        order = agy_accounts()
        if account:
            agy_home(account)
            order = [account]
        r, text, conv, left = None, prompt, conversation, []
        mcp = getattr(a, "mcp_servers", [])
        for i, acc in enumerate(order):
            r = _agy_attempt(d, rd, wid, name, text, a, acc, conv, mcp)
            if r["infra"] and r["schema"] and (mcp is None or mcp):
                # The same tools would go to any account: try this one again without MCP servers instead of leaving it.
                record(d, wid, a, r, add=True)
                left.append(f"{acc} with MCP {agy_mcp_label(mcp)}: {agy_why(r)}, ran again with MCP off")
                print(f"{wid} RETRY {name}@{acc}: {agy_why(r)}; running again with MCP off", flush=True)
                mcp = []
                r = _agy_attempt(d, rd, wid, name, text, a, acc, conv, mcp)
                r["retried"] = True
            r["prior"] = i > 0 or bool(r.get("retried"))
            r["fresh"] = order[i - 1] if i and not conv else ""
            r["left"] = list(left)
            last = i == len(order) - 1
            if last or not (r["infra"] or (r["quota"] and r["kind"] == "timeout-partial")):
                break
            record(d, wid, a, r, add=True)
            left.append(f"left {acc}: {agy_why(r)}")
            if conv or r["kind"] == "timeout-partial":   # the next account starts its own conversation
                if not fresh_prompt:
                    break
                text = new_thread_prompt("quota" if r["quota"] else "an error", acc, wid, fresh_prompt)
                conv = ""
        if direct and r["kind"] in ("done", "failed"):
            clean_worker(d, wid, a)
        return r


def attempt(d: Path, rd: Path, wid: str, name: str, prompt: str, a, resume_thread: str = "", fresh_prompt: str = "") -> dict:
    """Run one turn, moving forward through the backend order while a backend fails before any work. A resumed thread
    stays on backends of its own provider (two API backends of one provider share one); past that it continues as a new
    thread with fresh_prompt (the brief plus a note), or stops if there is none. A backend that answers that it does
    not offer the model gets one more try with the role's previous id before the order moves on."""
    direct = (m.project_key(d), wid.casefold()) not in getattr(_HELD, "keys", set())
    with worker_lifetime(d, wid):
        start = getattr(a, "recorded_backend", "subscription") if resume_thread else getattr(a, "backend", None)
        order = backend_order(d, start)
        available = [(backend, backend_key(backend)) for backend in order]
        available = [(backend, key) for backend, key in available if key or backend == "subscription"]
        if not available:
            available = [(order[-1], "")]
        for i, (backend, key) in enumerate(available):
            thread, text, fresh = resume_thread, prompt, ""
            if resume_thread and provider(backend) != provider(start):
                if not fresh_prompt and i > 0:
                    break
                if fresh_prompt:
                    thread, text, fresh = "", fresh_prompt, start
            result = _attempt(d, rd, wid, name, text, a, thread, backend, key,
                              unavailable=backend != "subscription" and not key)
            older = m.previous_model(result["model"]) if result.get("no_model") else ""
            if older:
                print(f"{wid} MODEL {result['model']} is not offered on {backend}; trying {older} there", flush=True)
                result.update(prior=i > 0, fresh=fresh)
                record(d, wid, a, result, add=True)
                missing = result["model"]
                result = _attempt(d, rd, wid, name, text, a, thread, backend, key, model=older)
                result["swapped"] = missing
            result["prior"] = i > 0 or bool(older)
            result["fresh"] = fresh
            if not result["infra"] or i == len(available) - 1:
                break
            record(d, wid, a, result, add=True)
        if direct and result["kind"] in ("done", "failed"):
            clean_worker(d, wid, a)
        return result


def _attempt(d: Path, rd: Path, wid: str, name: str, prompt: str, a, resume_thread: str = "", backend: str = "subscription", key: str = "", unavailable: bool = False, model: str = "") -> dict:
    agent, named, effort = m.resolve_model(name)
    model = model or named   # an explicit id: the role's previous model, with the effort the name asked for
    rep = d / ".tmp" / "reports"
    rep.mkdir(parents=True, exist_ok=True)
    numbers = [int(mm.group(1)) for p in rep.iterdir()
               if (mm := re.fullmatch(re.escape(wid) + r"\.a(\d+)\.(?:md|events\.jsonl|err\.txt)", p.name, re.I if os.name == "nt" else 0))]
    n = max(numbers, default=0) + 1
    summary, events, err = (rep / f"{wid}.a{n}{ext}" for ext in (".md", ".events.jsonl", ".err.txt"))
    summary.touch(exist_ok=False)
    exe = codex_exe()
    gate = getattr(a, "cls", None) == "gate"
    if resume_thread:
        cmd = [exe, "exec", "resume", *base_cmd(model, effort, a.read_only or gate, summary, getattr(a, "codex_mcp", []), exe), resume_thread, "-"]
    else:
        cmd = [exe, "exec", *base_cmd(model, effort, a.read_only or gate, summary, getattr(a, "codex_mcp", []), exe), "-C", str(rd)]
        for img in getattr(a, "image", None) or []:
            cmd += ["-i", img]
        cmd.append("-")
    pos = 3 if resume_thread else 2
    cmd[pos:pos] = backend_args(backend)
    child_env = dict(os.environ)
    if backend == "subscription":
        child_env.pop("MARATHON_API_KEY", None)
        child_env.pop("MARATHON_API_BASE_URL", None)
    else:
        child_env[BACKENDS[backend][0]] = key
    before = rollout_usage(resume_thread) if resume_thread else None
    if unavailable:
        code, minutes = -1, 0
        err.write_text(f"{backend}: key missing", encoding="utf-8")
    else:
        code, minutes = run_codex(cmd, rd, prompt, events, err, a.minutes, env=child_env, summary=summary)
    if key:
        for path in (summary, events, err):
            if path.exists():
                text = path.read_text(encoding="utf-8", errors="replace")
                if key in text:
                    path.write_text(text.replace(key, "[redacted]"), encoding="utf-8")
    ev = parse_events(events)
    if not ev["completed"] and not ev["input"] and (ev["thread"] or resume_thread):
        # A failed or killed turn emits no usage event; the session log still has the running total.
        after = rollout_usage(ev["thread"] or resume_thread)
        if after:
            for k in ("input", "cached", "output"):
                ev[k] = max(0, after[k] - (before or {}).get(k, 0))
    try:
        err_text = err.read_text(encoding="utf-8", errors="replace")[-4000:]
    except OSError:
        err_text = ""
    word = status_word(summary)
    progress = ev["tools"] > 0
    success = code == 0 and bool(word)
    interrupted = not success and (code != 0 or ev["errors"] or FALLBACK_ERRORS.search(err_text))
    if success:
        kind = word
    elif code == 0 and ev["completed"]:
        kind = "failed"
    elif interrupted:
        kind = "timeout-partial" if progress else "infra"
    elif not ev["turns"] and not progress:
        kind = "infra"
    else:
        kind = "failed"
    if success:
        try:
            deliver(summary, rep / f"{wid}.md")
            target = output_path(d, getattr(a, "out", None))
            if target and (not getattr(a, "reviewer", "") or kind == "done"):
                target.parent.mkdir(parents=True, exist_ok=True)
                if gate:
                    save_gate(d, rd, a, model, effort, ev, summary, target)
                else:
                    deliver(summary, target)
        except (OSError, subprocess.SubprocessError) as e:
            kind = "failed"
            ev["errors"].append(f"report delivery failed: {type(e).__name__}: {e}")
            try:
                with err.open("a", encoding="utf-8") as f:
                    f.write(ev["errors"][-1] + "\n")
            except OSError:
                pass
    return {"name": name, "backend": backend, "model": model, "effort": effort, "code": code, "minutes": minutes, "word": word,
            "kind": kind, "infra": kind == "infra", "ev": ev, "summary": summary, "attempt": n, "end": time.strftime("%Y-%m-%dT%H:%M"),
            "err": (ev["errors"] or [err_text.strip()[-300:]])[-1],
            "no_model": kind == "infra" and not unavailable and bool(MODEL_UNAVAILABLE.search(" ".join(ev["errors"]) + " " + err_text)),
            "capacity": kind == "timeout-partial" and code is not None and bool(CAPACITY_ERRORS.search(" ".join(ev["errors"]) + " " + err_text)),
            "quota": kind == "timeout-partial" and code is not None and bool(QUOTA_ERRORS.search(" ".join(ev["errors"]) + " " + err_text))}


def record(d: Path, wid: str, a, r: dict, add: bool = False) -> None:
    ev = r["ev"]
    plus = "+" if add or r.get("prior") else ""
    row = next((x for x in read_workers(d) if x.get("id") == wid), {})
    note = f"a{r['attempt']} {r['name']} ended {r['end']}: {r['kind']} ({r['backend']})"
    if getattr(a, "cls", None) == "gate":
        note += f"; reported model={ev.get('reported_model') or 'unknown'} effort={ev.get('reported_effort') or 'unknown'}"
    if r.get("swapped"):
        note += f"; model {r['swapped']} unavailable on {r['backend']}; ran {r['model']}"
    if r.get("fresh"):
        note += f"; new thread after {r['fresh']} stopped"
    if r["kind"] == "timeout-partial":
        note += "; partial work in tree; steer to continue"
    if r["kind"] == "asking":
        note += "; asks the lead: answer with steer"
    if r["err"]:
        note += f"; {r['err'][:300]}"
    fields = {"backend": r["backend"], "agent": r.get("agent", "codex"), "model": r["model"], "effort": r["effort"], "status": "running",
              "minutes": f"{plus}{r['minutes']:.1f}", "input": f"{plus}{ev['input']}", "cached": f"{plus}{ev['cached']}",
              "output": f"{plus}{ev['output']}", "report": str(r["summary"].relative_to(d)),
              "note": "; ".join(filter(None, [row.get("note"), note]))}
    if ev["thread"]:
        fields["thread"] = ev["thread"]
    elif r.get("fresh"):   # no new thread yet: keep the backend that matches the recorded thread
        del fields["backend"]
    if getattr(a, "cls", None):
        fields["class"] = a.cls
    m.upsert_worker(d, wid, fields)


# A Codex worker's model runs in the cloud; on this PC it is a light client (well under 1 GB). So RAM blocks a new
# worker only when free memory is short, not at a CPU load line, which guards jobs that really fill memory (renders,
# Whisper, local models). Override the threshold with MARATHON_CODEX_MIN_FREE_GB.
CODEX_MIN_FREE_GB = float(os.environ.get("MARATHON_CODEX_MIN_FREE_GB", "8"))


def ram_only_block(gpu, why: str) -> bool:
    """True when RAM is the only reason in `why` and this PC still has CODEX_MIN_FREE_GB free."""
    if "RAM" not in why or "CPU" in why:
        return False
    try:
        used, total = gpu.ram_gb()
    except Exception:
        return False
    return used is not None and bool(total) and total - used >= CODEX_MIN_FREE_GB


def lower_priority() -> bool:
    """This process, and every child it starts later, at below-normal CPU priority (BELOW_NORMAL on Windows, nice 10
    on Unix). Never raises a process that already runs lower. A courtesy, never a failure."""
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            k = ctypes.WinDLL("kernel32")
            k.GetCurrentProcess.restype = wintypes.HANDLE
            k.GetPriorityClass.argtypes = [wintypes.HANDLE]
            k.GetPriorityClass.restype = wintypes.DWORD
            k.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            h = k.GetCurrentProcess()
            if k.GetPriorityClass(h) in (0x00004000, 0x00000040):
                return True
            return bool(k.SetPriorityClass(h, 0x00004000))
        if os.getpriority(os.PRIO_PROCESS, 0) < 10:
            os.setpriority(os.PRIO_PROCESS, 0, 10)
        return True
    except Exception:  # noqa: BLE001
        return False


def wait_for_room(wid: str, note_min: float = 5) -> None:
    """An optional load gate: when a load_limits.py next to this script has check(kind) -> (ok, why, details), a new
    worker waits while it reports the PC as too busy; nothing running is stopped. Print a status every note_min minutes. Without the file there is no wait. MARATHON_NO_LOAD_GATE=1 skips the wait (tests, or the user's go-ahead)."""
    if os.environ.get("MARATHON_NO_LOAD_GATE") == "1":
        return
    try:
        import load_limits  # noqa: E402  (same folder, optional)
    except Exception:
        return
    t0, said, noted = time.monotonic(), False, time.monotonic()
    while True:
        try:
            ok, why, _ = load_limits.check("cpu")
        except Exception:
            return
        if ok or ram_only_block(load_limits, why):
            return
        if said and time.monotonic() - noted >= note_min * 60:
            print(f"{wid} still waiting after {(time.monotonic() - t0) / 60:.0f} min ({why})", flush=True)
            noted = time.monotonic()
        if not said:
            print(f"{wid} WAIT: this PC is over the load limits ({why}); the worker starts when it drops", flush=True)
            said = True
        time.sleep(15)


def keep_going(d: Path, rd: Path, a, r: dict, name: str, chain: list[str], capacity: bool = True,
               brief: str = "") -> tuple[dict, str]:
    """After tools ran, continue instead of leaving a timeout for the lead to steer: a quota error moves the work to
    the next backend in the order with the same model, resuming the thread when that backend has the same provider and
    otherwise starting a new thread with `brief` (the full first prompt) and a note about the partial work; a
    capacity/server error resumes the thread with the next Codex model in the chain (the same model after a pause) at
    most AUTO_RESUMES times."""
    used, resumes = r["minutes"], 0
    while r["ev"]["thread"] or r.get("quota"):
        hop = next_backend(d, r["backend"]) if r.get("quota") else None
        fresh = bool(hop) and (not r["ev"]["thread"] or provider(hop) != provider(r["backend"]))
        if hop and fresh and not brief:
            break
        if hop:
            nxt, backend, why = name, hop, "QUOTA"
        elif capacity and r.get("capacity") and r["ev"]["thread"] and resumes < AUTO_RESUMES:
            resumes += 1
            later = [n for n in chain[chain.index(name) + 1:] if m.resolve_model(n)[0] == "codex"] if name in chain else []
            nxt, backend, why = (later[0] if later else name), r["backend"], "CAPACITY"
            if nxt == name:
                time.sleep(float(os.environ.get("CODEX_WORKER_RESUME_WAIT", "60")))
        else:
            break
        fresh_prompt = new_thread_prompt("quota" if why == "QUOTA" else "a model capacity error", r["backend"], a.id, brief)
        print(f"{a.id} {why} {name} ({r['backend']}): {' '.join(r['err'].split())[:120]} · "
              + (f"starting a new thread with {nxt} on {backend} (a {provider(r['backend'])} thread cannot move to "
                 f"{provider(backend)})" if fresh else f"resuming the thread with {nxt} on {backend}"), flush=True)
        a.recorded_backend, budget, launch = backend, a.minutes, getattr(a, "backend", None)
        a.minutes = max(10.0, budget - used)
        try:
            if fresh:
                a.backend = backend
                r2 = attempt(d, rd, a.id, nxt, fresh_prompt, a)
                r2["fresh"] = r["backend"]
            else:
                r2 = attempt(d, rd, a.id, nxt, RESUME_MESSAGE + footer(d, rd, a.id, a.cls, a.read_only), a,
                             resume_thread=r["ev"]["thread"], fresh_prompt=fresh_prompt)
        finally:
            a.minutes, a.backend = budget, launch
        if not r2.get("fresh"):
            r2["ev"]["thread"] = r2["ev"]["thread"] or r["ev"]["thread"]
        record(d, a.id, a, r2, add=True)
        if r2["infra"]:
            break
        r, name, used = r2, nxt, used + r2["minutes"]
    return r, name


ASKS_LEAD = (" · asks the lead: read the questions in the summary, then answer with "
             "codex_worker.py steer \"{d}\" --id {wid} \"<answer>\"")


@worker_command
def cmd_run(a) -> None:
    d = Path(a.dir).resolve()
    wait_for_room(a.id)
    fm, _ = m.read_state(d)
    m.validate_platform(fm)
    only = m.only_agent(fm)
    if only == "claude":
        raise SystemExit("claude-only runs workers and reviews natively in Claude Code")
    if only == "agy" and getattr(a, "backend", None):
        raise SystemExit("gemini-only cannot select a Codex backend")
    a.reviewer = ""
    if only and a.cls == "gate":
        target = output_path(d, a.out)
        labels = m.only_reviewers(fm)
        if not target or target.suffix != ".md" or target.stem not in labels or not target.is_relative_to(d / "audits"):
            raise SystemExit(f"Use --out audits/round-N/{labels[0]}.md or audits/round-N/{labels[1]}.md")
        if any(r["id"] == a.id for r in read_workers(d)):
            raise SystemExit("Use a new --id for each independent review")
        a.reviewer = target.stem
        role = a.reviewer.rsplit("-", 1)[0]
        if a.model and m.resolve_model(a.model) != m.resolve_model(role):
            raise SystemExit(f"{a.reviewer} requires {role} high")
        a.model = role
    asked, auto = a.model or ("astra" if a.cls == "gate" else None), ""
    if not asked and m.auto_workers(fm):   # no fixed worker: the subscription that would waste more quota takes the task
        asked, why = auto_pick(d)
        auto = asked
        print(f"{a.id} AUTO {asked} · {why}", flush=True)
    chain = m.chain_from(fm, asked)
    if a.reviewer:
        chain = [asked]
    elif a.cls == "gate":
        configured = m.chain_from(fm)
        # the last entry with the gate's model: a worker entry for the same model at another effort (astra-medium under
        # workers=auto) must not put the worker fallbacks behind the gate
        start = max((i for i, n in enumerate(configured) if m.resolve_model(n)[:2] == m.resolve_model(chain[0])[:2]), default=len(configured))
        chain = [n for n in [chain[0], *configured[start + 1:]] if m.resolve_model(n)[0] == "codex"]
    output_path(d, a.out)
    brief = Path(a.brief).read_text(encoding="utf-8")
    gemini = any(m.resolve_model(n)[0] == "agy" for n in chain)
    codex = any(m.resolve_model(n)[0] == "codex" for n in chain)
    mcp = "none" if a.read_only or a.cls == "gate" else getattr(a, "mcp", None)
    a.mcp_servers = agy_mcp(mcp) if gemini else []
    a.agy_skills = agy_skills(getattr(a, "skills", None), brief) if gemini else []
    a.codex_mcp = codex_mcp(mcp, strict=not gemini) if codex else []
    a.read_only = a.read_only or a.cls == "gate"
    a.sha = git(d, "rev-parse", "--verify", "--end-of-options", a.sha + "^{commit}") if a.cls == "gate" else ""
    brief_path = Path(a.brief).resolve()
    brief_note = brief_path.relative_to(d).as_posix() if brief_path.is_relative_to(d) else str(brief_path)
    m.upsert_worker(d, a.id, {**({"agent": only} if only else {}), "started": time.strftime("%Y-%m-%dT%H:%M"), "ended": "", "class": a.cls, "status": "running",
                            "note": f"ro={int(a.read_only)}" + (f"; sha={a.sha}" if a.sha else "")
                            + ("" if ";" in brief_note else f"; brief={brief_note}")
                            + (f"; mcp={agy_mcp_label(a.mcp_servers)}" if gemini and a.mcp_servers != [] else "")
                            + (f"; cmcp={agy_mcp_label(a.codex_mcp)}" if codex and a.codex_mcp != [] else "")
                            + (f"; reviewer={a.reviewer}" if a.reviewer else "")
                            + (f"; auto={auto}" if auto else "")})
    tried, status = [], "failed"
    alive = threading.Event()
    threading.Thread(target=lambda: [m.touch_activity(d) for _ in iter(lambda: alive.wait(60), True)], daemon=True).start()
    try:
        rd = snapshot(d, a.sha) if a.cls == "gate" else real_path(d)
        if a.cls == "gate":
            print(f"{a.id} SNAPSHOT {rd}", flush=True)
        for name in chain:
            agent, model, _ = m.resolve_model(name)
            prompt = brief + footer(d, rd, a.id, a.cls, a.read_only, agent)
            if a.reviewer:
                prompt += f"\nUse REVIEWER: {a.reviewer} and ARTIFACT: {a.sha} in the closing lines.\n"
            if agent == "claude":
                status = "fallback"
                print(f"{a.id} FALLBACK {name}: start a Claude worker ({name}) with the same brief {a.brief}; "
                      f"Codex tried: {'; '.join(tried) or 'none'}")
                return
            if agent == "agy":
                r = agy_attempt(d, rd, a.id, name, prompt, a, fresh_prompt=prompt)
            else:
                r = attempt(d, rd, a.id, name, prompt, a)
            record(d, a.id, a, r, add=bool(tried))
            if r["infra"]:
                tried.append(f"{name}: {' '.join(r['err'].split())[:120] or 'no completed attempt'}")
                continue
            if agent != "agy":
                r, name = keep_going(d, rd, a, r, name, chain, brief=prompt)
            model = r.get("model") or m.resolve_model(name)[1]   # the id that ran: the previous one after a model swap
            a.cleanup_terminal = r["kind"] in ("done", "failed")
            status = "timeout" if r["kind"] == "timeout-partial" else r["kind"]
            ev = r["ev"]
            # A Gemini line names the account that did the work, and says why when it is not the first one tried.
            who = f"{name}@{r['backend']}" if agent == "agy" else name
            print(f"{a.id} {status.upper()} {who} ({model} {r['effort']}) {r['minutes']:.1f} min · "
                  f"{ev['input'] / 1e6:.2f}M in ({ev['cached'] / 1e6:.2f}M cached) / {ev['output'] / 1e3:.0f}k out · "
                  + (f"{ev['requests']} requests, largest {ev['peak'] / 1e3:.0f}k in · " if ev.get("requests") else "")
                  + f"summary {r['summary']}"
                  + "".join(f" · {x}" for x in r.get("left") or [])
                  + (" · partial work in tree; steer to continue" if status == "timeout" else "")
                  + (ASKS_LEAD.format(wid=a.id, d=d) if status == "asking" else "")
                  + (f" · after fallback from {'; '.join(tried)}" if tried else ""))
            return
        reason = ' '.join('; '.join(tried).split()) or 'no Codex or Gemini model in the requested chain'
        if a.reviewer:
            print(f"{a.id} FAILED: {a.reviewer} unavailable: {reason}. Both independent reviews are required.")
            return
        print(f"ASTRA UNAVAILABLE: {reason}. Normal round: score with --astra-pending; final gate: two configured Claude reviewers (the gate's Claude model: Fable by default) with --missing-reason."
              if a.cls == "gate" else f"{a.id} FAILED: every model in the chain failed: {reason}")
    finally:
        alive.set()  # a running worker marks the project active every minute (marathon.py budget clock)
        finalize(d, a, status)


def steer_brief(d: Path, row: dict, wid: str) -> str:
    """The brief a worker was launched with: the path cmd_run noted, else the usual .tmp/briefs/<id>.md."""
    noted = next((s[6:] for s in row.get("note", "").split("; ") if s.startswith("brief=")), "")
    for p in ([d / noted] if noted else []) + [d / ".tmp" / "briefs" / f"{wid}.md"]:
        try:
            return p.read_text(encoding="utf-8")
        except OSError:
            continue
    return ""


@worker_command
def cmd_steer(a) -> None:
    d = Path(a.dir).resolve()
    row = next((r for r in read_workers(d) if r.get("id") == a.id), None)
    if not row or not row.get("thread"):
        raise SystemExit(f"{a.id}: no Codex or Gemini thread recorded in audits/workers.csv")
    fm, _ = m.read_state(d)
    only = m.only_agent(fm)
    if only:
        m.check_platform(fm, row.get("agent"), row.get("model"))
        if only == "claude" or row.get("class") == "gate":
            raise SystemExit("Use Claude Code for Claude work. Each single-platform gate needs a fresh run, not steer.")
    output_path(d, a.out)
    name = next((n for n, v in m.MODEL_ALIASES.items() if v[1] == row.get("model")), None)
    if name is None and m.model_role(row.get("model") or "") in m.MODEL_ALIASES:
        name = m.model_role(row["model"])   # an older id of a role (a swapped or old row) is steered as that role
    if name is None:
        name = "neon" if only == "agy" else "astra" if row.get("class") == "gate" else next(
            (n for n in m.chain_from(m.read_state(d)[0]) if m.resolve_model(n)[0] == "codex"), m.DEFAULT_WORKERS)
        _, model, effort = m.resolve_model(name)
        name = next(n for n, v in m.MODEL_ALIASES.items() if v[1] == model) + (f"-{effort}" if effort else "")
    if row.get("effort"):
        name = name.removesuffix("-" + m.resolve_model(name)[2]) + f"-{row['effort']}"
    m.check_platform(fm, *m.resolve_model(name)[:2])
    a.recorded_backend = row.get("backend") or ("agy-local" if row.get("agent") == "agy" else "subscription")
    a.cls = row.get("class")
    a.read_only = a.cls == "gate" or "ro=1" in row.get("note", "").split("; ")
    a.sha = next((s[4:] for s in row.get("note", "").split("; ") if s.startswith("sha=")), "")
    if a.cls == "gate" and not a.sha:
        raise SystemExit("gate thread has no pinned SHA; launch a new gate with --sha")
    m.upsert_worker(d, a.id, {"status": "running", "ended": ""})
    status = "failed"
    try:
        rd = snapshot(d, a.sha) if a.cls == "gate" else real_path(d)
        if a.cls == "gate":
            print(f"{a.id} SNAPSHOT {rd}", flush=True)
        gemini = m.resolve_model(name)[0] == "agy"
        rules = footer(d, rd, a.id, a.cls, a.read_only, "agy" if gemini else "codex")
        # A new thread (another provider) needs the whole task: the run's brief, then this instruction.
        brief = steer_brief(d, row, a.id)
        brief = (brief + "\n\n---\nLatest instruction from the lead:\n" if brief else "") + a.message + rules
        if gemini:   # the same conversation on the same account; quota moves to the next account with the whole task
            noted = next((x[4:] for x in row.get("note", "").split("; ") if x.startswith("mcp=")), None)
            a.agy_skills = agy_skills(None, brief)
            a.mcp_servers = agy_mcp("none" if a.read_only else noted)   # the servers the run kept
            r = agy_attempt(d, rd, a.id, name, a.message + rules, a, conversation=row["thread"],
                            account=a.recorded_backend, fresh_prompt=brief)
        else:
            noted = next((x[5:] for x in row.get("note", "").split("; ") if x.startswith("cmcp=")), "none")
            a.codex_mcp = codex_mcp("none" if a.read_only else noted)
            r = attempt(d, rd, a.id, name, a.message + rules, a, resume_thread=row["thread"],
                        fresh_prompt=new_thread_prompt("quota", a.recorded_backend, a.id, brief))
        record(d, a.id, a, r, add=True)
        if not r["infra"] and not gemini:
            r, _ = keep_going(d, rd, a, r, name, [name], capacity=False, brief=brief)
        a.cleanup_terminal = r["kind"] in ("done", "failed")
        status = "failed" if r["infra"] else "timeout" if r["kind"] == "timeout-partial" else r["kind"]
        alias = next((n for n, v in m.MODEL_ALIASES.items() if v[1] == r["model"]), name)
        print(f"{a.id} {status.upper()} (steered) " + (f"{alias}@{r['backend']} " if gemini else "")
              + f"{r['minutes']:.1f} min · summary {r['summary']}" + "".join(f" · {x}" for x in r.get("left") or [])
              + (" · partial work in tree; steer to continue" if status == "timeout" else "")
              + (ASKS_LEAD.format(wid=a.id, d=d) if status == "asking" else ""))
    finally:
        finalize(d, a, status)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("run"); p.add_argument("dir"); p.add_argument("--id", required=True); p.add_argument("--brief", required=True)
    p.add_argument("--class", dest="cls", choices=m.WORKER_CLASSES, required=True); p.add_argument("--model")
    p.add_argument("--minutes", type=float, default=60); p.add_argument("--read-only", action="store_true")
    p.add_argument("--keep-scratch", action="store_true", help="retain this worker's .tmp/<id>/ scratch folder")
    p.add_argument("--image", action="append"); p.add_argument("--out"); p.add_argument("--sha"); p.set_defaults(f=cmd_run)
    p = sp.add_parser("steer"); p.add_argument("dir"); p.add_argument("--id", required=True); p.add_argument("message")
    p.add_argument("--minutes", type=float, default=30); p.add_argument("--out"); p.set_defaults(f=cmd_steer)
    p.add_argument("--keep-scratch", action="store_true", help="retain this worker's .tmp/<id>/ scratch folder")
    p = sp.add_parser("backend-args", help="print shell-quoted provider flags (no keys)")
    p.add_argument("backend", choices=BACKENDS)
    p = sp.add_parser("backend-order", help="print the backends to try, in order, that have a key (this PC's order "
                                            "unless dir has its own codex_backends)")
    p.add_argument("dir", nargs="?")
    sp.add_parser("codex-exe", help="print the Codex CLI a worker would run (the highest version on this PC)")
    p = sp.add_parser("agy-accounts", help="Gemini worker accounts: which are signed in")
    p.add_argument("--refresh", action="store_true")
    p = sp.add_parser("quota", help="both worker subscriptions' weekly quota and which worker (GPT or Neon) workers=auto "
                                    "would pick now")
    p.add_argument("dir", nargs="?", default=".")
    p = sp.choices["run"]
    p.add_argument("--backend", choices=BACKENDS, help="start at this backend for this launch")
    p.add_argument("--skills", help="Gemini skill names (comma list, all, none, or brief names by default)")
    p.add_argument("--mcp", help="Codex and Gemini workers: MCP servers to keep, by name (comma list); none are loaded by "
                                 "default; `all` loads every configured one. MARATHON_AGY_MCP sets the default")
    a = ap.parse_args()
    if a.cmd == "agy-accounts":
        for acc in agy_accounts():
            try:
                agy_home(acc)
                who = agy_account_email(acc) or "not signed in"
            except (RuntimeError, OSError, subprocess.SubprocessError) as e:
                who = f"unavailable: {e}"
            print(f"{acc:<10} {who}  ({agy_home(acc)})")
        return
    if a.cmd == "quota":
        d = Path(a.dir).resolve()
        if (d / "STATE.md").is_file() and m.only_agent(m.read_state(d)[0]):
            raise SystemExit("Automatic quota selection is disabled in single-platform projects")
        pick, why = auto_pick(d, fresh=True)
        print("\n".join(why.split(" · ")) + f"\npick: {pick}")
        return
    if a.cmd == "backend-args":
        print(shlex.join(backend_args(a.backend)))
        return
    if a.cmd == "codex-exe":
        print(codex_exe())
        return
    if a.cmd == "backend-order":
        order = backend_order(Path(a.dir).resolve()) if a.dir else m.run_value({}, "codex_backends").split(",")
        print(" ".join(b for b in order if b == "subscription" or backend_key(b)))
        return
    if a.cmd == "run" and a.cls == "gate" and not a.sha:
        ap.error("--sha is required for --class gate")
    if not re.fullmatch(r"[\w-]+", a.id):
        ap.error("--id must be a filename component (letters, digits, underscores or hyphens; no dots)")
    if os.environ.get("MARATHON_NORMAL_PRIORITY") != "1":  # a worker that measures fps or timing opts out (lessons)
        lower_priority()  # below-normal before codex starts, so codex and every child inherit it
    a.f(a)


if __name__ == "__main__":
    main()
