#!/usr/bin/env python3
"""Deliverables for a progress report: every live link and output file of a project, newest version, checked.

A project lists them in STATE.md under "## Deliverables", one per line:  - <name> · <url or path>
A path may be relative to the project, absolute, a folder, or a glob (renders/cut-v*.mp4 picks the newest match),
so the report always points at the latest version without anyone updating the line.
STATE front matter `link:` counts as one more deliverable. With nothing recorded, the newest output files
found by a scan are listed and marked as found, not recorded.

  deliverables.py <dir>                      lines to paste under 成品 / Deliverables (markdown links)
  deliverables.py <dir> --json               the same as data (the detailed report page uses it)
  deliverables.py <dir> --add "<name>" <url-or-path>
  deliverables.py <dir> --remove "<name>"
Links are relative to the current folder when the file is inside it (run from the session's working folder),
absolute otherwise. A marathon project is updated through marathon.py deliver, so its STATE journal stays intact.
"""
from __future__ import annotations

import argparse, datetime as dt, glob, json, os, re, subprocess, sys, urllib.request
from pathlib import Path

SECTION = "Deliverables"
OUTPUT_EXT = {".mp4", ".mov", ".webm", ".mkv", ".mp3", ".wav", ".m4a", ".pdf", ".docx", ".pptx", ".xlsx", ".epub",
              ".zip", ".apk", ".ipa", ".html"}
SKIP_DIRS = {".git", "node_modules", ".tmp", "tmp", "temp", "audits", "__pycache__", ".venv", "venv", ".next", "cache",
             ".cache", "tests", "test", "fixtures", "kit", "vendor", "third_party", "site-packages", "baseline"}
SCAN_DEPTH, SCAN_CAP, SCAN_TOP = 4, 30000, 3


# ---------- STATE.md section ----------
def _split(text: str) -> tuple[str, str, str]:
    """(before, section lines, after) for '## Deliverables'; section '' when absent."""
    text = text.replace("\r\n", "\n")
    m = re.search(rf"^## {SECTION}[ \t]*\n", text, re.M)
    if not m:
        return text, "", ""
    rest = text[m.end():]
    end = re.search(r"^## ", rest, re.M)
    return text[:m.end()], rest[:end.start()] if end else rest, rest[end.start():] if end else ""


def parse(text: str) -> list[tuple[str, str]]:
    out = []
    for line in _split(text)[1].splitlines():
        line = line.strip()
        if line.startswith("- ") and " · " in line:
            name, target = (x.strip().strip("`") for x in line[2:].rsplit(" · ", 1))
            if name and target:
                out.append((name, target))
    return out


def upsert(text: str, name: str, target: str | None) -> str:
    """Add or replace the line for name (target None removes it); creates the section after the front matter's
    first heading block when missing."""
    head, sec, tail = _split(text)
    lines = [l for l in sec.splitlines() if l.strip() and not (l.strip().startswith("- ") and " · " in l
                                                                and l.strip()[2:].rsplit(" · ", 1)[0].strip() == name)]
    if target:
        lines.append(f"- {name} · {target}")
    block = "".join(l + "\n" for l in lines)
    if sec or head != text.replace("\r\n", "\n"):
        return head + block + ("\n" + tail.lstrip("\n") if tail else "")
    body = text.replace("\r\n", "\n").rstrip("\n")
    nxt = re.search(r"^## ", body, re.M)   # first section: right before the first "## " so it sits near the top
    new = f"## {SECTION}\n{block}\n"
    return (body[:nxt.start()] + new + body[nxt.start():] + "\n") if nxt else (body + "\n\n" + new)


def front(text: str) -> dict:
    m = re.match(r"^﻿?---\n(.*?)\n---", text.replace("\r\n", "\n"), re.S)
    fm = {}
    for line in (m.group(1).splitlines() if m else []):
        if ":" in line:
            k, v = line.split(":", 1)
            fm[k.strip()] = v.strip().strip('"').strip("'")
    return fm


# ---------- resolving ----------
def _when(ts: float) -> tuple[str, str]:
    t = dt.datetime.fromtimestamp(ts)
    s = (dt.datetime.now() - t).total_seconds()
    ago = f"{s / 60:.0f} min" if s < 3600 else f"{s / 3600:.0f} h" if s < 172800 else f"{s / 86400:.0f} d"
    return t.isoformat(timespec="minutes"), ago


def _size(n: int) -> str:
    return f"{n / 1e6:.0f} MB" if n >= 1e7 else f"{n / 1e6:.1f} MB" if n >= 1e6 else f"{n / 1e3:.0f} KB"


def url_status(url: str) -> tuple[str, bool]:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "progress-report"})
        with urllib.request.urlopen(req, timeout=8) as r:
            return f"HTTP {r.status}", True
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return f"HTTP {e.code} (password page)", True
        return f"HTTP {e.code}", False
    except Exception as e:  # noqa: BLE001 - any network failure is "not reachable"
        return f"not reachable ({type(e).__name__})", False


def resolve(project: Path, name: str, target: str, live: bool = True, known: dict | None = None) -> dict:
    it = {"name": name, "target": target}
    if re.match(r"^https?://", target, re.I):
        it["kind"] = "url"; it["href"] = target
        if known and target in known:
            it["status"], it["ok"] = known[target]
        elif live:
            it["status"], it["ok"] = url_status(target)
        else:
            it["status"], it["ok"] = "not checked", True
        return it
    raw = os.path.expandvars(os.path.expanduser(target))
    base = Path(raw) if Path(raw).is_absolute() else project / raw
    if any(c in raw for c in "*?["):
        hits = [Path(p) for p in glob.glob(str(base), recursive=True) if Path(p).is_file()]
        if not hits:
            return {**it, "kind": "missing", "ok": False, "status": "no file matches"}
        hits.sort(key=lambda p: p.stat().st_mtime)
        p = hits[-1]
        it["note"] = f"newest of {len(hits)}" if len(hits) > 1 else ""
    else:
        p = base
    if not p.exists():
        return {**it, "kind": "missing", "ok": False, "status": "missing", "path": as_written(os.path.abspath(p))}
    it["path"] = as_written(os.path.abspath(p))
    if p.is_dir():
        files = [f for f in p.rglob("*") if f.is_file()][:5000]
        newest = max((f.stat().st_mtime for f in files), default=p.stat().st_mtime)
        it.update(kind="dir", status=f"{len(files)} files", ok=True)
        it["updated"], it["ago"] = _when(newest)
        return it
    st = p.stat()
    it.update(kind="file", status=_size(st.st_size), ok=st.st_size > 0)
    it["updated"], it["ago"] = _when(st.st_mtime)
    if not st.st_size:
        it["status"] = "empty file"
    return it


def scan(project: Path, with_html: bool) -> list[Path]:
    found, seen = [], 0
    root_depth = len(project.parts)
    for dirpath, dirs, files in os.walk(project):
        dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS and not d.startswith(".")]
        if len(Path(dirpath).parts) - root_depth >= SCAN_DEPTH:
            dirs[:] = []
        for f in files:
            seen += 1
            ext = os.path.splitext(f)[1].lower()
            if ext in OUTPUT_EXT and (with_html or ext != ".html"):
                p = Path(dirpath) / f
                try:
                    if p.stat().st_size > 0:
                        found.append(p)
                except OSError:
                    pass
        if seen > SCAN_CAP:
            break
    found.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return found[:SCAN_TOP]


def collect(project: Path, live: bool = True, known: dict | None = None) -> tuple[list[dict], list[str]]:
    """Every deliverable with its newest version and a check; flags for missing or unreachable ones."""
    project = project.resolve()
    st = project / "STATE.md"
    text = st.read_text(encoding="utf-8-sig") if st.exists() else ""
    fm, recorded = front(text), parse(text)
    items = [resolve(project, n, t, live, known) for n, t in recorded]
    link = fm.get("link", "")
    if link and not any(i["target"].rstrip("/") == link.rstrip("/") for i in items):
        items.insert(0, {**resolve(project, "Live link", link, live, known), "source": "link"})
    if not recorded:
        for p in scan(project, with_html=not link):
            it = resolve(project, p.name, str(p), live)
            it["found"] = True
            items.append(it)
    flags = [f"deliverable {i['name']}: {i['status']}" + (f" ({i['target']})" if i["kind"] != "url" else f" ({i['href']})")
             for i in items if not i.get("ok")]
    if not recorded and not link and any(i.get("found") for i in items) and fm.get("status") in ("running", "paused", "done"):
        flags.append("output files exist but no deliverables are recorded in STATE: record each live link and output file with "
                     "`marathon.py deliver <dir> \"<name>\" <url or path>` (a glob keeps pointing at the newest file)")
    return items, flags


# ---------- output ----------
_SUBST: dict[str, str] | None = None


def as_written(path: str) -> str:
    """Undo Path.resolve() on a subst drive (a drive letter mapped onto another drive): show the drive the user works in."""
    global _SUBST
    if _SUBST is None:
        _SUBST = {}
        if os.name == "nt":
            for letter in "DEFGHIJKLMNOPQRSTUVWXYZ":
                root = f"{letter}:\\"
                if os.path.exists(root):
                    real = os.path.realpath(root)
                    if real.rstrip("\\").lower() != root.rstrip("\\").lower():
                        _SUBST[real.rstrip("\\").lower()] = root.rstrip("\\")
    low = path.lower()
    for real, drive in sorted(_SUBST.items(), key=lambda kv: -len(kv[0])):
        if low == real or low.startswith(real + "\\") or low.startswith(real + "/"):
            return drive + path[len(real):]
    return path


def href(path: str, cwd: Path | None = None) -> str:
    p = Path(as_written(path))
    cwd = Path(as_written(os.path.abspath(cwd or Path.cwd())))
    try:
        h = Path(os.path.relpath(p, cwd)).as_posix() if os.path.commonpath([str(p).lower(), str(cwd).lower()]) == str(cwd).lower() else p.as_posix()
    except ValueError:   # different drives
        h = p.as_posix()
    return f"<{h}>" if " " in h else h


def md_line(it: dict, cwd: Path | None = None) -> str:
    if it["kind"] == "url":
        link = f"[{it['name']}]({it['href']})"
        meta = [it["status"]]
    elif it["kind"] == "missing":
        return f"⚠ {it['name']} · {it['target']} · {it['status']}"
    else:
        shown = Path(it["path"]).name + ("/" if it["kind"] == "dir" else "")
        label = it["name"] if it["name"] == Path(it["path"]).name else f"{it['name']} · {shown}"
        link = f"[{label}]({href(it['path'], cwd)})"
        meta = [f"{it['updated'][5:16].replace('T', ' ')} ({it['ago']} ago)", it["status"]] + ([it["note"]] if it.get("note") else [])
    if it.get("found"):
        meta.append("found by scan, not recorded")
    return ("⚠ " if not it.get("ok") else "") + link + " · " + " · ".join(m for m in meta if m)


def lines(project: Path, live: bool = True, known: dict | None = None, cwd: Path | None = None) -> tuple[list[str], list[str]]:
    items, flags = collect(project, live, known)
    return ([md_line(i, cwd) for i in items] or ["(none recorded and no output files found)"]), flags


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dir", type=Path)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-live", action="store_true", help="skip the HTTP check of links")
    ap.add_argument("--cwd", type=Path, help="folder the markdown links are relative to (default: the current folder)")
    ap.add_argument("--add", nargs=2, metavar=("NAME", "TARGET"))
    ap.add_argument("--remove", metavar="NAME")
    a = ap.parse_args()
    d = a.dir.resolve()
    if a.add or a.remove:
        st = d / "STATE.md"
        text = st.read_text(encoding="utf-8-sig") if st.exists() else f"# {d.name}: state\n"
        fm = front(text)
        if fm.get("status") and fm.get("phase"):   # marathon STATE: go through its journaled writer
            mar = Path(__file__).resolve().parents[2] / "marathon" / "scripts" / "marathon.py"
            args = ["deliver", str(d), *(a.add if a.add else [a.remove, "--remove"])]
            raise SystemExit(subprocess.run([sys.executable, str(mar), *args]).returncode)
        name, target = (a.add[0], a.add[1]) if a.add else (a.remove, None)
        st.write_text(upsert(text, name, target), encoding="utf-8", newline="\n")
        print(f"STATE.md {SECTION}: {'set ' + name + ' · ' + target if target else 'removed ' + name}")
        return
    if a.json:
        items, flags = collect(d, not a.no_live)
        print(json.dumps({"items": items, "flags": flags}, ensure_ascii=False, indent=1))
        return
    out, flags = lines(d, not a.no_live, cwd=a.cwd)
    print("DELIVERABLES (list every one under 成品 / Deliverables, as printed):")
    for l in out:
        print("  " + l)
    for f in flags:
        print("⚠ " + f)


if __name__ == "__main__":
    main()
