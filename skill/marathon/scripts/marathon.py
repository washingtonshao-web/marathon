#!/usr/bin/env python
"""Marathon project helper. Standard library only (contact_sheet.py needs Pillow).

Lifecycle: init -> intake -> set --status running --reason R -> paused | blocked | done.
Use COMMAND --help for syntax. status without a directory lists projects;
status --report gives the progress fact sheet. status/usage --full retain detailed output.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import glob
import functools
import html
import importlib.util
import hashlib
import unicodedata
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
import uuid
from pathlib import Path

def _no_console() -> bool:
    try:
        import ctypes
        return not ctypes.windll.kernel32.GetConsoleCP()
    except (AttributeError, OSError):
        return False


# CREATE_NO_WINDOW only when this process has no console (pythonw, detached): a child would otherwise flash a new
# one. With a console (even a hidden one) children share it and keep its code page (65001), so Chinese output survives.
NO_WINDOW = 0x08000000 if os.name == "nt" and _no_console() else 0

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SKILL = Path(__file__).resolve().parent.parent
HOME = Path(os.environ.get("MARATHON_CLAUDE_HOME") or Path.home() / ".claude")  # override for tests
REGISTRY = HOME / "marathon" / "active"
STATUSES = ("intake", "running", "paused", "blocked", "done")
SETTABLE = {"plateau_round", "auto_resume", "ledger_through", "phase", "progress", "targets_met", "next", "changed", "link", "mode", "budget_hours", "gate_round", "last_score",
            "metrics", "resources", "workers", "worker_fallback", "profile", "lead_style", "rotate_at", "gate", "astra_wait",
            "summary_words", "astra_pending", "ask_wait", "codex_backends", "direction", "plateau_review", "max_gates"}
DEFAULT_PASS_TOTAL, DEFAULT_FLOOR, PLATEAU_GAIN, PLATEAU_ROUNDS = 85.0, 8.0, 3.0, 3
# Gates are for the moments that matter (the user, 2026-12-12): one on the first complete version and one before delivery.
# A fix is confirmed by a fix check (one worker, FIXED / NOT FIXED per listed problem), not by another gate. Beyond
# MAX_GATES scored gates a project needs the user's word: `set <dir> max_gates=N`.
MAX_GATES = 3
BUDGET_GRACE = 0.2  # finish the current step only
BIG_LEFT_MB = 1024
BIG_FILE_MB = 100
FIX_SHIP = "FIX THEN SHIP"
# Report-only profiles (paper.json, 2026-11-23): scores, majors, USE and the user's score are reference only; the gate
# passes on critical = 0 and every G row (init --format paper writes the profile's hard checks as G rows) met. One stop
# rule: stop when the reviewers' mean `publishable` gains less than STOP_GAIN (of 10) over the previous scored round, or
# after max_rounds rounds, the final gate included. Without a publishable key the total / 10 stands in. A blind panel's
# "rank unchanged" condition is the lead's to record.
STOP_GAIN, DEFAULT_MAX_ROUNDS, STOP_KEY, RO_DONE = 1.0, 3, "publishable", "DELIVER (report-only)"
STOP_RULE = ("Stop when the mean `publishable` score of the reviewers gains less than 1.0 (of 10) over the previous scored "
             "round, or after max_rounds (default 3; the final gate counts within them); when the project ran a blind "
             "panel, also require its rank to be unchanged.")
STOP_RULE_ZH = ("评审的 publishable 均分比上一轮有分数的一轮涨不到 1.0 分（10 分制）就停，或用满 max_rounds 轮（默认 3 轮，"
                "最终评审也算在内）；项目做过盲测时，还要盲测排名不变才停")
SCORING_DIR = Path(__file__).resolve().parent.parent / "templates" / "scoring"  # user-chosen profiles per Format


def scoring_profile(fmt: str | None) -> dict | None:
    """The user's scoring profile for a CHARTER `Format:` (talk, report, tool, film, game, paper), or None when there is none."""
    p = SCORING_DIR / f"{fmt}.json" if fmt and re.fullmatch(r"[a-z]+", fmt) else None
    return json.loads(p.read_text(encoding="utf-8")) if p and p.exists() else None


def pass_a_key(p: dict) -> str:
    """The key the reviewer scores first from a cold read (share_ready; publishable for paper)."""
    ids = [k["id"] for k in p["keys"]]
    return "share_ready" if "share_ready" in ids else p.get("pass_a") or ids[0]


def report_only_rounds(text: str) -> int | None:
    """max_rounds when a CHARTER's scores are report-only (a REPORT_ONLY line, PASS_TOTAL: none, or a report_only
    profile bound by Format:), else None."""
    m_ = re.search(r"^REPORT_ONLY:[ \t]*(.*)$", text, re.M)
    if m_:
        n = re.search(r"max_rounds\s*=\s*(\d+)", m_.group(1))
        return int(n.group(1)) if n else DEFAULT_MAX_ROUNDS
    fmt = re.search(r"^Format:\s*([a-z]+)", text, re.M)
    prof = scoring_profile(fmt.group(1)) if fmt else None
    if prof and prof.get("report_only"):
        return int(prof.get("max_rounds") or DEFAULT_MAX_ROUNDS)
    if re.search(r"^PASS_TOTAL:[ \t]*(none|null|-)[ \t]*$", text, re.M | re.I):
        return DEFAULT_MAX_ROUNDS
    return None


def profile_rubric(p: dict) -> str:
    keys = p["keys"]
    lines = ["RUBRIC: " + ", ".join(f"{k['id']}={k['weight']:g}" for k in keys)]
    floors = [k for k in keys if k["floor_pct"] / 10 != DEFAULT_FLOOR]
    if floors:
        lines.append("FLOOR: " + ", ".join(f"{k['id']}={k['floor_pct'] / 10:g}" for k in floors))
    if p.get("report_only") or p.get("pass_total") is None:
        lines.append(f"REPORT_ONLY: max_rounds={int(p.get('max_rounds') or DEFAULT_MAX_ROUNDS)}")
    elif p["pass_total"] != DEFAULT_PASS_TOTAL:
        lines.append(f"PASS_TOTAL: {p['pass_total']:g}")
    return "\n".join(lines)


def profile_card(p: dict) -> str:
    """The scoring card every worker brief carries, so builders know how they will be scored."""
    label = {k["id"]: k["label"] for k in p["keys"]}
    top = sorted(p["keys"], key=lambda k: -k["weight"])[:3]
    ro = p.get("report_only") or p.get("pass_total") is None
    out = [f"## Scoring card (copy into every worker brief; from templates/scoring/{p['format']}.json)",
           ("你的作品会这样被打分：总分只报告，不设及格线，各项比例只作参考；交付看硬性检查和停止规则。" if ro else
            f"你的作品会这样被打分：及格 {p['pass_total']:g} 分；任何一项低于它满分的规定比例都不能通过。"), "最看重："]
    out += [f"{i}. {k['label']}（{k['weight']:g} 分，{'参考' if ro else '底线'} {k['floor_pct']}%）：{k['full_marks']}"
            for i, k in enumerate(top, 1)]
    if ro:
        out.append("硬性检查（不满足就不交付）：")
        out += [f"- {h}" for h in p.get("hard_checks") or ["严重问题为 0"]]
        out.append("停止规则：" + (p.get("stop_rule") or STOP_RULE_ZH) + f"（本项目 max_rounds = {int(p.get('max_rounds') or DEFAULT_MAX_ROUNDS)}）")
        out.append(f"结果：停止时严重问题为 0、G 行全部达标 → {RO_DONE}，交付总结列出未解决的 major 问题和用户评分")
    if p["caps"]:
        top_key = pass_a_key(p)
        free = "“愿意拿给…”" if top_key == "share_ready" else f"“{label[top_key]}”"
        out.append(f"会被扣分（该项最多拿到的比例；同一项只按最低的一条封顶，不累加；{free}不受封顶）：")
        for c in p["caps"]:
            cap = "ai_tells.py 建议的分" if c["max_pct"] == "ai_tells" else f"{c['max_pct']}%"
            out.append(f"- {c['text']} → {label.get(c['key'], '对应项')} 最多 {cap}：{c['note']}")
    out.append("评审流程：")
    out += [f"- {s}" for s in p["steps"]]
    return "\n".join(out) + "\n"


GITIGNORE = [".tmp/", "research/raw/", "node_modules/", "__pycache__/", "*.bam", "*.bai", "*.cram", "*.crai", "*.fastq.gz", "*.fq.gz", "*.vcf.gz"]
CSV_FIELDS = ["round", "date", "reviewers", "artifact", "total", "critical", "major", "result", "dims", "hours", "rubric", "carried", "use", "stop_mean"]
DIRECTION_AT = 0.15  # share of the budget after which the lead shows the user a preview and asks about direction (gate.md)
FORECAST_FIELDS = ["date", "after_round", "hours", "next", "end", "chance"]
OVERVIEW_GLOBS = [str(root / "*" / "STATE.md") for root in ([Path(os.environ["MARATHON_REPOS_ROOT"])] if os.environ.get("MARATHON_REPOS_ROOT") else [Path.home() / "repos", Path.cwd().parent])]
# Worker models the user can name (decided 2026-10-19): Codex models run high unless an effort is given ("astra-xhigh");
# "sonnet" / "opus" mean the current Claude models. Default workers: auto (Astra medium or Neon per task, AUTO_WORKERS); fallback chain: sol, then sonnet.
# 2026-11-19: GPT ids come from an optional models/roles.json (roles astra / sol / luna), so a new release is a one-line
# change there. 2026-12-07: the version-free name "sol" is the only one shown; "sol61" (named when Sol was 6.1) is a
# legacy alias read from old STATE files and shown as "sol". ROLES_FALLBACK is the last resort for a copy without
# roles.json: nothing reads it when the file is there, so its ids may lag a release (2026-12-12).
ROLES_FALLBACK = {"astra": ("gpt-6.3-astra", "high"), "sol": ("gpt-6.3-astra", "high"), "luna": ("gpt-6-luna", "high"),
                  "opus": ("opus", "high"), "sonnet": ("claude-sonnet-5-5", "high"),
                  "fable": ("claude-fable-5-2", "high"), "neon": ("gemini-4-neon", "high")}


def roles_file() -> dict:
    """The first readable models/roles.json on role_models' search path, whole (roles, aliases, families); {} when none.
    MARATHON_ROLES_FILE names the one file to read instead (tests)."""
    named = os.environ.get("MARATHON_ROLES_FILE")
    for p in [Path(named)] if named else [d / "models" / "roles.json" for d in
                                          [*Path(__file__).resolve().parents, Path.home() / ".claude", Path.home() / ".codex"]]:
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(doc["roles"], dict):
                return doc
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return {}


def role_models() -> dict[str, str]:
    """Role -> model id from models/roles.json (a parent folder, ~/.claude/models or ~/.codex/models), else ROLES_FALLBACK."""
    out = {k: v[0] for k, v in ROLES_FALLBACK.items()}
    roles = roles_file().get("roles", {})
    return out | {k: r["model"] for k, r in roles.items() if isinstance(r, dict) and isinstance(r.get("model"), str)}


def previous_model(model: str) -> str:
    """The id a role used before `model`, when `model` is a role's current model: the newest older id of the same family
    ("families" patterns) among the roles.json aliases that end at it; from an optional models/roles.json.
    '' when there is none. For a backend that does not offer a new release yet (codex_worker.py)."""
    doc = roles_file()
    if model not in {r.get("model") for r in doc.get("roles", {}).values() if isinstance(r, dict)}:
        return ""
    aliases = doc.get("aliases") or {}

    def target(key):   # aliases may chain
        seen = set()
        while key in aliases and key not in seen:
            seen.add(key)
            key = aliases[key]
        return key

    def version(mid, pattern):
        g = re.match(pattern, mid or "")
        return tuple(int(x) for x in g.group(1).split(".")) if g else None

    older = []
    for pattern in (doc.get("families") or {}).values():
        if (cur := version(model, pattern)) is not None:
            older += [(v, k) for k in aliases if (v := version(k, pattern)) is not None and v < cur and target(k) == model]
    return max(older)[1] if older else ""


ROLE_MODEL = role_models()
# The CLI follows the opus alias. Use the current catalog for its requested label.
# A standalone copy without a catalog knows the family only. Historical IDs are parsed by model_name.
_opus = re.fullmatch(r"claude-opus-(\d+(?:-\d+)?)", ROLE_MODEL["opus"])
OPUS_NAME = "Opus " + _opus[1].replace("-", ".") if _opus else "Opus"
# Efforts are marathon's own (high for every Codex worker), not roles.json's defaultEffort.
# Legacy Sol worker requests use Astra high. Historical ledger entries retain their original model IDs.
MODEL_ALIASES = {"astra": ("codex", ROLE_MODEL["astra"], "high"), "sol": ("codex", ROLE_MODEL["astra"], "high"),
                 "sol61": ("codex", ROLE_MODEL["astra"], "high"), "luna": ("codex", ROLE_MODEL["luna"], "high"),
                 "sonnet": ("claude", "sonnet", ""), "opus": ("claude", "opus", ""), "fable": ("claude", "fable", ""),
                 "haiku": ("claude", "haiku", ""),
                 # Gemini 4 Neon through the Antigravity CLI (agy), on this computer's own Google sign-in.
                 "neon": ("agy", ROLE_MODEL["neon"], "high")}
SPOKEN = {"sol61": "sol", "6.1 sol": "sol", "6.1sol": "sol", "gpt-6.1-sol": "sol", "6.1 " + "sonnet": "sol", "sol 6.1": "sol",
          "6.2 sol": "sol", "6.2sol": "sol", "sol 6.2": "sol", "6.2 sonnet": "sol",
          "gpt-6-astra": "astra", "gpt-6-sol": "sol", "gpt-6-luna": "luna", "sonnet 5.5": "sonnet"}
SPOKEN.update({ROLE_MODEL["sol"]: "sol", ROLE_MODEL["astra"]: "astra", ROLE_MODEL["luna"]: "luna", ROLE_MODEL["neon"]: "neon",
               "neon 4": "neon", "neon4": "neon", "neo": "neon", "gemini": "neon", "gemini 4": "neon", "gemini 4 neon": "neon",
               "gemini-4-neon": "neon", "gemini neon": "neon"})
CODEX_BACKENDS = ("subscription", "api")
DEFAULT_CODEX_BACKENDS = "subscription"
SPOKEN.update({"api": "api", "subscription": "subscription", "订阅": "subscription", "local": "subscription", "本地": "subscription"})
# This PC's order for every project without its own codex_backends; `marathon.py backends <first>` writes it (2026-11-09).
BACKENDS_FILE = HOME / "codex-backends.txt"
BACKEND_PRESETS = {"subscription": "subscription,api", "api": "api,subscription"}
DEFAULT_WORKERS, DEFAULT_FALLBACK = "astra", "astra,sonnet"   # was sol, astra,sonnet: Sol's place is Astra's (2026-12-14)
# Auto selects between the available subscriptions by unused quota.
AUTO_WORKERS, AUTO_PAIR = "auto", ("neon", "astra-medium")
# Explicit single-platform modes use fresh sessions, including for intermediate reviews.
# profile -> (agent, reviewer, primary worker, fallback)
SINGLE_PLATFORM = {
    "codex-only": ("codex", "astra", "astra-medium", "astra"),
    "claude-only": ("claude", "fable", "sonnet", "opus"),
    "gemini-only": ("agy", "neon", "neon", "none"),
}
SINGLE_GATES = tuple(f"{r}+{r}" for _, r, _, _ in SINGLE_PLATFORM.values())
GATES = ("fable+astra", "fable", "sonnet+astra", "opus+astra", "opus") + SINGLE_GATES
DEFAULT_GATE = "fable+astra"
GATE_REVIEWER = {"fable": "Fable 5.2 high", "opus": OPUS_NAME + " xhigh", "sonnet": "Sonnet 5.5 xhigh"}


def gate_claude(gate: str) -> str:
    """The Claude reviewer model of a gate setting: 'fable' / 'opus' / 'sonnet'."""
    return (gate or DEFAULT_GATE).split("+")[0]
PROFILES = {
    "classic": {"name": "Classic", "about": "the lead also does hands-on work; Opus/Sonnet workers; Fable gate (Opus until 2026-11-12), Astra at the final gate. Uses the most Claude quota: workers are ~89% of Claude tokens in a run",
                "keys": {"profile": "classic", "lead_style": "hands-on", "rotate_at": "0", "workers": "opus", "worker_fallback": "sonnet",
                         "gate": "fable", "astra_wait": "0", "summary_words": "300"}},
    "claude": {"name": "All Claude", "about": "legacy Sonnet workers, Fable reviews, final adds Astra or a documented second Fable review",
               "keys": {"profile": "claude", "lead_style": "thin", "rotate_at": "300", "workers": "sonnet", "worker_fallback": "opus",
                        "gate": "fable", "astra_wait": "0", "summary_words": "300"}},
    "codex": {"name": "Codex workers", "about": "default: thin lead (Claude or Codex host), each task to GPT Astra medium or Gemini 4 Neon high, whichever subscription would waste more quota at its reset (Astra high, then Sonnet as fallbacks), Fable + Astra gate",
              "keys": {"profile": "codex", "lead_style": "thin", "rotate_at": "300", "workers": AUTO_WORKERS, "worker_fallback": "astra,sonnet",
                       "gate": "fable+astra", "astra_wait": "10", "summary_words": "300"}},
    # Gemini 4 Neon high workers on this computer's Google sign-in (agy),
    # falling back to the Codex chain. Gates stay Fable + Astra: neither built the work.
    "gemini": {"name": "Gemini workers", "about": "thin lead, Gemini 4 Neon high workers (your Google subscription through agy) → Astra → Sonnet, Fable + Astra gate",
               "keys": {"profile": "gemini", "lead_style": "thin", "rotate_at": "300", "workers": "neon", "worker_fallback": "astra,sonnet",
                        "gate": "fable+astra", "astra_wait": "10", "summary_words": "300"}},
}
for _profile, (_agent, _reviewer, _worker, _fallback) in SINGLE_PLATFORM.items():
    PROFILES[_profile] = {
        "name": _profile.split("-")[0].title() + " only",
        "about": f"{_worker} workers, two fresh independent reviews ({_reviewer}-a and {_reviewer}-b) every round",
        "keys": {"profile": _profile, "lead_style": "thin", "rotate_at": "0", "workers": _worker,
                 "worker_fallback": _fallback, "gate": f"{_reviewer}+{_reviewer}", "astra_wait": "0", "summary_words": "300"},
    }
DEFAULT_PROFILE = "codex"
LEGACY_PROFILE = "classic"
RUN_KEYS = {"profile", "lead_style", "rotate_at", "workers", "worker_fallback", "gate", "astra_wait", "summary_words", "mode", "codex_backends"}
SPOKEN_PROFILES = {"经典": "classic", "原来": "classic", "全 claude": "claude", "全claude": "claude", "全 " + "cloud": "claude",
                   "codex 工人": "codex", "codex": "codex", "sol/neon 工人": "codex", "astra/neon 工人": "codex", "默认": "codex", "默认模式": "codex", "主 codex": "codex", "主codex": "codex", "codex-lead": "codex",
                   "gemini": "gemini", "gemini 工人": "gemini", "gemini 模式": "gemini", "neon": "gemini", "neon 模式": "gemini"}


def run_value(fm: dict, key: str) -> str:
    """Explicit STATE settings win; projects predating profiles retain classic behaviour."""
    profile = "codex" if fm.get("profile") == "codex-lead" else fm.get("profile") or LEGACY_PROFILE
    if key == "profile":
        return profile
    if key in fm and (fm[key] or key == "worker_fallback"):
        return "" if key == "worker_fallback" and fm[key].strip().lower() == "none" else fm[key]
    if key == "codex_backends":
        return saved_backends() or ("api,subscription" if os.environ.get("MARATHON_API_BASE_URL") and os.environ.get("MARATHON_API_KEY") else DEFAULT_CODEX_BACKENDS)
    prof = PROFILES.get(profile, PROFILES[LEGACY_PROFILE])
    value = prof["keys"].get(key, "")
    return "" if key == "worker_fallback" and value == "none" else value


def only_agent(fm: dict) -> str | None:
    spec = SINGLE_PLATFORM.get(run_value(fm, "profile"))
    return spec[0] if spec else None


def only_reviewers(fm: dict) -> tuple[str, ...]:
    spec = SINGLE_PLATFORM.get(run_value(fm, "profile"))
    return (spec[1] + "-a", spec[1] + "-b") if spec else ()


def check_platform(fm: dict, agent: str, model: str = "") -> None:
    """Validate both the requested runner and the model (including full IDs in the ledger)."""
    required = only_agent(fm)
    if not required:
        return
    agent = (agent or "").lower().strip()
    agent = {"gemini": "agy", "gpt": "codex"}.get(agent, agent)
    if agent != required:
        raise SystemExit(f"{fm['profile']} requires agent={required}, got {agent or 'no agent'}")
    if model:
        name = model.strip().lower()
        family = next((kind for kind, prefix in (("agy", "gemini-"), ("codex", "gpt-"), ("claude", "claude-"))
                       if name.startswith(prefix)), None)
        if not family:
            family = resolve_model(name)[0]
        if family != required:
            raise SystemExit(f"{fm['profile']} does not allow model={model}")


def validate_platform(fm: dict) -> None:
    profile, gate = run_value(fm, "profile"), run_value(fm, "gate")
    if profile not in PROFILES:
        raise SystemExit(f"unknown profile {profile!r}; choose one of {', '.join(PROFILES)}")
    if not only_agent(fm):
        if gate in SINGLE_GATES:
            raise SystemExit(f"gate={gate} requires the corresponding single-platform profile")
        return
    expected = PROFILES[profile]["keys"]["gate"]
    if gate != expected:
        raise SystemExit(f"{profile} requires gate={expected}")
    if run_value(fm, "astra_wait") != "0" or fm.get("astra_pending"):
        raise SystemExit(f"{profile} requires both reports each round, without a pending reviewer")
    if only_agent(fm) != "codex" and fm.get("codex_backends"):
        raise SystemExit(f"{profile} cannot use codex_backends")
    if auto_workers(fm):
        raise SystemExit(f"{profile} cannot use cross-platform workers=auto")
    for name in [run_value(fm, "workers"), *run_value(fm, "worker_fallback").split(",")]:
        if name.strip():
            agent, model, _ = resolve_model(worker_name(name.strip()))
            check_platform(fm, agent, model)


def spoken_backends(value: str) -> str:
    return ",".join(SPOKEN.get(n.strip().lower(), n.strip().lower()) for n in value.split(","))


def saved_backends() -> str:
    """This PC's order from BACKENDS_FILE; a missing or invalid file means the default."""
    try:
        value = BACKENDS_FILE.read_text(encoding="utf-8").strip()
        check_run_key("codex_backends", value)
        return value
    except (OSError, SystemExit):
        return ""


def cmd_backends(a) -> None:
    """One switch for every project on this PC: a single name puts it first (subscription / api), a comma list is the
    exact order, `default` removes the file. Projects with their own codex_backends in STATE.md keep it."""
    if a.order:
        value = a.order.strip()
        if value.lower() in ("default", "reset", "默认"):
            BACKENDS_FILE.unlink(missing_ok=True)
        else:
            value = spoken_backends(value)
            value = BACKEND_PRESETS.get(value, value)
            check_run_key("codex_backends", value)
            BACKENDS_FILE.parent.mkdir(parents=True, exist_ok=True)
            BACKENDS_FILE.write_text(value + "\n", encoding="utf-8")
    saved = saved_backends()
    names = {"subscription": "subscription", "api": "API"}
    order = saved or run_value({}, "codex_backends")
    print(f"codex_backends {order} ({' → '.join(names[n] for n in order.split(','))}; "
          f"{'set in ' + str(BACKENDS_FILE) if saved else 'default'})")


# Display names. Only the Claude names are a table: a GPT or Gemini id is named from its own text (nice_model), so an old
# ledger id and next month's release both read right with no entry here.
MODEL_NICE = {"sonnet": "Claude Sonnet 5.5", "opus": "Claude " + OPUS_NAME, "fable": "Claude Fable 5.2", "haiku": "Claude Haiku 5.5"}


def nice_model(model: str, default: str | None = None) -> str:
    """'gpt-6.1-sol' -> 'GPT-6.1-Sol', 'gemini-4-neon' -> 'Gemini 4 Neon', 'opus' -> the current Claude Opus name; any other
    text -> default (itself when no default is given)."""
    if model in MODEL_NICE:
        return MODEL_NICE[model]
    if (g := re.fullmatch(r"gpt-(\d+(?:\.\d+)?)-([a-z]+)", model or "")):
        return f"GPT-{g[1]}-{g[2].title()}"
    if (g := re.fullmatch(r"gemini-(\d+(?:\.\d+)?)-([a-z]+)", model or "")):
        return f"Gemini {g[1]} {g[2].title()}"
    return model if default is None else default


CODEX_LEAD = nice_model(MODEL_ALIASES["astra"][1]) + " high (Codex)"


def describe_model(name: str) -> str:
    agent, model, eff = resolve_model(name)
    return nice_model(model) + (f" {eff}" if eff else "")


def model_name(name: str, claude_prefix: bool = False) -> str:
    """Ledger, transcript or reviewer label -> display name: 'claude-opus-5-5' / 'opus-5.5-xhigh' / 'astra-high' / 'gpt-6.1-sol'."""
    n = (name or "").strip().lower()
    eff = re.search(r"(?:^|-)(low|medium|high|xhigh|max)(?:-|$)", n)
    eff = f" {eff.group(1)}" if eff else ""
    if re.fullmatch(r"(astra|neon|fable)-[ab]", n):
        return n.title()
    m = re.match(r"(?:claude-)?(opus|sonnet|haiku|fable)(?:-(\d+)[-.](\d+))?", n)
    if m:
        base = f"{m[1].title()} {m[2]}.{m[3]}" if m[2] else MODEL_NICE[m[1]].removeprefix("Claude ")
        return ("Claude " if claude_prefix else "") + base + eff
    m = re.match(r"gpt-(\d+(?:\.\d+)?)-([a-z]+)", n)
    if m:
        return f"GPT-{m[1]}-{m[2].title()}{eff}"
    m = re.match(r"gemini-(\d+(?:\.\d+)?)-([a-z]+)", n)
    if m:
        return f"Gemini {m[1]} {m[2].title()}{eff}"
    base = SPOKEN.get(n.split("-")[0], n.split("-")[0])
    return nice_model(MODEL_ALIASES[base][1], base) + eff if base in MODEL_ALIASES else (name or "?")


def requested_lead(fm: dict) -> str:
    agent = only_agent(fm)
    if agent:
        return {"codex": "Codex", "agy": "Gemini", "claude": "Claude Code"}[agent]
    return CODEX_LEAD if os.environ.get("CODEX_THREAD_ID") else MODEL_NICE["opus"]


def run_config(fm: dict, short: bool = False) -> list[str]:
    """The run's model and process settings, printed at kickoff, every wave and gate start, and after any change."""
    prof_key = run_value(fm, "profile") or DEFAULT_PROFILE
    prof = PROFILES.get(prof_key, PROFILES[DEFAULT_PROFILE])
    chain = worker_chain(fm)
    agent = only_agent(fm)
    lead = requested_lead(fm)
    backends = run_value(fm, "codex_backends") if agent in (None, "codex") else ""
    backend_note = f" · backends {backends}" if backends else ""
    lead = f"verified {fm['lead_verified']}" if fm.get("lead_verified") else f"requested {lead}"
    thin = run_value(fm, "lead_style") != "hands-on"
    gate = run_value(fm, "gate") or DEFAULT_GATE
    wait = int(run_value(fm, "astra_wait") or 0)
    if agent:
        gate_txt = " + ".join(only_reviewers(fm)) + " (two independent sessions every round)"
    else:
        gate_txt = GATE_REVIEWER[gate_claude(gate)] + (" + Astra high" if gate.endswith("+astra") else " (final adds Astra)")
    if not agent and gate.endswith("+astra"):
        gate_txt += f"; Astra late after {wait} min → go on with {gate.split('+')[0].title()}, merge Astra when it lands" if wait else "; always wait for Astra"
    lead_n = len(AUTO_PAIR) if auto_workers(fm) else 1   # auto: the first two are the choice, not a primary and its fallback
    workers = ((f"auto ({' or '.join(describe_model(n) for n in reversed(chain[:lead_n]))}, by quota)" if lead_n > 1 else describe_model(chain[0]))
               + (" → fallback " + " → ".join(describe_model(n) for n in chain[lead_n:]) if chain[lead_n:] else ""))
    notices = (["No profile chosen yet (older project): running as Classic. Use profile=codex to switch."]
               if "profile" not in fm else [])
    if fm.get("handoff_pending"):
        notices.append(f"handoff_pending={fm['handoff_pending']}: start the successor; the current lead remains armed until claim.")
    if short:
        return [f"⚙ {prof['name']} · lead {lead}{' thin' if thin else ' hands-on'} · workers requested {workers}{backend_note} · gate requested {gate_txt.split(';')[0]}"
                + (" · " + " · ".join(notices) if notices else "")]
    # rotate_at is legacy: a Claude lead no longer moves to a fresh session by itself (references/rotation.md, 2026-11-17)
    checkpoint = agent in ("agy", "codex") or (not agent and os.environ.get("CODEX_THREAD_ID"))
    checkpoint_host = "Gemini" if agent == "agy" else "Codex"
    rotation = (f"{checkpoint_host} checkpoint: handoff --save-only" if checkpoint else
                f"one session: Claude Code compacts it, marathon's hooks re-anchor it; Handoff block kept current past "
                f"{_hook_module().ANCHOR_MIN_K}k")
    return notices + [f"Run config · {prof['name']} (profile {prof_key})",
            f"- Lead: {lead}; {'thin' if thin else 'hands-on'}; {rotation}",
            f"- Workers requested: {workers}; summaries ≤{run_value(fm, 'summary_words') or 300} words",
            f"- Gate requested: {gate_txt}", *([f"- Codex backends: {backends}"] if backends else []), f"- Mode: {fm.get('mode', 'balanced')}"]


def resolve_model(name: str) -> tuple[str, str, str]:
    """'astra' / 'astra-xhigh' / '6.1 Sol' / 'sonnet' -> (agent, model, effort).
    A full versioned id ('gpt-6-astra') stays itself, so old ledger rows keep the model that ran; aliases follow roles.json."""
    n = name.strip().lower()
    if (m := re.fullmatch(r"gpt-\d+(?:\.\d+)?-(astra|sol|luna)", n)):
        return "codex", n, MODEL_ALIASES[m[1]][2]
    if (m := re.fullmatch(r"gemini-\d+(?:\.\d+)?-(neon)(?:-(low|medium|high|xhigh))?", n)):
        return "agy", n.removesuffix("-" + m[2]) if m[2] else n, m[2] or MODEL_ALIASES[m[1]][2]
    n = "opus" if re.fullmatch(r"opus \d+(?:\.\d+)?", n) else SPOKEN.get(n, n)
    base, _, effort = n.partition("-")
    if base not in MODEL_ALIASES or effort not in ("", "low", "medium", "high", "xhigh", "max"):
        raise SystemExit(f"unknown worker model '{name}'; use one of {', '.join(MODEL_ALIASES)} (optionally -low/-medium/-high/-xhigh)")
    agent, model, eff = MODEL_ALIASES[base]
    return agent, model, (effort or eff)


def worker_name(name: str) -> str:
    """A worker named as Sol (sol, sol61, gpt-N-sol, as an old STATE or a brief may) runs Astra at Sol's effort, high
    by default. Ledger rows keep their versioned ids: this applies only when a worker is chosen."""
    n = (name or "").strip()
    return "astra" if n.lower() in ("sol", "sol61") or re.fullmatch(r"gpt-\d+(?:\.\d+)?-sol", n.lower()) else n


def auto_workers(fm: dict) -> bool:
    return (run_value(fm, "workers") or DEFAULT_WORKERS).strip().lower() == AUTO_WORKERS


def worker_chain(fm: dict) -> list[str]:
    """Primary worker model first, then the fallbacks, as STATE says (defaults when unset). workers=auto: Neon, Astra medium,
    then the fallbacks; a task's pick enters this chain at its own place (chain_from), so Neon keeps Astra behind it."""
    validate_platform(fm)
    primary = run_value(fm, "workers") or DEFAULT_WORKERS
    fallback = run_value(fm, "worker_fallback")
    if auto_workers(fm):
        names = list(AUTO_PAIR) + fallback.split(",")
    else:
        if not only_agent(fm) and "worker_fallback" not in fm and resolve_model(primary)[0] == "agy":   # "workers 换成 Neon" keeps the Codex chain behind it
            fallback = PROFILES["gemini"]["keys"]["worker_fallback"]
        names = [primary] + fallback.split(",")
    out = []
    for n in (x.strip() for x in names if x.strip()):
        n = worker_name(n)  # a Sol worker in an older STATE runs Astra high (2026-12-14)
        resolved = resolve_model(n)
        if resolved not in [resolve_model(x) for x in out]:
            out.append(n)
    return out


def chain_from(fm: dict, explicit_model: str | None = None) -> list[str]:
    """A task override may only move forward along the project's authorized chain."""
    chain = worker_chain(fm)
    if not explicit_model:
        return chain
    explicit_model = worker_name(explicit_model)
    if only_agent(fm):
        check_platform(fm, *resolve_model(explicit_model)[:2])
    role = lambda r: (r[0], model_role(r[1]), r[2])  # gpt-6.1-sol and sol are one step: the sol role
    model = role(resolve_model(explicit_model))
    for i, name in enumerate(chain):
        if role(resolve_model(name)) == model:
            return [explicit_model] + chain[i + 1:]
    return [explicit_model] + [n for n in chain if resolve_model(n)[0] == "claude"]


def now() -> dt.datetime:
    return dt.datetime.now().replace(microsecond=0)


def iso(t: dt.datetime | None = None) -> str:
    return (t or now()).isoformat(timespec="minutes")


def retry_sharing(fn, tries: int = 40):
    """Windows refuses to replace or open a file another process has open (PermissionError); wait and retry, ~6 s."""
    for i in range(tries):
        try:
            return fn()
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(0.05 + 0.01 * i)


def atomic_write(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    try:
        retry_sharing(lambda: os.replace(tmp, path))
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def read_csv(path: Path, encoding: str = "utf-8") -> list[dict]:
    if not path.exists():
        return []
    def read():
        with path.open(encoding=encoding, newline="") as f:
            return list(csv.DictReader(f))
    return retry_sharing(read)


def write_csv(path: Path, rows: list[dict], fields: list[str], **kw) -> None:
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=fields, restval="", **kw)
    writer.writeheader()
    writer.writerows(rows)
    atomic_write(path, out.getvalue())


# ---------- STATE.md: "key: value" front matter (same parser as stop_hook.py) ----------
def parse_front(text: str) -> tuple[dict, str]:
    text = text.lstrip("\ufeff").replace("\r\n", "\n")
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", text, re.S)
    if not m:
        raise SystemExit("STATE.md: no front matter")
    fm = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            fm[k.strip()] = v.strip().strip('"').strip("'")
    return fm, m.group(2)


def read_state(d: Path) -> tuple[dict, str]:
    p = d / "STATE.md"
    if (d / ".tmp" / "state-write.json").exists():
        state_transaction(d)
    if not p.exists():
        raise SystemExit(f"{p} not found (run init first)")
    fm, body = parse_front(p.read_text(encoding="utf-8-sig"))
    hook = _hook_module()
    last = hook.last_activity(d)
    if last:
        fm["active_at"] = dt.datetime.fromtimestamp(last).isoformat(timespec="minutes")
    if fm.get("status") == "running" and fm.get("running_since"):
        try:
            fm["idle_hours"] = f"{hook.idle_hours_since(d, dt.datetime.fromisoformat(fm['running_since']).timestamp()):.2f}"
        except ValueError:
            pass
    if fm.get("profile") == "codex-lead":
        fm["profile"] = "codex"
        print("profile codex-lead is now codex (same worker and gate settings)", file=sys.stderr)
    validate_platform(fm)
    return fm, body


def write_state(d: Path, fm: dict, body: str) -> None:
    if (d / "STATE.md").exists():
        touch_activity(d)  # reads waiting_on as stored, before this write changes it
    if "profile" not in fm:
        for k, v in PROFILES[LEGACY_PROFILE]["keys"].items():
            fm.setdefault(k, v)
        notice = "legacy run pinned to classic (gate is now fable: Claude reviews moved to Fable 5.2 high on 2026-11-12)"
        body = add_to_section(body, "Decisions", f"{iso()} · {notice}")
        print(notice)
    state_transaction(d, "---\n" + "\n".join(f"{k}: {v}" for k, v in fm.items() if k not in DERIVED) + "\n---\n" + body)


def section_parts(body: str, title: str) -> tuple[str, str, str]:
    head, marker, tail = body.partition(f"## {title}\n")
    if not marker:
        return "", "", ""
    end = tail.find("\n## ")
    return head + marker, tail if end == -1 else tail[:end], "" if end == -1 else tail[end:]


def add_to_section(body: str, title: str, line: str) -> str:
    head, section, rest = section_parts(body, title)
    if not head:
        return body.rstrip("\n") + f"\n\n## {title}\n- {line}\n"
    kept = "\n".join(l for l in section.rstrip("\n").splitlines() if l.strip() not in ("-", "1."))
    return head + (kept + "\n" if kept.strip() else "") + f"- {line}\n" + rest


def section_lines(body: str, title: str) -> list[str]:
    return [line for line in section_parts(body, title)[1].splitlines() if line.strip()]


def set_section(body: str, title: str, lines: list[str]) -> str:
    head, section, rest = section_parts(body, title)
    return head + "".join(l + "\n" for l in lines) + ("\n" + rest.lstrip("\n") if rest else "") if head else body


def hours(x) -> float:
    try:
        return float(x or 0)
    except ValueError:
        return 0.0


IDLE_MIN, WAIT_IDLE_MIN = 30, 90  # budget clock: gaps without activity longer than this are not work (user, 2026-11-05)
DERIVED = ("active_at", "idle_hours")  # computed by read_state from .tmp/activity and .tmp/idle-gaps, never stored


def _naive(t: dt.datetime | None) -> dt.datetime | None:
    return t.astimezone().replace(tzinfo=None) if t is not None and t.tzinfo else t


def work_hours(fm: dict) -> float:
    """Banked hours plus the open running segment, minus recorded idle gaps (idle_hours), and ending IDLE_MIN (WAIT_IDLE_MIN
    while waiting_on is set) after the last activity when nothing has happened since."""
    w = hours(fm.get("work_hours"))
    if fm.get("status") == "running" and fm.get("running_since"):
        try:
            start, end = _naive(dt.datetime.fromisoformat(fm["running_since"])), _naive(now())
            act = _naive(parse_time(fm.get("active_at") or ""))
            if act and act >= start:
                end = min(end, act + dt.timedelta(minutes=WAIT_IDLE_MIN if fm.get("waiting_on") else IDLE_MIN))
            w += max(0.0, (end - start).total_seconds() / 3600 - hours(fm.get("idle_hours")))
        except ValueError:
            pass
    return w


def touch_activity(d: Path, waiting: bool | None = None) -> None:
    """Mark the project active (workers, their heartbeat, STATE writes; the stop hook does the same). A long gap since the
    last activity is recorded in .tmp/idle-gaps first, so it never counts as work. waiting=None reads waiting_on from disk."""
    try:
        if waiting is None:
            st = d / "STATE.md"
            waiting = bool(parse_front(st.read_text(encoding="utf-8-sig"))[0].get("waiting_on")) if st.exists() else False
        _hook_module().record_activity(d, waiting)
    except OSError:
        pass


# ---------- session registry (read by stop_hook.py) ----------
def reg_path() -> Path | None:
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID")
    return REGISTRY / f"{sid}.json" if sid else None


def claim(d: Path, new_run: bool) -> str:
    fm, body = read_state(d)
    if only_agent(fm) in ("codex", "agy"):
        return f"{requested_lead(fm)} lead: save checkpoints with handoff --save-only"
    p = reg_path()
    if not p:
        if fm.pop("lead_verified", None):
            write_state(d, fm, body)
        return "no CLAUDE_CODE_SESSION_ID in the environment: auto-continue not registered"
    REGISTRY.mkdir(parents=True, exist_ok=True)
    info = {}
    if p.exists() and not new_run:
        try:
            info = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            info = {}
        if Path(info.get("project", "")) != d:
            info = {}
    if not info:
        info = {"project": str(d), "run": uuid.uuid4().hex[:8], "blocks": 0, "stale": 0, "sig": ""}
    info["claimed"] = iso()
    info.pop("released", None)
    atomic_write(p, json.dumps(info))
    complete = False
    try:   # arm the successor before retiring any earlier lead
        fm, body = read_state(d)
        fm.pop("lead_verified", None)
        if os.environ.get("CLAUDE_MODEL"):
            fm["lead_verified"] = os.environ["CLAUDE_MODEL"]
        ids = lead_sessions(fm, include_current=False)
        complete = bool(fm.get("handoff_pending")) and p.stem not in ids
        fm["lead_sessions"] = ",".join(dict.fromkeys(ids + [p.stem]))
        if complete:
            for old in REGISTRY.glob("*.json"):
                if old.stem not in ids or old.stem == p.stem:
                    continue
                try:
                    project = json.loads(old.read_text(encoding="utf-8")).get("project")
                except (FileNotFoundError, ValueError):
                    continue
                if project and project_key(Path(project)) == project_key(d):
                    old.unlink(missing_ok=True)
            fm.pop("handoff_pending", None)
        write_state(d, fm, body)
    except SystemExit:
        pass
    return ("handoff complete; " if complete else "") + f"auto-continue armed for session {p.stem[:8]} (run {info['run']}, {info['blocks']} continues so far); {set_hook(True)}" + quota_watch_line(p.stem, d)


QUOTA_DIR = HOME / "quota-watch"
RESUME_LATE_MIN = 15   # a resume this long after the reset is flagged; the watcher wakes at +3 min
_RESUME_CACHE: dict = {}


def qw_module():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import quota_watch
    return quota_watch


def auto_resume_off(fm: dict) -> bool:
    return fm.get("auto_resume", "on").strip().lower() in ("off", "no", "false", "0")


def armed(sid: str | None) -> int:
    """Watchers that can still wake the session: a watcher whose Claude Code process has ended does not count."""
    return qw_module().armed(QUOTA_DIR / sid) if sid else 0


def usage_limit_stops(fm: dict) -> list[dict]:
    """Every usage-limit stop of this project's lead sessions, oldest first (quota_watch.events plus session). A stop
    still open in the session running this command is resumed now; one followed by a later lead session moved on."""
    qw, out, paths = qw_module(), [], {}
    current = os.environ.get("CLAUDE_CODE_SESSION_ID")
    for sid in lead_sessions(fm, include_current=False):
        paths[sid] = qw.find_transcript(sid)
        out += [dict(e, session=sid, moved=False) for e in qw.events(paths[sid], QUOTA_DIR / sid / "claimed")]
    for e in out:
        if e["resumed"] is None and not e["again"]:
            if e["session"] == current:
                e["resumed"] = time.time()
            else:
                e["moved"] = any(p and s != e["session"] and os.path.getmtime(p) > e["stopped"] + 60 for s, p in paths.items())
    return sorted(out, key=lambda e: e["stopped"])


def hm(t: float) -> str:
    return dt.datetime.fromtimestamp(t).strftime("%m-%d %H:%M")


def resume_status(fm: dict) -> tuple[str, list[str]]:
    """(Resume line for the visual block, flags): watchers armed and how the last usage-limit stop ended."""
    if only_agent(fm) in ("codex", "agy"):
        return f"{requested_lead(fm)}: checkpoint with handoff --save-only", []
    sids = lead_sessions(fm, include_current=False)
    current = os.environ.get("CLAUDE_CODE_SESSION_ID")
    sid = current if current in sids else (sids[-1] if sids else None)
    key = tuple(sids)
    if key not in _RESUME_CACHE:   # the report asks twice (visual line, flags); each reads whole transcripts
        _RESUME_CACHE[key] = [e for e in usage_limit_stops(fm) if not e["again"]]
    stops = _RESUME_CACHE[key]
    line = ("Resume    off" if auto_resume_off(fm) else f"Resume    {armed(sid)}/{qw_module().SLOTS} armed") + \
        f" · {len(stops)} limit{'' if len(stops) == 1 else 's'} hit"
    flags = []
    if stops:
        e = stops[-1]
        if e["resumed"]:
            line += f" · last reset {hm(e['reset'])} → resumed +{max(0, e['resumed'] - e['reset']) / 60:.0f} min ({e['by']})"
        elif e["moved"]:
            line += f" · last reset {hm(e['reset'])} → a later lead session took over"
        elif time.time() < e["reset"] + RESUME_LATE_MIN * 60:
            line += f" · stopped, reset at {hm(e['reset'])}"
        else:
            line += " · stopped, not resumed"
            flags.append(f"stopped on a usage limit at {hm(e['stopped'])}; the reset at {hm(e['reset'])} passed "
                         f"{(time.time() - e['reset']) / 60:.0f} min ago and nothing resumed it (watchers or an outside resume tool)")
    late = [e for e in stops if e["resumed"] and e["resumed"] - e["reset"] > RESUME_LATE_MIN * 60]
    if late:
        e = late[-1]
        flags.append(f"usage-limit resume late: reset {hm(e['reset'])} → resumed {hm(e['resumed'])} "
                     f"(+{(e['resumed'] - e['reset']) / 60:.0f} min, {e['by']}); {len(late)}/{len(stops)} late")
    window = qw_module().WAKE_WINDOW
    missed = [e for e in stops if e.get("fired") and e["by"] != "watcher" and not e["moved"]
              and (e["resumed"] or time.time()) - e["fired"] > window]
    if missed:
        e = missed[-1]
        flags.append(f"a watcher fired at {hm(e['fired'])} but the session did not wake within {window // 60} min "
                     f"(its Claude Code process had probably ended); {len(missed)}/{len(stops)} missed")
    return line, flags


def quota_watch_line(sid: str, d: Path) -> str:
    """Usage-limit wake (quota_watch.py): logs each usage-limit stop that has since resumed to STATE Log once, then
    says how many watchers this session has and gives the command for the missing ones.
    STATE auto_resume: off (asked at intake, default on) turns it off; watchers already running stay until they end."""
    fm, body = read_state(d)
    logged = []
    for e in usage_limit_stops(fm):
        mark = QUOTA_DIR / e["session"] / "logged" / str(e["error"])
        if (e["resumed"] or e["moved"]) and not e["again"] and not mark.exists():
            how = (f"resumed {hm(e['resumed'])} (+{max(0, e['resumed'] - e['reset']) / 60:.0f} min, {e['by']})"
                   if e["resumed"] else "a later lead session took over")
            body = add_to_section(body, "Log", f"{iso()} · usage limit stopped session {e['session'][:8]} at "
                                               f"{hm(e['stopped'])}, reset {hm(e['reset'])}, {how}")
            mark.mkdir(parents=True, exist_ok=True)
            logged.append(how)
    if logged:
        write_state(d, fm, body)
    note = f"\nusage-limit stops logged to STATE Log: {'; '.join(logged)}" if logged else ""
    if auto_resume_off(fm):
        return note + "\nquota watch: off (auto_resume: off)"
    qw = qw_module()
    script = Path(qw.__file__).resolve().as_posix()
    n = armed(sid)
    if n >= qw.SLOTS:
        return note + f"\nquota watch: {n}/{qw.SLOTS} armed"
    return note + (f"\nquota watch: {n}/{qw.SLOTS} armed - start {qw.SLOTS - n} now, each as its own Bash call with "
                   f'run_in_background (no tokens while waiting; wakes this session after a usage-limit reset): python "{script}"')


def registered_projects():
    for path in REGISTRY.glob("*.json"):
        try:
            yield path, Path(json.loads(path.read_text(encoding="utf-8"))["project"])
        except (OSError, ValueError, KeyError):
            pass


def unclaim(d: Path) -> str:
    for path, project in registered_projects():
        if project == d:
            try:
                path.unlink()
            except OSError:
                pass
    return release_hook_if_idle()


def release_hook_if_idle() -> str:
    """Remove the Stop hook when no session on this PC has a running marathon registered."""
    if REGISTRY.exists() and any(REGISTRY.glob("*.json")):
        return "hook kept (another marathon is running here)"
    return set_hook(False)


def registry_info(d: Path) -> dict | None:
    p = reg_path()
    if p and p.exists():
        try:
            info = json.loads(p.read_text(encoding="utf-8"))
            return info if Path(info.get("project", "")) == d else None
        except ValueError:
            return None
    return None


REVAMP_GITIGNORE = ["deploy/*/out/", "revamp/baseline/full/", "revamp/baseline/live-copy/"]
REVAMP_ROWS = [
    ("Scorecard: revamp/INTENT.md lists the user's requirements (R lines, in their words) and 3-5 quality points from "
     "the profile, written before the build", "written", "revamp/INTENT.md ## Scorecard"),
    ("Blind review: every reviewer finds every one of the user's requirements (R lines) met and would use the new "
     "version as it is", "PASS", "record the independent verdicts in revamp/review-<n>.md"),
    ("Old version frozen: archive the original, identify its version and verify a rollback path", "done",
     "revamp/freeze.json (version, SHA-256, backup path and restore steps)")]
REVAMP_STOP_ZH = ("盲评通过（revamp/review-<n>.md 为 PASS）且严重问题为 0 就交付；否则评审总分（只作参考）比上一轮涨不到 10 分"
                  "（满分 100），或用满 max_rounds 轮（默认 3 轮，最终评审也算在内）就停，交付最好的一版并列出未满足的评分卡条目")
REVAMP_PARKED = (f"- Go live (revamp, must-decide): after {RO_DONE} show a local preview and ask for approval before "
                 "replacing the original. Never publish a preview by default and never ask for a score.")
REVAMP_GUIDE = """
## Revamp procedure
1. Before editing, save a read-only copy of the original in revamp/baseline/full/ or separate storage. Capture the
   current live release if different. Record its location, version, SHA-256 and tested restore steps in revamp/freeze.json.
2. In revamp/INTENT.md write a Scorecard with numbered requirements and quality checks. Record baseline measurements.
3. Render the candidate locally. Give each reviewer the same frozen comparison with neutral A/B labels in randomized
   order, the scorecard and evidence. Withhold the version key and the other reviewer's verdict until both report.
4. Reveal the key and record each verdict, requirement failures and the decision in revamp/review-<n>.md. Mark PASS
   only when both would use the candidate as is and all requirements are met.
5. Check the final local preview against the reviewed version. Keep the original available for rollback. Follow
   the go-live rule above. After authorized replacement, verify the delivered version and record its location.
"""


def revamp_profile(p: dict) -> dict:
    """A revamp scores with the profile of what it revamps, report-only: the gate passes on critical 0 and the G rows
    (the profile's own hard checks, then the revamp's), and the card says so."""
    return {**p, "report_only": True, "pass_total": None, "max_rounds": int(p.get("max_rounds") or DEFAULT_MAX_ROUNDS),
            "hard_checks": list(p.get("hard_checks") or []) + [c for c, _, _ in REVAMP_ROWS], "stop_rule": REVAMP_STOP_ZH}


def revamp_charter(ch: str, go_quote: str | None) -> str:
    """CHARTER for a revamp of an existing deliverable: its G rows after any the profile wrote, the Revamp line with the
    go-live hold or the user's pre-authorization, and the matching don't-row. The lead no longer copies these in."""
    rows = [int(n) for n in re.findall(r"(?m)^\| G(\d+) \|", ch)]
    placeholder = "| G1 | | | | – |\n"
    start = 1 if placeholder in ch else max(rows, default=0) + 1
    new = "".join(f"| G{start + i} | {c} | {t} | {how} | – |\n" for i, (c, t, how) in enumerate(REVAMP_ROWS))
    if placeholder in ch:
        ch = ch.replace(placeholder, new, 1)
    else:
        last = list(re.finditer(r"(?m)^\| G\d+ \|.*\n", ch))[-1]
        ch = ch[:last.end()] + new + ch[last.end():]
    line = (f"Revamp: go-live pre-authorized by the user (\"{go_quote}\"); judged against revamp/INTENT.md's scorecard in "
            "one blind comparison by two independent reviewers, scores are reference only" if go_quote else
            "Revamp: go-live hold (the user's go-live words only); judged against revamp/INTENT.md's scorecard in "
            "one blind comparison by two independent reviewers, scores are reference only")
    ch = re.sub(r"(?m)^(Format: [^\n]*\n)", lambda m_: m_.group(1) + line + "\n", ch, count=1)
    dont = (f"- Go-live pre-authorized (\"{go_quote}\"): replace the original once {RO_DONE} holds and every revamp G row is ✅; "
            "nothing goes to the live slug before that" if go_quote else
            "- No publish to the live slug before the user's go-live words (上线 / go live): keep the preview local; "
            "never ask the user for a score")
    return ch.replace("## Rejected options and don'ts\n-\n", f"## Rejected options and don'ts\n{dont}\n", 1) + REVAMP_GUIDE


# ---------- commands ----------
def cmd_init(a) -> None:
    revamp = getattr(a, "revamp", None)
    if revamp == "go" and not (a.go_quote or "").strip():
        raise SystemExit("--revamp go needs --go-quote with the user's go-live words from the request (重做并上线 / replace it); "
                         "nothing written")
    if a.go_quote and revamp != "go":
        raise SystemExit("--go-quote belongs with --revamp go; nothing written")
    d = Path(a.dir).resolve()
    existing = [n for n in ("CHARTER.md", "STATE.md", "PROMPTS.md") if (d / n).exists()]
    if existing:
        raise SystemExit(f"{d} already has {', '.join(existing)}; nothing written (resume with claim / set-status running)")
    d.mkdir(parents=True, exist_ok=True)
    subs = {"{title}": a.title, "{type}": a.type, "{date}": iso()[:10], "{datetime}": iso(), "{dir}": str(d),
            "{budget}": f"{a.budget:g}", "{mode}": a.mode}
    for name in ("CHARTER.md", "STATE.md", "PROMPTS.md"):
        t = (SKILL / "templates" / name).read_text(encoding="utf-8")
        for k, v in subs.items():
            t = t.replace(k, v)
        if name == "STATE.md":
            t = re.sub(r"(?m)^(?:ask_wait: 10|asking: *)\n", "", t)  # defaults materialize when used
            if revamp == "hold":  # Parked for the user is the template's last section
                t = t.rstrip("\n") + "\n" + REVAMP_PARKED + "\n"
            fm, body = parse_front(t)
            fm.update(PROFILES[getattr(a, "profile", DEFAULT_PROFILE)]["keys"])
            validate_platform(fm)
            write_state(d, fm, body)
        else:
            atomic_write(d / name, t)
    base = scoring_profile(a.format) if getattr(a, "format", None) else None
    profile = revamp_profile(base) if base and revamp else base  # a revamp's scores are reference only
    rubric = (SKILL / "templates" / f"rubric-{a.type}.txt").read_text(encoding="utf-8").strip()
    ch = (d / "CHARTER.md").read_text(encoding="utf-8")
    if profile:  # the user's scoring profile for this kind of deliverable (references/review-principles.md)
        rubric = profile_rubric(profile)
        ch = re.sub(r"(?m)^Format: <[^\n]*$", f"Format: {profile['format']}", ch)
        ch = ch.replace("\n## User calibration", "\n" + profile_card(profile) + "\n## User calibration", 1)
        own = base.get("hard_checks") if base.get("report_only") else None
        if own:  # report-only PASS = critical 0 + these G rows ✅ (a revamp's own rows follow in revamp_charter)
            ch = ch.replace("| G1 | | | | – |\n", "".join(f"| G{i} | {h} | met | lead checks; reviewers confirm (hard check) | – |\n"
                                                    for i, h in enumerate(own, 1)), 1)
    elif revamp:  # no profile: the generic rubric, still report-only
        rubric += f"\nREPORT_ONLY: max_rounds={DEFAULT_MAX_ROUNDS}"
    if revamp:
        ch = revamp_charter(ch, a.go_quote.strip() if revamp == "go" else None)
    atomic_write(d / "CHARTER.md", ch.replace("{rubric}", rubric))
    for sub in ("research/raw", "research/notes", "research/benchmark", "audits", ".tmp"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    gi = d / ".gitignore"
    lines = gi.read_text(encoding="utf-8").splitlines() if gi.exists() else []
    have = {l.strip() for l in lines}
    lines += [x for x in GITIGNORE + (REVAMP_GITIGNORE if revamp else []) if x not in have]
    atomic_write(gi, "\n".join(lines) + "\n")
    r = subprocess.run(["git", "-C", str(d), "rev-parse", "--is-inside-work-tree"], capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    if r.returncode != 0:
        subprocess.run(["git", "-C", str(d), "init", "-q", "-b", "main"], check=False, stdin=subprocess.DEVNULL)
    print(f"created {d} (status intake, profile {fm['profile']})")
    if only_agent(fm):
        print(run_config(fm, short=True)[0])
    print("Next: write research/EXPERT.md per the skill's expert.md (the user's words win over it), then ask; see intake.md.")


WAIT_FOR_USER = re.compile(r"user[ _-]?check|user[ _-]?score|(?:wait(?:ing)?|await(?:ing)?) (?:for |on )?(?:the )?user'?s? "
                           r"(?:score|rating|confirmation|check|approval)|等(?:用户|你)(?:打分|确认|评分)|用户(?:打分|确认|评分)", re.I)


def big_leftovers(d: Path) -> tuple[int, list[str]]:
    """Report large outputs. Storage and retention decisions stay with each project."""
    each = int(os.environ.get("MARATHON_BIG_FILE_MB", BIG_FILE_MB)) * 2**20
    total, rows = 0, {}
    for root, dirs, files in os.walk(d):
        dirs[:] = [x for x in dirs if x != ".git"]
        rel = Path(root).relative_to(d)
        in_tmp = rel.parts[:1] == (".tmp",)
        for f in files:
            try:
                n = (Path(root) / f).stat().st_size
            except OSError:
                continue
            if in_tmp or n >= each:
                total += n
                key = ".tmp" if in_tmp else str(rel / f)
                rows[key] = rows.get(key, 0) + n
    top = sorted(rows.items(), key=lambda kv: -kv[1])[:8]
    return total, [f"{k} ({v / 2**30:.1f} GB)" for k, v in top]


def cmd_set_status(a) -> None:
    if a.status == "paused" and WAIT_FOR_USER.search(a.reason or ""):
        raise SystemExit("not paused: waiting for the user's score or confirmation never stops the run. Keep working; only "
                         "going live waits for the user (gate.md). Send the preview with marathon.py ask (default: keep going).")
    d = Path(a.dir).resolve()
    fm, body = read_state(d)
    if a.status == "done":
        if getattr(a, "keep_big", None):
            body = add_to_section(body, "Log", f"{iso()} · large files retained: {a.keep_big}")
        else:
            limit = int(os.environ.get("MARATHON_BIG_LEFT_MB", BIG_LEFT_MB)) * 2**20
            left, files = big_leftovers(d)
            if left >= limit:
                print(f"Storage note: {left / 2**30:.1f} GB in temporary or large files. Check what to retain: " + ", ".join(files))
    old = fm.get("status")
    if old == "running" and a.status != "running":
        fm["work_hours"] = f"{work_hours(fm):.2f}"
        fm["running_since"] = ""
    if a.status == "running" and old != "running":
        fm["running_since"] = iso()
        u = usage_row()
        if u and not fm.get("tokens_at_start"):
            fm["tokens_at_start"] = f"{u.get('total_tokens', 0)}|{u.get('est_api_cost_usd', 0)}"
    fm["status"] = a.status
    fm["waiting_on"] = ""
    body = add_to_section(body, "Log", f"{iso()} · status {old} → {a.status}: {a.reason}")
    write_state(d, fm, body)
    if a.status == "running":
        print(claim(d, new_run=(old != "running")))
    elif only_agent(fm) in ("codex", "agy"):
        print(f"status {a.status}")
    else:
        print(f"status {a.status}; auto-continue released; {unclaim(d)}")


def cmd_claim(a) -> None:
    d = Path(a.dir).resolve()
    fm, _ = read_state(d)
    if fm.get("status") != "running":
        print(f"status is {fm.get('status')}: nothing armed. To restart the run: set-status {d} running --reason ...")
    else:
        print(claim(d, new_run=False))
    print(f"phase={fm.get('phase')} next={fm.get('next')}")


def session_context() -> int:
    """This Claude session's latest context size in tokens, from its transcript; 0 when unknown (Codex, tests, no file)."""
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not sid:
        return 0
    found = sorted((HOME / "projects").glob(f"*/{sid}.jsonl"), key=lambda p: p.stat().st_mtime)
    return _hook_module().context_tokens(found[-1]) if found else 0


def require_handoff(d: Path, fm: dict) -> None:
    """Refuse to go idle with a stale Handoff block once the context is past ANCHOR_MIN_K: Claude Code compacts a session
    left idle ~1 h at 200k+ tokens, and the summary is not ours to steer completely (references/rotation.md)."""
    if only_agent(fm) in ("codex", "agy"):
        return
    hook = _hook_module()
    why = hook.handoff_stale(d, fm)
    if not why:
        return
    used = session_context()
    if used < hook.ANCHOR_MIN_K * 1000:
        return
    raise SystemExit(f"not waiting yet: context is {used // 1000}k tokens and {why}. Claude Code may compact this session "
                     f"while it waits. Write the Handoff block first, then run the wait again:\n"
                     f"  marathon.py handoff {d} --save-only --note \"pending: <user or coordinator instructions not yet done, "
                     f"verbatim, or none>\" --note \"believe: <judgments not written anywhere else, or none>\"\n"
                     f"Running workers and next are added for you.")


def cmd_wait(a) -> None:
    if getattr(a, "gate", False):
        return cmd_gate_wait(a)
    if getattr(a, "for_ids", None):
        return wait_for_workers(a)
    d = Path(a.dir).resolve()
    fm, body = read_state(d)
    if not a.clear:
        require_handoff(d, fm)
    if a.clear:
        fm["waiting_on"], fm["waiting_since"] = "", ""
    else:
        if not a.what:
            raise SystemExit("say what you wait for, e.g. wait <dir> \"workers W1-W4\"")
        fm["waiting_on"], fm["waiting_since"] = a.what.replace("\n", " "), iso()
    write_state(d, fm, body)
    print("waiting cleared" if a.clear else f"waiting on {fm['waiting_on']} (the hook lets turns end for up to 90 min)")


def wait_for_workers(a) -> None:
    """Block until the named workers reach a final status or the deadline passes, then print each one's state. Run it in the
    background; its exit wakes the lead. It waits on worker status, never on a report file, so a worker that ends without a
    report cannot hang the wait, and at the deadline it only reports: the lead decides whether a long task keeps going."""
    d = Path(a.dir).resolve()
    require_handoff(d, read_state(d)[0])
    ids = [x for x in re.split(r"[,\s]+", a.for_ids) if x]
    limit = float(a.max)
    mine = "workers " + ",".join(ids)
    # Keep the 1-hour prompt cache warm: a lead woken after more than an hour rewrites its whole context at 20 times the
    # read price (measured: 12-14% of two leads' cost, 2026-12-09). A longer --max (models like 60 and 120) stops at
    # KEEP_WARM_MIN instead, unless the context is small or this wait has already been kept warm for KEEP_WARM_HOURS.
    fm0 = read_state(d)[0]
    prev = (fm0.get("keep_warm") or "").split("|")
    warm_since = prev[1] if len(prev) == 2 and prev[0] == mine else ""
    warm_hours = (now() - dt.datetime.fromisoformat(warm_since)).total_seconds() / 3600 if warm_since else 0.0
    warm = (only_agent(fm0) not in ("codex", "agy") and limit > KEEP_WARM_MIN
            and warm_hours < KEEP_WARM_HOURS and session_context() >= KEEP_WARM_MIN_CONTEXT)
    if warm:
        limit = KEEP_WARM_MIN
    deadline = time.time() + limit * 60
    poll = float(os.environ.get("MARATHON_WAIT_POLL") or 30)

    def set_waiting(on: bool) -> None:
        with file_lock(d / ".tmp" / "state-command.lock", timeout=30, label="state command"):
            fm, body = read_state(d)
            if on:
                fm["waiting_on"], fm["waiting_since"] = mine, iso()
            elif fm.get("waiting_on") == mine:
                fm["waiting_on"], fm["waiting_since"] = "", ""
            else:
                return
            write_state(d, fm, body)

    set_waiting(True)
    try:
        while True:
            rows = {r["id"]: r for r in read_workers(d)}
            # A worker not registered yet (still starting, or held by the load gate) counts as still running.
            still = [i for i in ids if i not in rows or (rows[i].get("status") not in TERMINAL_WORKER_STATUSES and not rows[i].get("ended"))]
            # A worker that asks the lead ends the wait at once: the others keep running while the lead answers.
            if not still or time.time() >= deadline or any(rows.get(i, {}).get("status") == "asking" for i in ids):
                break
            time.sleep(min(poll, max(0.0, deadline - time.time())))
    finally:
        set_waiting(False)
        with file_lock(d / ".tmp" / "state-command.lock", timeout=30, label="state command"):
            fm, body = read_state(d)
            keep = f"{mine}|{warm_since or iso()}" if still and warm else ""
            if fm.get("keep_warm", "") != keep:
                fm["keep_warm"] = keep
                write_state(d, fm, body)
    for i in ids:
        if i not in rows:
            print(f"{i}: never registered: check its launch")
            continue
        r, rep = rows[i], rows[i].get("report") or ""
        path = (Path(rep) if os.path.isabs(rep) else d / rep) if rep else None
        empty = i not in still and path is not None and (not path.exists() or path.stat().st_size == 0)
        print(f"{i}: {r.get('status') or 'running'}" + (" · report missing or empty: count it as failed and resend it once with the same brief" if empty else "")
              + (f" · questions for the lead in {rep or 'its report'}: answer with `codex_worker.py steer <dir> --id {i} \"<answer>\"`"
                 if r.get("status") == "asking" and not empty else ""))
    if still and warm:
        print(f"keep-warm stop after {limit:g} min, still running: {', '.join(still)}. Run the same wait again in the "
              "background now and write nothing else this turn.")
    elif still:
        print(f"still running after {limit:g} min: {', '.join(still)}. Look at each one's latest output, then either wait again "
              "(a long task that is still producing output is fine) or restart it, and write why in STATE.")


def input_text() -> str:
    raw = sys.stdin.buffer.read()
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("gbk", errors="replace")


def cmd_log(a) -> None:
    d = Path(a.dir).resolve()
    if a.text is None:
        raise SystemExit("log requires text (use - to read stdin)")
    text = a.piped_text if hasattr(a, "piped_text") else input_text() if a.text == "-" else a.text
    who = "lead" if a.lead else "user"
    n = len(re.findall(r"^## #\d+ ", (d / "PROMPTS.md").read_text(encoding="utf-8"), re.M)) + 1
    with (d / "PROMPTS.md").open("a", encoding="utf-8") as f:
        f.write(f"\n## #{n} · {a.at or iso()} · {who}\n{text.strip()}\n")
    print(f"logged #{n} ({who}, {len(text.strip())} chars); after updating the ledger: set <dir> ledger_through={n}")


def cmd_note(a) -> None:
    d = Path(a.dir).resolve()
    fm, body = read_state(d)
    title = {"parked": "Parked for the user", "decision": "Decisions", "next": "Next 3 steps", "now": "Now"}[a.section]
    moved = 0
    if a.section == "now" and not a.add:   # Now says what is true now: replace it, keep the old lines as history in Log
        old = [l[2:].strip() for l in section_lines(body, "Now") if l.startswith("- ") and l[2:].strip()]
        body = set_section(body, "Now", [])
        for l in old:
            body = add_to_section(body, "Log", f"{iso()} · was now: {l}")
        moved = len(old)
    body = add_to_section(body, title, f"{iso()[:10]} {a.text}" if a.section == "decision" else a.text)
    write_state(d, fm, body)
    print(f"added to {title}" + (f" (replaced {moved} old bullet(s), moved to Log)" if moved else ""))


def check_run_key(k: str, v: str) -> None:
    if k == "worker_fallback" and v.strip().lower() == "none":
        return
    if k == "workers" and (not v.strip() or "," in v):
        raise SystemExit("workers takes one primary model")
    if k == "workers" and v.strip().lower() == AUTO_WORKERS:
        return
    if k in ("workers", "worker_fallback"):
        for n in v.split(","):
            if n.strip():
                resolve_model(n)
    elif k == "codex_backends":
        names = v.split(",")
        if not names or any(n not in CODEX_BACKENDS for n in names) or len(set(names)) != len(names):
            raise SystemExit("codex_backends: use a unique comma list of " + ",".join(CODEX_BACKENDS))
    elif k == "profile" and v not in PROFILES:
        raise SystemExit(f"profile must be one of {', '.join(PROFILES)}")
    elif k == "gate" and v not in GATES:
        raise SystemExit(f"gate must be one of {', '.join(GATES)}")
    elif k == "lead_style" and v not in ("thin", "hands-on"):
        raise SystemExit("lead_style must be thin or hands-on")
    elif k in ("astra_wait", "ask_wait", "rotate_at", "summary_words") and not v.isdigit():
        raise SystemExit(f"{k} takes whole minutes / thousands of tokens (0 = off)")


def cmd_set(a) -> None:
    if getattr(a, "status", None):
        return cmd_set_status(a)
    pairs = []
    for kv in a.pairs:
        if "=" not in kv:
            raise SystemExit(f"expected key=value, got {kv}")
        k, v = (x.strip() for x in kv.split("=", 1))
        if k == "codex_backends":
            v = spoken_backends(v)
        v = AUTO_WORKERS if k == "workers" and v.strip().lower() in (AUTO_WORKERS, "自动") else v
        pairs.append((k, SPOKEN_PROFILES.get(v.lower(), v) if k == "profile" else v))
    for k, v in pairs:
        check_run_key(k, v)
    d = Path(a.dir).resolve()
    fm, body = read_state(d)
    keys = []
    prof = next((v for k, v in pairs if k == "profile"), None)
    if sum(k == "profile" for k, v in pairs) > 1:
        raise SystemExit("choose one profile")
    old_agent = only_agent(fm)
    if prof:
        if prof in ("gemini-only", "claude-only"):
            fm.pop("codex_backends", None)
        if prof in SINGLE_PLATFORM and fm.get("astra_pending"):
            raise SystemExit("resolve pending Astra reviews before changing platforms")
        if prof != run_value(fm, "profile"):
            fm.pop("lead_verified", None)
        fm.update(PROFILES[prof]["keys"])
        keys += [k for k in PROFILES[prof]["keys"] if k not in dict(pairs)]
    for k, v in pairs:
        if k not in SETTABLE:
            raise SystemExit(f"{k} is not settable here (status: set-status; waiting: wait; hours are computed)")
        fm[k] = v.replace("\n", " ")
        keys.append(k)
    validate_platform(fm)
    if "changed" in keys:
        body = add_to_section(body, "Log", f"{iso()} · {fm['changed']}")
    if set(keys) & RUN_KEYS:
        body = add_to_section(body, "Decisions", f"{iso()} · run config: " + ", ".join(f"{k}={fm[k]}" for k in keys if k in RUN_KEYS))
    write_state(d, fm, body)
    if prof and fm.get("status") == "running" and old_agent != only_agent(fm):
        if only_agent(fm) in ("agy", "codex"):
            if old_agent not in ("agy", "codex") and registry_info(d):
                print(unclaim(d))
        else:
            print(claim(d, new_run=False))
    print("STATE updated:", ", ".join(keys))
    if set(keys) & RUN_KEYS:
        print("\n".join(run_config(fm)))


def usage_row(d: Path | None = None) -> dict | None:
    """Report totals only when project transcripts exist; old session baselines are unused."""
    if d is None:
        return None
    rows = usage_ledger(d)
    return {r["part"]: r for r in rows} if any(r["runs"] for r in rows if r["part"] not in SUBSCRIPTION_PARTS) else None


def cmd_status(a) -> None:
    if getattr(a, "report", False):
        return cmd_report(a)
    if not a.dir:
        return cmd_overview(a)
    d = Path(a.dir).resolve()
    fm, _ = read_state(d)
    w, budget = work_hours(fm), hours(fm.get("budget_hours"))
    prog = hours(fm.get("progress"))
    eta = f"~{w * (100 - prog) / prog:.1f} h left (rough)" if 10 <= prog < 100 and w >= 0.1 else ""
    parts = [f"**{fm.get('status', '?')}**", f"Phase {fm.get('phase', '?')}", f"{prog:g}%", f"targets {fm.get('targets_met', '?')}",
             f"{w:.1f}/{budget:g} h"] + ([eta] if eta else [])
    if fm.get("last_score"):
        parts.append(f"gate R{fm.get('gate_round')} {fm['last_score']}")
    if fm.get("mode") and fm["mode"] != "balanced":
        parts.append(f"mode {fm['mode']}")
    print("> " + " · ".join(parts))
    print("> " + run_config(fm, short=True)[0] + (f" · Astra for {fm['astra_pending']} still out" if fm.get("astra_pending") else ""))
    rows = [r for r in read_scores(d) if r.get("total")]
    if rows:
        last = rows[-1]
        use = f" · would use as is: {last['use']}" if last.get("use") else ""
        print(f"> Open problems after gate R{last.get('round', '?')}: critical {last.get('critical') or 0} · major {last.get('major') or 0}{use}")
    if fm.get("direction"):
        print(f"> Direction check: {fm['direction']}")
    elif budget and DIRECTION_AT * budget <= w < 0.5 * budget:
        print(f"> Direction check: not sent ({w / budget:.0%} of the budget used): send the user a preview now (gate.md)")
    if (fm.get("plateau_review") or "").startswith("due"):
        print(f"> Plateau review {fm['plateau_review']}: send 2–3 options with a recommendation (marathon.py ask) and keep going on it")
    fixed, total, unproven = user_problems(d)
    if total:
        print(f"> The user's problems: fixed {fixed} / {total}" + (f" ({unproven} marked fixed without evidence)" if unproven else ""))
    if rows and rows[-1].get("artifact"):
        since = _run(["git", "-C", str(d), "rev-list", "--count", f"{rows[-1]['artifact'].removesuffix('-dirty')}..HEAD"])
        if since and since.returncode == 0 and since.stdout.strip().isdigit():
            print(f"> Since gate R{rows[-1].get('round', '?')}: {since.stdout.strip()} commits (confirm fixes with a fix check; the next gate is the final one)")
    max_rounds = charter_max_rounds(d)
    if max_rounds is not None:
        done, _, rules = score_data(d, rows)
        line, verdict = stop_rule(stop_series(done, rules) or [0.0], int(done[-1]["round"]) if done else 0, max_rounds, stop_label(rules))
        print(f"> Scores are report only (总分只报告; no pass mark): {line} · {verdict if done else 'no gate yet'}")
        if rows and rows[-1]["result"] == RO_DONE:
            print("> " + delivery_summary(rules, int(rows[-1]["major"] or 0)))
    numeric = [r for r in rows if r.get("round", "").isdigit() and r.get("hours")]
    if len(numeric) >= 2 and fm.get("status") == "running":
        a0, a1 = numeric[-2], numeric[-1]
        dh, gain = hours(a1["hours"]) - hours(a0["hours"]), float(a1["total"]) - float(a0["total"])
        target = charter_pass_total(d)
        if dh > 0 and gain > 0 and target is not None and float(a1["total"]) < target:
            print(f"> At the last round's pace: ~{(target - float(a1['total'])) / gain * dh:.1f} h to reach {target:g}; "
                  f"{max(0.0, budget - w):.1f} h of budget left")
    stuck = stale_workers(d)
    if stuck:
        print("> Possibly stuck (no new output for 30+ min): " + ", ".join(stuck) + ". Look at the latest output, then keep waiting or restart it and write why")
    if not getattr(a, "full", False):
        scores = [r["total"] for r in read_scores(d) if r.get("total")][-3:]
        running = running_workers(d)
        print("> Gates: " + (" → ".join(scores) or "none"))
        print(f"> Running workers ({len(running)}): " + (", ".join(running) or "none"))
        asking = asking_line(asking_workers(d))
        if asking:
            print("> " + asking)
        print("> Waiting on: " + (fm.get("waiting_on") or "none"))
        load = pc_load()
        if load:
            print("> This PC: " + load)
        print("> Next: " + fm.get("next", "").replace("\n", " "))
        print("> Now (" + phase_key(fm.get("phase")) + "): " + " · ".join(phase_todo(fm.get("phase"))))
        return
    for key, label in (("link", "Try it"), ("changed", "Changed"), ("metrics", "Measured")):
        if fm.get(key):
            print(f"> {label}: {fm[key]}")
    print(f"> Next: {fm.get('next', '')}")
    if fm.get("status") == "running" and only_agent(fm) not in ("codex", "agy"):
        info = registry_info(d)
        state = "not armed in this session (run claim)" if not info else (f"released ({info['released']})" if info.get("released") else f"armed, {info.get('blocks', 0)} continues")
        print(f"<!-- auto-continue: {state}{'; waiting on ' + fm['waiting_on'] if fm.get('waiting_on') else ''} -->")


@functools.lru_cache(maxsize=1)
def _hook_module():
    spec = importlib.util.spec_from_file_location("marathon_stop_hook", Path(__file__).resolve().parent / "stop_hook.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def phase_key(phase: str | None) -> str:
    return _hook_module().phase_key(phase)


def phase_todo(phase: str | None) -> tuple:
    """The few things to do in this phase: one table in stop_hook.py, shown by the hook and by status."""
    hook = _hook_module()
    return hook.PHASE_TODO[hook.phase_key(phase)]


def user_problems(d: Path) -> tuple[int, int, int]:
    """CHARTER rows `| U<n> | words | how to reproduce | status | evidence |`: (fixed with evidence, total, fixed without evidence)."""
    p = d / "CHARTER.md"
    if not p.exists():
        return 0, 0, 0
    fixed = total = unproven = 0
    for _, rest in re.findall(r"^\|\s*(U\d+)\s*\|(.*)\|\s*$", p.read_text(encoding="utf-8-sig"), re.M):
        cells = [c.strip() for c in rest.split("|")]
        if not cells or not cells[0]:
            continue  # the empty template row
        total += 1
        done = len(cells) > 2 and re.match(r"\s*(fixed|已修|修好)", cells[2], re.I) and not re.search(r"not|未|没", cells[2], re.I)
        if done and len(cells) > 3 and cells[3] not in ("", "-", "–"):
            fixed += 1
        elif done:
            unproven += 1
    return fixed, total, unproven


def charter_pass_total(d: Path) -> float | None:
    """The pass mark, or None when there is no CHARTER or its scores are report-only."""
    try:
        text = (d / "CHARTER.md").read_text(encoding="utf-8-sig")
    except OSError:
        return None
    if report_only_rounds(text) is not None:
        return None
    m_ = re.search(r"^PASS_TOTAL:\s*([\d.]+)", text, re.M)
    return float(m_.group(1)) if m_ else DEFAULT_PASS_TOTAL


def charter_max_rounds(d: Path) -> int | None:
    """max_rounds of a report-only CHARTER, else None."""
    try:
        return report_only_rounds((d / "CHARTER.md").read_text(encoding="utf-8-sig"))
    except OSError:
        return None


def stop_value(row: dict, weights: dict | None = None) -> float:
    """One round's stop-rule score on the 0-10 scale: the reviewers' mean publishable (stop_mean), else the merged
    publishable, else total / 10 when the rubric has no publishable key."""
    if row.get("stop_mean"):
        return float(row["stop_mean"])
    dims = json.loads(row.get("dims") or "{}")
    if (weights is None or STOP_KEY in weights) and dims.get(STOP_KEY) is not None:
        return float(dims[STOP_KEY])
    return float(row["total"]) / 10


def stop_series(num: list[dict], rules: dict | None) -> list[float]:
    return [stop_value(r, (rules or {}).get("weights")) for r in num]


def delivery_summary(rules: dict | None, major: int) -> str:
    """The lines a report-only delivery leads with: open majors and the user's score (both reference only, never a hold)."""
    u = ((rules or {}).get("user") or [None])[-1]
    user = "none recorded" if not u else "USER_GO" if u["score"] is None else f"{u['score']:g}/100 on {u['sha'][:7]}"
    return (f"{RO_DONE}: open major problems {major} (list each one first in the delivery summary) · "
            f"user score {user} (reference only)")


def stop_label(rules: dict | None) -> str:
    return STOP_KEY if STOP_KEY in ((rules or {}).get("weights") or {STOP_KEY: 1}) else "total/10"


def stop_rule(scores: list[float], rounds_used: int, max_rounds: int, key: str = STOP_KEY) -> tuple[str, str]:
    """Report-only stop rule (STOP_RULE): (line, verdict). Stop after max_rounds rounds (the final gate included) or when
    the reviewers' mean publishable (0-10) gained less than STOP_GAIN over the previous scored round."""
    gain = scores[-1] - scores[-2] if len(scores) >= 2 else None
    line = f"{rounds_used}/{max_rounds} rounds used" + (f" · last {key} gain {gain:+.2f} (stop under +{STOP_GAIN:g})" if gain is not None else "")
    if rounds_used >= max_rounds:
        return line, f"stop: {rounds_used} of {max_rounds} rounds used; deliver the best draft with the open problems"
    if gain is not None and gain < STOP_GAIN:
        return line, (f"stop: {key} {gain:+.2f} is under +{STOP_GAIN:g} over the previous round (with a blind panel, also "
                      "check its rank is unchanged); deliver the best draft with the open problems")
    return line, f"keep going: {max_rounds - rounds_used} round(s) left"


def pc_load() -> str:
    """This PC's load in one line from an optional load_limits.py next to this script (its describe()); empty without it."""
    try:
        spec = importlib.util.spec_from_file_location("marathon_load_limits", Path(__file__).resolve().parent / "load_limits.py")
        g = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(g)
        return str(g.describe() or "")
    except Exception:
        return ""


def stale_workers(d: Path, minutes: float = 30) -> list[str]:
    """Running workers with no new output (their report or .tmp/<id>/) for `minutes`."""
    out, t_now = [], time.time()
    for r in read_workers(d):
        if not r.get("started") or r.get("ended") or r.get("status") in TERMINAL_WORKER_STATUSES:
            continue
        started = parse_time(r["started"])
        if not started:
            continue
        seen = [started.timestamp()]
        rep = r.get("report") or ""
        if rep:
            rp = Path(rep) if os.path.isabs(rep) else d / rep
            if rp.exists():
                seen.append(rp.stat().st_mtime)
        reports = d / ".tmp" / "reports"
        if reports.is_dir():
            seen += [f.stat().st_mtime for f in reports.glob(glob.escape(r["id"]) + ".*") if f.is_file()]
        scratch = d / ".tmp" / r["id"]
        if scratch.is_dir():
            for i, f in enumerate(scratch.rglob("*")):
                if i > 500:
                    break
                if f.is_file():
                    seen.append(f.stat().st_mtime)
        idle = (t_now - max(seen)) / 60
        if idle >= minutes:
            out.append(f"{r['id']} ({idle:.0f} min)")
    return out


# ---------- progress report (fact sheet for the progress skill) ----------
BOOKKEEPING = (".", ":!STATE.md", ":!DECISIONS.md", ":!PROMPTS.md", ":!CHARTER.md", ":!REPORTS.md", ":!audits", ":!research")
ARCHIVE_MARKER = "# Older decisions and log"


def marathon_archive(d: Path) -> bool:
    p = d / "DECISIONS.md"
    return p.exists() and p.read_text(encoding="utf-8-sig").splitlines()[:1] == [ARCHIVE_MARKER]


def bookkeeping(d: Path):
    return BOOKKEEPING if not (d / "DECISIONS.md").exists() or marathon_archive(d) else tuple(x for x in BOOKKEEPING if x != ":!DECISIONS.md")


WAIT_MAX_MIN, BUNDLE = 90, r"assets/[\w.-]+?-[\w-]{6,}\.js"
KEEP_WARM_MIN = float(os.environ.get("MARATHON_KEEP_WARM_MIN") or 55)   # inside the 1-hour prompt cache
KEEP_WARM_HOURS, KEEP_WARM_MIN_CONTEXT = 12, 80_000   # past these a cold rewrite is cheaper than more stops


def parse_time(s: str) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(s.strip()[:16])
    except (ValueError, AttributeError):
        return None


def ago(t: dt.datetime) -> str:
    h = (now() - t).total_seconds() / 3600
    return f"{h * 60:.0f} min" if h < 1 else f"{h:.1f} h"


def charter_goal(d: Path) -> str:
    p = d / "CHARTER.md"
    if not p.exists():
        return ""
    m = re.search(r"^## Goal\n+(.+?)(?:\n\n|\n## |\Z)", p.read_text(encoding="utf-8-sig").replace("\r\n", "\n"), re.S | re.M)
    g = " ".join(m.group(1).split()) if m else ""
    return g if len(g) <= 240 else g[:237] + "…"


def live_check(url: str, d: Path) -> tuple[str, list[str]]:
    import urllib.request
    flags = []
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "marathon-report"})
        with urllib.request.urlopen(req, timeout=10) as r:
            code, html = r.status, r.read(400_000).decode("utf-8", "replace")
    except Exception as e:  # HTTPError (401/404/500), timeouts, DNS: report it, never fail the report
        code, html = getattr(e, "code", None), ""
        if code is None:
            return f"{url} → not reachable ({type(e).__name__})", [f"live link not reachable: {url}"]
    line = f"{url} → HTTP {code}"
    if 'type="password"' in html:
        return line + ", password page (bundle not compared; open it with the Playwright profile to see the build)", flags
    if code != 200:
        flags.append(f"live link answers HTTP {code}" + (" (password page?)" if code in (401, 403) else ""))
    live = re.findall(BUNDLE, html)
    local_html = d / "dist" / "index.html"
    local = re.findall(BUNDLE, local_html.read_text(encoding="utf-8", errors="replace")) if local_html.exists() else []
    if live:
        line += f", bundle {live[0].split('/')[-1]}"
        if local:
            same = set(live) == set(local)
            line += " = local dist/" if same else f" ≠ local dist/ ({local[0].split('/')[-1]})"
            if not same:
                flags.append("live site is not the local dist/ build (a newer build is unreleased, or the release did not land)")
    return line, flags


def bar(frac: float, width: int = 20) -> str:
    n = max(0, min(width, round(frac * width)))
    return "█" * n + "░" * (width - n)


def spark(vals: list[float], top: float | None = None) -> str:
    ticks = "▁▂▃▄▅▆▇█"
    lo, hi = min(vals), max(vals + [top or 0])   # scaled up to the pass mark, so the gap to the goal stays visible
    return "".join(ticks[3] if hi == lo else ticks[round((v - lo) / (hi - lo) * 7)] for v in vals)


def pace(totals: list[float], pass_total: float | None) -> tuple[str, str] | None:
    """Points per round over the last 3 rounds, rounds left to the pass mark, and a keep-going/stop verdict on the plateau rule."""
    last = totals[-3:]
    if len(last) < 2:
        return None
    per = (last[-1] - last[0]) / (len(last) - 1)
    line = f"{per:+.1f}/round"
    if pass_total is not None:
        if last[-1] >= pass_total:
            line += f" · {pass_total:g} reached"
        elif per > 0:
            line += f" · {pass_total:g} in ~{math.ceil((pass_total - last[-1]) / per)} rounds"
        else:
            line += f" · {pass_total:g} out of reach"
    if per >= PLATEAU_GAIN / PLATEAU_ROUNDS:
        verdict = f"keep going: {per:+.1f}/round is at or above the plateau line ({PLATEAU_GAIN / PLATEAU_ROUNDS:.1f}/round)"
    else:
        verdict = (f"plateau: {per:+.1f}/round is under {PLATEAU_GAIN / PLATEAU_ROUNDS:.1f}/round; "
                   "send the user options with a recommendation and keep working (gate.md, PLATEAU)")
    return line, verdict


def rate(num: list[dict], fm: dict) -> str | None:
    """Points per work hour over the last 3 scored rounds that recorded their hours, and what the hours left would buy at that rate."""
    rec = [(float(r["total"]), float(r["hours"])) for r in num[-3:] if (r.get("hours") or "").strip()]
    if len(rec) < 2 or rec[-1][1] - rec[0][1] < 0.1:
        return None
    per = (rec[-1][0] - rec[0][0]) / (rec[-1][1] - rec[0][1])
    left = hours(fm.get("budget_hours")) - work_hours(fm)
    return f"{per:+.2f}/h" + (f" · {left:.1f} h left ≈ {per * left:+.1f}" if left > 0 else "")


def read_forecasts(d: Path) -> list[dict]:
    return [r for r in read_csv(d / "audits" / "forecasts.csv") if r.get("date")]


def forecast_lines(d: Path, num: list[dict]) -> list[str]:
    """The last recorded forecast against what happened, and the average miss of all next-gate forecasts that have an outcome."""
    fcs = read_forecasts(d)
    if not fcs:
        return []
    totals = {int(r["round"]): float(r["total"]) for r in num}
    misses = []
    for f in fcs:
        after = int(f["after_round"] or 0)
        nxt = min((k for k in totals if k > after), default=None)
        if nxt is not None and (f.get("next") or "").strip():
            misses.append((f, nxt, totals[nxt] - float(f["next"])))
    f = fcs[-1]
    head = (f"last forecast ({f['date']}, after R{f['after_round']}): next gate {f.get('next') or '?'}, "
            f"end {f.get('end') or '?'}, chance {f.get('chance') or '?'}%")
    hit = next((m for m in misses if m[0] is f), None)
    out = [head + (f" → actual R{hit[1]} {totals[hit[1]]:.1f} ({hit[2]:+.1f})" if hit else " · no new gate since")]
    if len(misses) >= 2:
        out.append(f"next-gate forecasts with an outcome: {len(misses)}, average miss {sum(abs(m[2]) for m in misses) / len(misses):.1f} points"
                   f" (bias {sum(m[2] for m in misses) / len(misses):+.1f})")
    return out


def score_data(d: Path, rows: list[dict], strict: bool = False) -> tuple[list, list, dict | None]:
    try:
        rules = charter_rules(d)
    except (SystemExit, OSError) as exc:
        if strict and isinstance(exc, OSError):
            raise
        rules = None
    num = [r for r in rows if r["round"].isdigit()]
    return num, [float(r["total"]) for r in num], rules


def visual_block(d: Path, fm: dict, rows: list[dict]) -> list[str]:
    """Text-drawn summary for the top of a progress report: bars and a score trend that read the same on phone and PC."""
    prog = hours(fm.get("progress"))
    out = [f"Progress  {bar(prog / 100)}  {prog:g}%"]
    w, budget = work_hours(fm), hours(fm.get("budget_hours"))
    if budget:
        out.append(f"Budget    {bar(w / budget)}  {w:.1f}/{budget:g} h")
    num, totals, rules = score_data(d, rows, strict=True)
    if num:
        ro = bool(rules and rules.get("report_only"))
        pass_total = rules["pass_total"] if rules else None
        goal = " · 总分只报告" if ro else f" · pass {pass_total:g}" if pass_total is not None else ""
        out.append(f"Score     {spark(totals[-8:], pass_total)}  {totals[max(0, len(totals) - 8)]:.1f} → {totals[-1]:.1f}{goal}")
        out.append("Last 3    " + " · ".join(f"R{r['round']} {float(r['total']):.1f}" for r in num[-3:]))
        if ro:  # no pass mark, so no "rounds to pass": rounds used against the cap and the stop rule instead
            line, verdict = stop_rule(stop_series(num, rules), int(num[-1]["round"]), rules["max_rounds"], stop_label(rules))
            out.append(f"Rounds    {line} · {verdict.split(':')[0]}")
        else:
            p = pace(totals, pass_total)
            if p:
                out.append("Pace      " + p[0])
        rt = rate(num, fm)
        if rt:
            out.append("Rate      " + rt)
        try:
            dims = {k: v for k, v in json.loads(num[-1]["dims"]).items() if v is not None}
        except ValueError:
            dims = {}
        if dims:
            floors = rules["floors"] if rules else {}
            low = sorted(dims.items(), key=lambda kv: kv[1])[:2]
            word = "参考 floor" if ro else "floor"
            out.append("Weakest   " + " · ".join(f"{k} {v:.1f}" + (f" ({word} {floors[k]:g})" if k in floors and v < floors[k] else "")
                                               for k, v in low))
        out += review_table(d, num[-1])[0]
    if fm.get("targets_met"):
        out.append(f"Targets   {fm['targets_met']}")
    out.append(resume_status(fm)[0])
    return out


def read_scores(d: Path) -> list[dict]:
    return [r for r in read_csv(d / "audits" / "scores.csv") if r.get("round")]


def round_reviews(d: Path, row: dict) -> tuple[list[dict], list[dict], dict]:
    """Each gate reviewer's own report for a scored round (same artifact), the confirming reviews, and the round's weights."""
    try:
        weights = json.loads(row.get("rubric") or "{}").get("weights") or {}
    except ValueError:
        weights = {}
    try:
        order = list(charter_rules(d)["weights"])
    except (SystemExit, OSError):
        order = []
    weights = dict(sorted(weights.items(), key=lambda kv: (-kv[1], order.index(kv[0]) if kv[0] in order else len(order))))
    art = (row.get("artifact") or "").removesuffix("-dirty")
    reviews, confirms = [], []
    for p in sorted((d / "audits" / f"round-{row['round']}").glob("*.md")):
        text = p.read_text(encoding="utf-8-sig", errors="replace")
        who = re.findall(r"^\s*REVIEWER:\s*(\S+)", text, re.M)   # the structured upper-case line, not prose like "Reviewer: fresh …"
        if not who or who[-1].startswith("<") or p.name.upper().startswith("ADJUDICATION"):  # "<…>" is a prompt template
            continue
        conf = re.findall(r"^\s*CONFIRM:\s*(\S+)", text, re.M)
        if conf:
            confirms.append({"reviewer": who[-1].lower(), "confirm": conf[-1].lower(), "file": p.name})
            continue
        r = parse_report(p, set(weights), set())
        n = min(len(art), len(r["artifact"] or ""))
        if r["dims"] and (not art or not r["artifact"] or (n >= 7 and art[:n] == r["artifact"][:n])):
            reviews.append(r)
    reviews.sort(key=lambda r: {"claude": 0, "gpt": 1}.get(reviewer_family(r["reviewer"]), 2))
    return reviews, confirms, weights


def weighted(dims: dict, weights: dict) -> float | None:
    ks = [k for k in weights if dims.get(k) is not None]
    return sum(weights[k] * dims[k] for k in ks) / sum(weights[k] for k in ks) * 10 if ks and sum(weights[k] for k in ks) else None


def width(s: str) -> int:
    """Characters a monospace block shows: Chinese characters take two cells."""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def cell(s: str, n: int, right: bool = False) -> str:
    pad = " " * max(0, n - width(s))
    return pad + s if right else s + pad


def review_table(d: Path, row: dict) -> tuple[list[str], list[str]]:
    """(two VISUAL lines, per-key table): each reviewer's scores beside the score used, and whose score it was."""
    reviews, _, weights = round_reviews(d, row)
    if not reviews:
        return [], []
    names = []
    for r in reviews:
        base = re.split(r"[-\d]", r["reviewer"] or "?")[0].title() or "?"
        if re.fullmatch(r"(astra|neon|fable)-[ab]", r["reviewer"] or ""):
            base = r["reviewer"].title()
        names.append(base if base not in names else f"{base}{sum(n.startswith(base) for n in names) + 1}")
    try:
        used = json.loads(row.get("dims") or "{}")
        carried = json.loads(row.get("carried") or "{}")
    except ValueError:
        used, carried = {}, {}
    ruled = "lead-ruling" in (row.get("reviewers") or "")
    both = "same" if len(names) == 2 else "all same"
    fmt = lambda v: "-" if v is None else f"{v:g}"
    kw = max(8, min(13, max(len(k) for k in weights) if weights else 8))
    line = lambda label, vals, u, src: cell(label, kw) + "".join(" " + cell(v, 5, True) for v in vals) + " " + cell(u, 5, True) + "  " + src
    lines = [f"Gate round {row['round']} · each key uses the lower score" if len(names) == 2 else f"Gate round {row['round']} · each key uses the lowest score",
             line("key", names, "used", "whose")]
    n_ruled = 0
    for k in weights:
        vals, u = [r["dims"].get(k) for r in reviews], used.get(k)
        present = [v for v in vals if v is not None]
        took = [n for n, v in zip(names, vals) if v is not None and v == u]
        if u is None:
            src = "n/a"
        elif took and len(present) > 1 and u > min(present):
            src, n_ruled = "lead ruling", n_ruled + 1
        elif len(took) == len(names) > 1:
            src = both
        elif took:
            src = "+".join(took) + (" lower" if len(present) > 1 else "")
        elif any(k in c and c[k] == u for c in carried.values()):
            src = "carried"
        else:
            src, n_ruled = ("lead ruling" if ruled else "?"), n_ruled + 1
        lines.append(line(k[:kw], [fmt(v) for v in vals], fmt(u), src))
    tots = [weighted(r["dims"], weights) for r in reviews]
    lines.append(line("total", ["-" if t is None else f"{t:.1f}" for t in tots], f"{float(row['total']):.1f}", "from used"))
    crits = [r["critical"] for r in reviews]
    crit, top = int(row.get("critical") or 0), max([c or 0 for c in crits])
    took = [n for n, c in zip(names, crits) if c == crit]
    src = ("lead ruling" if crit < top else both if len(took) == len(names) > 1 else "+".join(took) + " (more)" if took else "?")
    lines.append(line("critical", [fmt(c) for c in crits], str(crit), src))
    pend = "astra-pending" in (row.get("reviewers") or "")
    visual = [f"Reviews   R{row['round']} " + " · ".join(f"{n} {'-' if t is None else f'{t:.1f}'}" for n, t in zip(names, tots))
              + (" · Astra pending" if pend else ""),
              f"Used      {float(row['total']):.1f} lower per key" + (f" · crit {top}→{crit}" if crit != top else "")
              + (f" · {n_ruled} key{'s' if n_ruled > 1 else ''} ruled" if n_ruled else "")]
    return visual, lines


CODEX_ROUTES = {"api": "API", "subscription": "Codex subscription"}
AGY_ROUTES = {"agy-local": "Google subscription (agy)"}
SUBSCRIPTION_PARTS = ("Codex runs", "Gemini runs")


def models_lines(d: Path, fm: dict, rows: list[dict], usage: dict | None) -> list[str]:
    """Which models actually ran: lead and Claude sub-agents from the transcripts, workers from workers.csv, reviewers from the gates."""
    def by_model(models: dict) -> str:
        top = sorted(((model_name(m), r["runs"]) for m, r in models.items() if not m.startswith("<")), key=lambda x: -x[1])
        return " · ".join(f"{n} ×{c}" for n, c in top)
    out = []
    lead = {m: r for m, r in (usage or {}).get("lead", {}).get("models", {}).items() if not m.startswith("<")}
    if lead:
        out.append("Lead     " + " · ".join(model_name(m, True) for m in sorted(lead, key=lambda m: -lead[m]["runs"])))
    else:
        out.append("Lead     " + (fm.get("lead_verified") or requested_lead(fm)
                                  + (" (requested)" if only_agent(fm) else " (requested; no Claude transcript)")))
    ws = read_workers(d)
    jobs = [r for r in ws if r.get("class") != "gate" and not (r.get("note") or "").startswith("bake-off ")]
    try:
        primary = "" if auto_workers(fm) else model_key({"model": worker_chain(fm)[0]}).split("/")[0]
    except SystemExit:
        primary = ""
    groups: dict = {}
    for r in jobs:
        if r.get("model"):
            g = groups.setdefault(model_key(r), {"runs": 0, "min": 0.0, "row": r})
            g["runs"] += 1
            g["min"] += hours(r.get("minutes"))
    running = sum(1 for r in jobs if r.get("status") not in TERMINAL_WORKER_STATUSES and not r.get("ended"))
    blank = sum(1 for r in jobs if not r.get("model") and r.get("status") in TERMINAL_WORKER_STATUSES)
    total_min = sum(g["min"] for g in groups.values())
    out.append(f"Workers  {len(jobs)} runs · {total_min / 60:.1f} worker-h")
    for key, g in sorted(groups.items(), key=lambda kv: -kv[1]["runs"]):
        name, eff = key.split("/")
        label = model_name(name) + ("" if eff == "unspecified" else " " + eff)
        out.append(f"  {label:<17}{g['runs']:>3} · {g['min'] / 60:.1f} h" + (" fallback" if primary and model_role(name) != model_role(primary) else ""))
    if running or blank:
        out.append("  " + " · ".join(x for x in (f"{running} running" if running else "", f"{blank} ended, no model recorded" if blank else "") if x))
    routes: dict = {}
    gemini_routes: dict = {}
    for r in ws:   # workers and gate runs: which Codex account or API route each used
        if model_family(r) == "codex":
            route = CODEX_ROUTES.get(r.get("backend") or "", r.get("backend") or "not recorded")
            routes[route] = routes.get(route, 0) + 1
        elif model_family(r) == "gemini":
            route = AGY_ROUTES.get(r.get("backend") or "", r.get("backend") or "not recorded")
            gemini_routes[route] = gemini_routes.get(route, 0) + 1
    if routes:
        out.append("Codex    " + " · ".join(f"{k} ×{v}" for k, v in sorted(routes.items(), key=lambda kv: -kv[1])))
    if gemini_routes:
        out.append("Gemini   " + " · ".join(f"{k} ×{v}" for k, v in sorted(gemini_routes.items(), key=lambda kv: -kv[1])))
    subs = (usage or {}).get("Claude sub-agents", {})
    if subs.get("runs"):
        out.append(f"Agents   {by_model(subs['models'])}")   # Claude sub-agents
    runs: list = []   # consecutive rounds with the same reviewers
    for r in rows:
        labels = [x for x in (r.get("reviewers") or "").split("+") if x and x != "lead-ruling" and not x.startswith(("missing:", "astra-pending"))]
        who = " + ".join(re.sub(r"GPT-\d+(?:\.\d+)?-(\w+)", r"\1", model_name(x)) for x in labels) or "?"   # Astra, not GPT-<version>-Astra: fits 40 columns
        if runs and runs[-1][0] == who:
            runs[-1][1].append(r["round"])
        else:
            runs.append((who, [r["round"]]))
    for who, rnds in runs[-3:]:
        span = f"Gate R{rnds[0]}" + (f"–R{rnds[-1]}" if len(rnds) > 1 else "")
        out.append(f"{span:<8} {who}")
    for r in rows:
        if r["round"].isdigit() and (d / "audits" / f"round-{r['round']}").is_dir():
            for c in round_reviews(d, r)[1]:
                out.append(f"Confirm  R{r['round']} {model_name(c['reviewer'])} · " + ("critical dismissed" if c["confirm"] == "dismiss" else c["confirm"]))
    return out


def print_lines(lines, prefix: str = "  ") -> None:
    for line in lines:
        print(prefix + line)


@functools.lru_cache(maxsize=1)
def deliverables_module():
    """deliverables.py (next to this script), the reader of a project's live links and output files."""
    path = Path(__file__).resolve().parent / "deliverables.py"
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location("progress_deliverables", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def cmd_deliver(a) -> None:
    """Record a deliverable (live link or output file/folder/glob) in STATE ## Deliverables, or remove one."""
    dm = deliverables_module()
    if not dm:
        raise SystemExit("deliverables.py not found next to marathon.py")
    d = Path(a.dir).resolve()
    fm, body = read_state(d)
    if not a.remove and not a.target:
        raise SystemExit('deliver needs <name> <url or path> (or <name> --remove)')
    body = dm.upsert(body, a.name, None if a.remove else a.target)
    write_state(d, fm, body)
    print(f"STATE Deliverables: " + (f"removed {a.name}" if a.remove else f"{a.name} · {a.target}"))
    if not a.remove:
        it = dm.resolve(d, a.name, a.target, live=False)
        if not it.get("ok"):
            print(f"⚠ {a.name}: {it['status']} (recorded anyway; the report flags it until it exists)")


def cmd_report(a) -> None:
    d = Path(a.dir).resolve()
    fm, body = read_state(d)
    if a.mark:
        text = ""
        if a.save:
            text = (a.saved_text if hasattr(a, "saved_text") else
                    sys.stdin.buffer.read().decode("utf-8-sig") if a.save == "-" else Path(a.save).read_text(encoding="utf-8-sig")).strip()
        sha = _run(["git", "-C", str(d), "rev-parse", "--short", "HEAD"])
        since = fm.get("reported_at") or fm.get("started", "")
        fm["reported_at"], fm["reported_commit"] = iso(), (sha.stdout.strip() if sha and sha.returncode == 0 else "")
        fm["reported_hours"] = f"{work_hours(fm):.2f}"
        fm["reported_score"] = next((r["total"] for r in reversed(read_scores(d)) if r["round"].isdigit()), "")
        write_state(d, fm, body)
        if a.forecast:
            kv = dict(re.findall(r"(next|end|chance)\s*=\s*([\d.]+)", a.forecast))
            if not kv:
                raise SystemExit("--forecast needs next=<score> end=<score> chance=<0-100>")
            num = [r for r in read_scores(d) if r["round"].isdigit()]
            rows_f = read_forecasts(d) + [{"date": iso(), "after_round": num[-1]["round"] if num else "0", "hours": f"{work_hours(fm):.2f}",
                                           "next": kv.get("next", ""), "end": kv.get("end", ""), "chance": kv.get("chance", "")}]
            (d / "audits").mkdir(parents=True, exist_ok=True)
            write_csv(d / "audits" / "forecasts.csv", rows_f, FORECAST_FIELDS)
        if text:
            rp = d / "REPORTS.md"
            old = rp.read_text(encoding="utf-8-sig") if rp.exists() else (
                "# Progress reports\n\nEvery progress report sent to the user, newest last (`marathon.py report --mark --save`).\n")
            atomic_write(rp, old.rstrip("\n") + f"\n\n## {iso()} · since {since[:16]}\n{text}\n")
        print(f"report recorded at {fm['reported_at']} ({fm['reported_commit'] or 'no commit'})" + ("; appended to REPORTS.md" if text else ""))
        return

    flags = []
    since = parse_time(a.since or fm.get("reported_at") or fm.get("started", "")) or now() - dt.timedelta(hours=24)
    label = "given" if a.since else ("last report" if fm.get("reported_at") else "project start")
    print(f"REPORT {d.name} · now {iso()} · since {iso(since)} ({label}, {ago(since)} ago)")
    left = hours(fm.get("budget_hours")) - work_hours(fm)
    print("RUN (open the report with this line): mode " + fm.get("mode", "balanced") + " · " + run_config(fm, short=True)[0].removeprefix("⚙ ")
          + (f" · {max(0.0, left):.1f} h of budget left" if hours(fm.get("budget_hours")) else ""))
    goal = charter_goal(d)
    if goal:
        print(f"goal: {goal}")
    rows = read_scores(d)
    print("VISUAL (paste as is inside a ``` block, right under the headline):")
    print_lines(visual_block(d, fm, rows))
    u = usage_row(d)
    num_rows = [r for r in rows if r["round"].isdigit()]
    table = review_table(d, num_rows[-1])[1] if num_rows else []
    print("REVIEWS AND MODELS (paste as is inside a second ``` block, right under the visual block):")
    print_lines(table + ([""] if table else []) + models_lines(d, fm, rows, u))

    w, budget = work_hours(fm), hours(fm.get("budget_hours"))
    running = fm.get("status") == "running"
    print(f"status {fm.get('status', '?')} · phase {fm.get('phase', '?')} · progress {fm.get('progress', '?')}% · "
          f"targets {fm.get('targets_met', '?')} · mode {fm.get('mode', 'balanced')}")
    print(f"hours {w:.1f}/{budget:g}" + (f" ({w / budget * 100:.0f}%)" if budget else ""))
    prog = hours(fm.get("progress"))
    print("eta: " + (f"~{w * (100 - prog) / prog:.1f} h left at the pace so far (rough)" if 10 <= prog < 100 and w >= 0.1 else
                     "no reliable estimate from progress: estimate the hours left from the next steps, marked as an estimate"))
    if budget and running:
        if w >= budget * (1 + BUDGET_GRACE):
            flags.append(f"budget and its {BUDGET_GRACE:.0%} allowance used up: {w:.1f}/{budget:g} h, wrap up now")
        elif w >= budget:
            flags.append(f"budget reached: {w:.1f}/{budget:g} h. Start nothing new. Finish the step in hand by "
                         f"{budget * (1 + BUDGET_GRACE):g} h, then wrap up")
        elif w >= 0.8 * budget:
            flags.append(f"budget at {w / budget * 100:.0f}% ({w:.1f}/{budget:g} h)")
    if u:
        print(f"API-equivalent: lead {usage_dollars(u['lead'])} · Claude sub-agents {usage_dollars(u['Claude sub-agents'])} "
              f"(output lower bound) · Codex {u['Codex runs']['total']:,} tokens (subscription)")
    chain = worker_chain(fm)
    print("worker models " + (f"auto ({' or '.join(chain[:2])}, by quota) > " + " > ".join(chain[2:]) if auto_workers(fm) else " > ".join(chain)))
    for key in ("metrics", "resources"):
        print(f"{key}: {fm.get(key) or '(not set)'}")
    if running and not (fm.get("metrics") and fm.get("resources")):
        flags.append("metrics/resources not set in STATE: take the numbers from the files, then `set metrics=… resources=…`")

    if rows:
        num, totals, rules = score_data(d, rows)
        new = [r for r in rows if (parse_time(r["date"]) or since) >= since]
        last = rows[-1]
        trend = " → ".join(f"R{r['round']} {float(r['total']):.1f}" for r in num[-6:])
        print(f"gates: {trend} · last {last['result']} (critical {last['critical']}, major {last['major']}, {last['artifact']})"
              f" · {len(new)} new since")
        ro = bool(rules and rules.get("report_only"))
        if ro and num:
            line, verdict = stop_rule(stop_series(num, rules), int(num[-1]["round"]), rules["max_rounds"], stop_label(rules))
            if last["result"] == RO_DONE:
                print(delivery_summary(rules, int(last["major"] or 0)))
            print(f"scores: report only (总分只报告, no pass mark) · stop rule: {line} · {verdict}")
            if verdict.startswith("stop") and running:
                flags.append(f"report-only stop rule reached ({line}): deliver the best draft with the open problems and 2–3 options")
        p = None if ro else pace(totals, rules["pass_total"] if rules else None)
        if p:
            print(f"pace (last 3 rounds): {p[0]} · {p[1]}")
        rt = rate(num, fm)
        print(f"rate (points per work hour, last 3 rounds): {rt or 'not measured yet (needs 2 rounds scored by this version, which records hours)'}")
        if label == "last report":
            before = [r for r in num if (parse_time(r["date"]) or since) < since]
            s0 = float(fm["reported_score"]) if (fm.get("reported_score") or "").strip() else (float(before[-1]["total"]) if before else None)
            dh = work_hours(fm) - hours(fm.get("reported_hours")) if fm.get("reported_hours") else None
            print("since last report: " + (f"score {s0:.1f} → {totals[-1]:.1f} ({totals[-1] - s0:+.1f})" if s0 is not None else "no earlier gate")
                  + (f" · +{dh:.1f} work h" if dh is not None else ""))
        for l in forecast_lines(d, num):
            print(l)
        if not ro and len(totals) > PLATEAU_ROUNDS and totals[-1] - totals[-1 - PLATEAU_ROUNDS] < PLATEAU_GAIN:
            flags.append(f"score plateau: +{totals[-1] - totals[-1 - PLATEAU_ROUNDS]:.1f} over the last {PLATEAU_ROUNDS} rounds")
    else:
        print("gates: none scored yet")
    scored = {r["round"] for r in rows}
    for rd in sorted((d / "audits").glob("round-*"), key=lambda p: int(re.sub(r"\D", "", p.name) or 0)):
        n = rd.name.split("-", 1)[1]
        if n not in scored:
            print(f"gate R{n}: {'report written, not scored' if (rd / 'gate.md').exists() else 'prompt ready, no report yet'}")

    known = {}
    if fm.get("link") and not a.no_live:
        line, fl = live_check(fm["link"], d)
        print("live " + line)
        flags += fl
        code = re.search(r"HTTP (\d+)", line)
        n = int(code.group(1)) if code else 0
        known[fm["link"]] = (f"HTTP {n}" + (" (password page)" if n in (401, 403) else "") if n else "not reachable", 0 < n < 400 or n in (401, 403))
    dm = deliverables_module()
    if dm:
        out, fl = dm.lines(d, live=not a.no_live, known=known)
        print("DELIVERABLES (list every one under 成品 / Deliverables, as printed, links included):")
        print_lines(out)
        flags += [f for f in fl if not (fm.get("link") and fm["link"] in f)]

    inside = _run(["git", "-C", str(d), "rev-parse", "--is-inside-work-tree"])
    if inside and inside.returncode == 0:
        rc = fm.get("reported_commit") if label == "last report" else ""   # exact range when the last report recorded its commit
        rng = [f"{rc}..HEAD"] if rc and getattr(_run(["git", "-C", str(d), "cat-file", "-e", rc]), "returncode", 1) == 0 else [f"--since={since.isoformat()}"]
        lg = _run(["git", "-C", str(d), "log", *rng, "--format=%h %ad %s", "--date=format:%m-%d %H:%M"])
        commits = lg.stdout.strip().splitlines() if lg and lg.returncode == 0 else []
        print(f"commits since: {len(commits)}")
        print_lines(commits[:8])
        if len(commits) > 8:
            print(f"  … {len(commits) - 8} older")
        lt = _run(["git", "-C", str(d), "log", "-1", "--format=%ct"])
        if running and lt and lt.returncode == 0 and lt.stdout.strip():
            last_c = dt.datetime.fromtimestamp(int(lt.stdout.strip()))
            if (now() - last_c).total_seconds() > 3 * 3600:
                flags.append(f"no commit for {ago(last_c)} while running")
        st = _run(["git", "-C", str(d), "status", "--porcelain", "--", *bookkeeping(d)])
        dirty = [l for l in (st.stdout.splitlines() if st and st.returncode == 0 else []) if l.strip()]
        if dirty:
            mod = [l for l in dirty if not l.startswith("??")]
            names = [l[3:].strip().strip('"') for l in dirty]
            mt = [(d / n).stat().st_mtime for n in names if (d / n).exists()]
            oldest = dt.datetime.fromtimestamp(min(mt)) if mt else None
            print(f"uncommitted: {len(mod)} modified, {len(dirty) - len(mod)} untracked" + (f", oldest change {ago(oldest)} ago" if oldest else ""))
            print_lines(names[:5])
            if mod and oldest and (now() - oldest).total_seconds() > 3600:
                flags.append(f"uncommitted product changes ({len(mod)} files), the oldest {ago(oldest)} old")
        else:
            print("uncommitted: none")

    nxt = [re.sub(r"^(- |\d+\. )", "", l.strip()) for l in section_lines(body, "Next 3 steps") if re.match(r"^(- |\d+\. )\S", l.strip())]
    print(f"next: {fm.get('next') or '(empty)'}")
    print_lines(nxt, "  - ")
    if not fm.get("next") and not nxt:
        flags.append("no next step recorded")
    if fm.get("waiting_on"):
        ws = parse_time(fm.get("waiting_since", ""))
        print(f"waiting on: {fm['waiting_on']}" + (f" (since {iso(ws)}, {ago(ws)})" if ws else ""))
        if ws and (now() - ws).total_seconds() > WAIT_MAX_MIN * 60:
            flags.append(f"waiting for {ago(ws)} (> {WAIT_MAX_MIN} min): check the workers, or `wait --clear`")
    now_lines = [l for l in section_lines(body, "Now") if l.startswith("- ")]
    if len(now_lines) > 6:
        flags.append(f"STATE 'Now' has {len(now_lines)} bullets (old history): the next `note now` replaces it")

    day0 = since.replace(hour=0, minute=0)
    dated = [l for l in history_lines(d, body, "Decisions") if (parse_time(l[2:12]) or dt.datetime.min) >= day0]
    log = [l for l in history_lines(d, body, "Log") if (parse_time(l[2:18]) or dt.datetime.min) >= since and "was now:" not in l]
    for label, lines in (("decisions", dated), ("log", log)):
        print(f"{label} since: {len(lines)}")
        print_lines([l[2:] for l in lines[-8:]])
    parked = [l for l in section_lines(body, "Parked for the user") if l.startswith("- ")]
    print(f"parked for the user: {len(parked)} (candidates for a decision)")
    print_lines([l[2:] for l in parked])

    pr = d / "PROMPTS.md"
    if pr.exists():
        msgs = re.findall(r"^## #(\d+) · (\S+) · user\n(.*?)(?=\n## #|\Z)", pr.read_text(encoding="utf-8-sig").replace("\r\n", "\n"), re.S | re.M)
        new = [(n, " ".join(t.split())) for n, ts, t in msgs if (parse_time(ts) or dt.datetime.min) >= since]
        print(f"user messages since: {len(new)}" + (f" (#{new[0][0]}–#{new[-1][0]})" if new else ""))
        for n, t in new[-6:]:
            print(f"  #{n} {t[:110]}{'…' if len(t) > 110 else ''}")
    flags += resume_status(fm)[1]
    print("FLAGS" + ("" if flags else ": none"))
    print_lines(flags, "⚠ ")
    print("(background agents and tasks are not visible to this script: add the ones you are running)")


# ---------- overview of every marathon project on this PC ----------
def project_globs() -> list[str]:
    override = os.environ.get("MARATHON_OVERVIEW_GLOBS")
    return override.split(os.pathsep) if override else list(OVERVIEW_GLOBS)


def find_projects(days: float) -> list[Path]:
    cands = [Path(f) for pat in project_globs() for f in glob.glob(pat)]
    cands += [project / "STATE.md" for _, project in registered_projects()]
    seen, out = set(), []
    for sp in cands:
        try:
            st = sp.stat()
        except OSError:
            continue
        key = (st.st_dev, st.st_ino) if st.st_ino else str(sp.resolve()).lower()   # Deduplicate files reached through multiple paths.
        if key in seen:
            continue
        seen.add(key)
        try:
            fm, _ = read_state(sp.parent)
        except (SystemExit, OSError, ValueError):   # a STATE.md from a non-marathon project
            continue
        if fm.get("status") not in STATUSES or "phase" not in fm:
            continue
        if fm["status"] != "running" and (now().timestamp() - st.st_mtime) > days * 86400:
            continue
        out.append(sp.parent)
    return out


def last_report(d: Path) -> dict:
    rp = d / "REPORTS.md"
    if not rp.exists():
        return {}
    parts = re.split(r"^## (\S+) · since \S*\n", rp.read_text(encoding="utf-8-sig").replace("\r\n", "\n"), flags=re.M)
    if len(parts) < 3:
        return {}
    when, text = parts[-2], parts[-1].strip()
    head = next((l.strip().strip("*").strip() for l in text.splitlines() if l.startswith("**")), "")
    m = re.search(r"^\*\*(?:我的评估|My assessment)\*\*[：:]?\s*\n((?:- .+\n?)+)", text, re.M)
    assess = [l[2:].strip() for l in m.group(1).splitlines() if l.startswith("- ")] if m else []
    items = {m[1].strip(): m[2].strip() for line in assess
             if (m := re.match(r"\*\*(.+?)\*\*\s*[：:]\s*(.*)$", line))}
    if not assess:
        m = re.search(r"^\*\*(?:我的判断|My read)\*\*[：:]\s*(.+)$", text, re.M)
        assess = [m.group(1).strip()] if m else []
    return {"at": when, "headline": head, "assessment": assess, "items": items}


STATUS_WORDS = {"顺利": "ok", "On track": "ok", "一般": "mid", "Mixed": "mid", "有风险": "risk", "At risk": "risk", "偏离": "off", "Off track": "off"}


def item(items: dict, *keys: str) -> str:
    return next((items[k] for k in keys if items.get(k)), "")


def overall(x: dict) -> tuple[str, str, bool]:
    """(word, tone, estimated): the 总体 word from the last structured report, else an estimate from the numbers."""
    o = item(x["last_report"].get("items", {}), "总体", "Overall")
    for w, tone in STATUS_WORDS.items():
        if o.startswith(w):
            return w, tone, False
    if x["status"] == "done":
        return "已收尾", "ok", False
    if not x["scores"]:
        return "太早", "mid", True
    if x["pace"].startswith("-") or "out of reach" in x["pace"] or x["verdict"].startswith("plateau"):
        return "有风险", "risk", True
    return "一般", "mid", True


def age_text(ts: str) -> tuple[str, float]:
    t = parse_time(ts)
    if not t:
        return "还没有报告", 1e9
    h = (now() - t).total_seconds() / 3600
    return (f"{max(1, round(h * 60))} 分钟前" if h < 1 else f"{h:.0f} 小时前" if h < 48 else f"{h / 24:.0f} 天前"), h


def suggestions(items: dict) -> list[str]:
    out = [item(items, f"建议 {i}", f"建议{i}", f"Recommendation {i}") for i in (1, 2, 3)]
    out = [s for s in out if s]
    return out or ([item(items, "建议", "Recommendation")] if item(items, "建议", "Recommendation") else [])


def project_summary(d: Path) -> dict:
    fm, _ = read_state(d)
    num, totals, rules = score_data(d, read_scores(d))
    ro = bool(rules and rules.get("report_only"))
    if ro and num:
        p = stop_rule(stop_series(num, rules), int(num[-1]["round"]), rules["max_rounds"], stop_label(rules))
    else:
        p = pace(totals, rules["pass_total"] if rules else None) if totals else None
    session = ""
    for path, project in registered_projects():
        if project.resolve() == d.resolve():
            session = path.stem
    prog = hours(fm.get("progress"))
    return {"name": d.name, "dir": str(d), "goal": charter_goal(d), "status": fm.get("status", ""), "phase": fm.get("phase", ""),
            "progress": prog, "hours": round(work_hours(fm), 1), "budget": hours(fm.get("budget_hours")),
            "targets": fm.get("targets_met", ""), "pass": rules["pass_total"] if rules else None, "report_only": ro,
            "scores": [[int(r["round"]), float(r["total"])] for r in num[-8:]], "pace": p[0] if p else "", "verdict": p[1] if p else "",
            "rate": rate(num, fm) or "", "link": fm.get("link", ""), "waiting_on": fm.get("waiting_on", ""), "next": fm.get("next", ""),
            "reported_at": fm.get("reported_at", ""), "last_report": last_report(d), "cli_session": session,
            "updated": iso(dt.datetime.fromtimestamp((d / "STATE.md").stat().st_mtime))}


def spark_svg(scores: list, pass_total: float | None) -> str:
    w, h, pad = 120, 40, 3
    if not scores:
        return (f'<svg width="{w}" height="{h}" aria-hidden="true"><line x1="0" y1="{h / 2}" x2="{w}" y2="{h / 2}" '
                f'stroke="var(--border-strong)" stroke-dasharray="3 3"/></svg>')
    vals = [t for _, t in scores] + ([pass_total] if pass_total else [])
    lo, hi = min(vals) - 2, max(vals) + 1
    x = lambda i: w / 2 if len(scores) == 1 else pad + i * (w - 2 * pad) / (len(scores) - 1)
    y = lambda v: h - pad - (v - lo) / (hi - lo) * (h - 2 * pad)
    pts = " ".join(f"{x(i):.1f},{y(t):.1f}" for i, (_, t) in enumerate(scores))
    line = (f'<line x1="0" x2="{w}" y1="{y(pass_total):.1f}" y2="{y(pass_total):.1f}" stroke="var(--text-warning)" '
            f'stroke-dasharray="3 3"/>') if pass_total else ""
    return (f'<svg width="{w}" height="{h}" role="img" aria-label="分数趋势">{line}'
            f'<polyline points="{pts}" fill="none" stroke="var(--text-accent)" stroke-width="2"/>'
            f'<circle cx="{x(len(scores) - 1):.1f}" cy="{y(scores[-1][1]):.1f}" r="3" fill="var(--text-accent)"/></svg>')


STATUS_ZH = {"running": "进行中", "paused": "暂停", "blocked": "卡住", "intake": "准备中", "done": "已结束"}
TONE_CSS = {"ok": ("--bg-success", "--text-success"), "mid": ("--surface-1", "--text-secondary"),
            "risk": ("--bg-warning", "--text-warning"), "off": ("--bg-danger", "--text-danger")}


def widget_html(projs: list[dict], sessions: dict) -> str:
    e = html.escape
    cards = []
    for x in projs:
        word, tone, est = overall(x)
        bg, fg = TONE_CSS[tone]
        items = x["last_report"].get("items", {})
        sugs = suggestions(items)
        nm = x["name"]
        age, age_h = age_text(x["reported_at"])
        stale = x["status"] == "running" and 6 < age_h < 1e8
        sess = sessions.get(x["dir"]) or sessions.get(x["name"]) or {}
        sid, label = sess.get("id", ""), sess.get("title") or x["name"]
        tag = f"［会话 {sid}］" if sid else "［会话未找到］"
        left = max(0.0, x["budget"] - x["hours"])
        l3 = " · ".join(f'R{r} <b style="font-weight:500">{t:.1f}</b>' for r, t in x["scores"][-3:]) or "还没评过分"
        pace = x["pace"].replace("/round", "/轮").replace(" in ~", " 约需 ").replace(" rounds", " 轮").replace(" out of reach", " 照现在到不了").replace(" reached", " 已达到")
        rows = []
        for k, v in (("目标", item(items, "目标", "Goal")), ("卡点", item(items, "卡点", "Main problem")),
                     ("改计划", item(items, "改计划", "Plan change")), ("新发现", item(items, "新发现", "New insight"))):
            if v:
                rows.append(f'<dt>{k}</dt><dd>{e(v)}</dd>')
        rows += [f'<dt>建议 {i}</dt><dd>{e(v)}</dd>' for i, v in enumerate(sugs, 1)]
        if not rows:
            rows.append(f'<dt>上次</dt><dd>{e(x["last_report"].get("headline") or "还没有报告")}</dd>')
        btns = []
        if sugs:
            btns.append(f'<button data-p="{e(f"转告「{nm}」：同意建议 1（{sugs[0]}）{tag}")}">同意建议 1 ↗</button>')
        btns.append(f'<button data-p="{e(f"让「{nm}」现在按新格式汇报一次进度{tag}")}">让它汇报 ↗</button>')
        btns.append(f'<button data-p="{e(f"打开「{nm}」的会话{tag}")}">去会话 ↗</button>')
        cards.append(f'''<div class="c"><div class="t"><span class="n">{e(x["name"])}</span><span class="chip" style="background:var({bg});color:var({fg})">{word}{"（估）" if est else ""}</span></div>
<div class="g">{e(x["goal"][:60] + ("…" if len(x["goal"]) > 60 else ""))}</div>
<div class="r"><span>进度</span><div class="b"><i style="width:{min(100, x["progress"]):g}%"></i></div><span>{x["progress"]:g}%</span></div>
<div class="r"><span>预算</span><div class="b"><i class="u" style="width:{min(100, x["hours"] / x["budget"] * 100) if x["budget"] else 0:.0f}%"></i></div><span>{x["hours"]:g}/{x["budget"]:g} h</span></div>
<div class="s">{spark_svg(x["scores"], x["pass"])}<div>{l3}<br>{e(pace) or "—"}<br>{f"及格 {x['pass']:g} · " if x["pass"] else "总分只报告 · " if x.get("report_only") else ""}剩 {left:.1f} h</div></div>
<dl>{"".join(rows)}</dl>
<div class="a{" w" if stale or not x["reported_at"] else ""}">报告：{age}{"，已过时" if stale else ""} · {STATUS_ZH.get(x["status"], x["status"])}</div>
<div class="k">{"".join(btns)}</div></div>''')
    return ('''<h2 class="sr-only">所有 marathon 项目的进度卡片：状态、进度、预算、分数趋势和建议</h2>
<style>.ov{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:12px;padding:.5rem 0}
.c{background:var(--surface-2);border:.5px solid var(--border);border-radius:12px;padding:1rem 1.25rem;display:flex;flex-direction:column;gap:8px;font-size:13px}
.t{display:flex;justify-content:space-between;align-items:center;gap:8px}.n{font-weight:500;font-size:16px}
.chip{font-size:12px;padding:2px 10px;border-radius:var(--radius);white-space:nowrap}.g{color:var(--text-secondary)}
.r{display:grid;grid-template-columns:32px minmax(0,1fr) auto;gap:8px;align-items:center;color:var(--text-secondary);font-size:12px}
.b{height:6px;background:var(--surface-1);border-radius:3px;overflow:hidden}.b i{display:block;height:100%;background:var(--text-accent)}.b i.u{background:var(--text-muted)}
.s{display:flex;gap:10px;align-items:center;color:var(--text-secondary);font-size:12px;line-height:1.5}.s svg{flex:0 0 120px}
dl{margin:0;display:grid;grid-template-columns:44px minmax(0,1fr);gap:3px 8px}dt{color:var(--text-secondary)}dd{margin:0}
.a{font-size:12px;color:var(--text-muted)}.a.w{color:var(--text-warning)}.k{display:flex;flex-wrap:wrap;gap:6px;margin-top:auto}.k button{font-size:13px}</style>
<div class="ov">''' + "\n".join(cards) + '''</div>
<script>document.querySelectorAll('.k button').forEach(b=>b.addEventListener('click',()=>sendPrompt(b.dataset.p)));</script>''')


def markdown_table(projs: list[dict], sessions: dict) -> str:
    out = ["| 项目 | 总体 | 进度 / 预算 | 最近三轮 / 速度 | 建议 1（报告时间） |", "|---|---|---|---|---|"]
    for x in projs:
        word, _, est = overall(x)
        sess = sessions.get(x["dir"]) or sessions.get(x["name"]) or {}
        name = f'[{x["name"]}](#{sess["id"]})' if sess.get("id") else x["name"]
        l3 = " · ".join(f"{t:.1f}" for _, t in x["scores"][-3:]) or "还没评分"
        pace = x["pace"].split(" · ")[0].replace("/round", "/轮") if x["pace"] else ""
        sugs = suggestions(x["last_report"].get("items", {}))
        head = x["last_report"].get("headline", "")
        sug = sugs[0] if sugs else (f"上次：{head}" if head else "")
        age, _ = age_text(x["reported_at"])
        cell = f"{sug.replace('|', '/')[:60]}（{age}）" if sug else age
        out.append(f'| {name} | {word}{"（估）" if est else ""} | {x["progress"]:g}% · {x["hours"]:g}/{x["budget"]:g} h | {l3}'
                   f'{" · " + pace if pace else ""} | {cell} |')
    return "\n".join(out)


def cmd_overview(a) -> None:
    order = {"running": 0, "blocked": 1, "paused": 2, "intake": 3, "done": 4}
    best = {}
    for x in (project_summary(d) for d in find_projects(a.days)):
        goal = x["goal"] if x["goal"] and not x["goal"].startswith("<") else ""   # "<…>" is the unfilled template
        key = x["link"] or goal or x["dir"]   # an old copy of a project in another folder has the same live link or goal
        if key not in best or (order.get(x["status"], 9), "~" + best[key]["updated"]) < (order.get(best[key]["status"], 9), "~" + x["updated"]):
            best[key] = x
    projs = sorted(best.values(), key=lambda x: (order.get(x["status"], 9), x["name"]))
    sessions = json.loads(Path(a.sessions).read_text(encoding="utf-8-sig")) if a.sessions else {}
    if a.widget or a.markdown:
        if a.widget:
            Path(a.widget).write_text(widget_html(projs, sessions), encoding="utf-8")
            print(f"widget written to {a.widget} ({len(projs)} projects)")
        if a.markdown:
            print(markdown_table(projs, sessions))
        return
    if a.json:
        print(json.dumps(projs, ensure_ascii=False, indent=1))
        return
    print(f"OVERVIEW · {len(projs)} marathon project(s) · now {iso()} (running, or touched in the last {a.days:g} days)")
    for x in projs:
        sc = " · ".join(f"R{r} {t:.1f}" for r, t in x["scores"][-3:]) or "no gate yet"
        print(f"\n{x['name']} · {x['status']} · {x['progress']:g}% · {x['hours']}/{x['budget']:g} h · targets {x['targets'] or '?'}"
              + (f" · pass {x['pass']:g}" if x["pass"] else " · scores report only" if x.get("report_only") else ""))
        print(f"  dir {x['dir']}" + (f" · session {x['cli_session'][:8]}" if x["cli_session"] else ""))
        print(f"  last 3: {sc}" + (f" · pace {x['pace']}" if x["pace"] else "") + (f" · rate {x['rate']}" if x["rate"] else ""))
        lr = x["last_report"]
        if lr:
            print(f"  last report {lr['at']}: {lr['headline'][:160]}")
            print_lines([l[:160] for l in lr["assessment"][:7]], "    ")
        else:
            print("  no saved report yet")
        print(f"  next: {x['next'][:160]}" + (f" · waiting on {x['waiting_on']}" if x["waiting_on"] else ""))


# ---------- gate scoring ----------
INT = r"(\d+)(?![\d.])"


def charter_rules(d: Path) -> dict:
    text = (d / "CHARTER.md").read_text(encoding="utf-8-sig")

    def kv(name):
        m = re.search(rf"^{name}:\s*(.+)$", text, re.M)
        return {k: float(v) for k, v in re.findall(r"([a-z0-9_]+)\s*=\s*([\d.]+)", m.group(1))} if m else {}

    weights = kv("RUBRIC")
    if not weights:
        raise SystemExit("INVALID: CHARTER.md has no 'RUBRIC: key=weight, ...' line")
    floors = {k: DEFAULT_FLOOR for k in weights} | kv("FLOOR")
    na = re.search(r"^NA:[ \t]*(.*)$", text, re.M)
    allowed_na = set(re.findall(r"[a-z0-9_]+", na.group(1))) if na else set()
    t = re.search(r"^PASS_TOTAL:\s*([\d.]+)", text, re.M)
    rows = re.findall(r"^\|\s*(G\d+)\s*\|(.*)\|\s*$", text, re.M)
    met = sum(1 for _, rest in rows if "✅" in rest.split("|")[-1])
    rules = {"weights": weights, "floors": floors, "na": allowed_na, "pass_total": float(t.group(1)) if t else DEFAULT_PASS_TOTAL,
             "targets": (met, len(rows))}
    fmt = re.search(r"^Format:\s*([a-z]+)", text, re.M)  # the template's "<talk | …>" placeholder is not a format
    if fmt:
        rules["format"] = fmt.group(1)
    max_rounds = report_only_rounds(text)
    if max_rounds is not None:  # scores are reference only: no pass mark; floors are kept for display ("参考")
        rules |= {"pass_total": None, "report_only": True, "max_rounds": max_rounds}
    # The user's own ratings (references/review-principles.md): "USER_SCORE: 62.5 sha=…" (a range 60-65 counts as
    # its midpoint) or "USER_GO: sha=…" (explicit approval). The last valid line is the current one.
    users, bad = [], []
    for line in re.findall(r"^[-*]?\s*(USER_(?:SCORE|GO):[^\n]*)", text, re.M):
        sha = re.search(r"\bsha=([0-9a-fA-F]{7,40})\b", line)
        score = re.match(r"USER_SCORE:\s*(\d+(?:\.\d+)?)(?:\s*[-–~]\s*(\d+(?:\.\d+)?))?", line)
        if sha and line.startswith("USER_GO:"):
            users.append({"score": None, "sha": sha.group(1)})
        elif sha and score:
            users.append({"score": (float(score.group(1)) + float(score.group(2) or score.group(1))) / 2, "sha": sha.group(1)})
        else:
            bad.append(line.strip())
    return rules | ({"user": users} if users else {}) | ({"user_bad": bad} if bad else {})


def report_keys(path: Path) -> set:
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        s = line.strip().strip("`*> ")
        if s.upper().startswith("SCORES:"):
            return set(re.findall(r"([a-z0-9_]+)\s*=", s.split(":", 1)[1]))
    return set()


def parse_report(path: Path, keys: set, allowed_na: set) -> dict:
    r = {"dims": {}, "critical": None, "major": None, "artifact": None, "reviewer": None, "use": None, "problems": [], "better": []}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        s = line.strip().strip("`*> ")
        u = s.upper()
        idea = re.match(r"^[-*•\d.)\s`]*BETTER:\s*(.+)", line.strip(), re.I)
        if idea:
            r["better"].append(idea.group(1).strip().strip("`*"))
        elif u.startswith("SCORES:"):
            for k, v in re.findall(r"([a-z0-9_]+)\s*=\s*(n/a|[\d.]+)", s.split(":", 1)[1], re.I):
                r["dims"][k] = None if v.lower() == "n/a" else float(v)
        elif u.startswith("VERDICT"):
            c, mj = re.search(rf"critical\s*=\s*{INT}", s, re.I), re.search(rf"major\s*=\s*{INT}", s, re.I)
            r["critical"], r["major"] = (int(c.group(1)) if c else None), (int(mj.group(1)) if mj else None)
        elif u.startswith("ARTIFACT:"):
            r["artifact"] = s.split(":", 1)[1].strip()
        elif u.startswith("REVIEWER:"):
            r["reviewer"] = s.split(":", 1)[1].strip().lower()
        elif u.startswith("USE:"):
            v = s.split(":", 1)[1].strip().lower()
            r["use"] = "yes" if v.startswith("yes") else "no" if v.startswith("no") else None
    dims, p, name = r["dims"], r["problems"], path.name
    if keys - dims.keys():
        p.append(f"{name}: missing dimensions {sorted(keys - dims.keys())}")
    if dims.keys() - keys:
        p.append(f"{name}: unknown dimensions {sorted(dims.keys() - keys)}")
    if [k for k, v in dims.items() if v is not None and not 0 <= v <= 10]:
        p.append(f"{name}: scores outside 0-10")
    bad_na = sorted(k for k, v in dims.items() if v is None and k not in allowed_na)
    if bad_na:
        p.append(f"{name}: n/a for keys the CHARTER NA line doesn't allow {bad_na}")
    if r["critical"] is None or r["major"] is None:
        p.append(f"{name}: VERDICT line lacks whole-number critical= and major=")
    if not r["artifact"]:
        p.append(f"{name}: no 'ARTIFACT: <commit>' line")
    if not r["reviewer"]:
        p.append(f"{name}: no 'REVIEWER: <model>' line")
    return r


def current_artifact(d: Path) -> str:
    sha = _run(["git", "-C", str(d), "rev-parse", "--short", "HEAD"])
    # bookkeeping (STATE, PROMPTS, CHARTER, audits, research) changes during gating and is not part of the product
    dirty = _run(["git", "-C", str(d), "status", "--porcelain", "--untracked-files=all", "--", *bookkeeping(d)])
    s = sha.stdout.strip() if sha and sha.returncode == 0 else "uncommitted"
    return s + ("-dirty" if not dirty or dirty.returncode or dirty.stdout.strip() else "")


DISAGREE_POINTS, DISAGREE_TOTAL = 3.0, 10.0   # Opus vs GPT gap that the lead must adjudicate (decided 2026-10-19)


def reviewer_family(name: str) -> str:
    if re.search(r"\b(neon|gemini|agy)\b", name or "", re.I):
        return "gemini"
    if re.search(r"\b(astra|gpt|codex|sol\d*|luna|openai)\b", name or "", re.I):
        return "gpt"
    return "claude" if (name or "").lower().startswith("sonnet") or re.search(r"\b(claude|opus|sonnet|fable)\b", name or "", re.I) else "unknown"


def disagreements(reports: list[dict], weights: dict) -> list[str]:
    """Compare each independent pair: key ≥3, total ≥10, or critical found by only one side."""
    out = []
    tot = lambda r, keys: sum(weights[k] * r["dims"][k] for k in keys) / max(1e-9, sum(weights[k] for k in keys)) * 10
    labels = {r["reviewer"] for r in reports}
    paired = any(labels == {name + "-a", name + "-b"} for _, name, _, _ in SINGLE_PLATFORM.values())
    left = reports[:1] if paired else [r for r in reports if reviewer_family(r["reviewer"]) == "claude"]
    right = reports[1:] if paired else [r for r in reports if reviewer_family(r["reviewer"]) == "gpt"]
    for a in left:
        for b in right:
            for k in weights:
                va, vb = a["dims"].get(k), b["dims"].get(k)
                if va is not None and vb is not None and abs(va - vb) >= DISAGREE_POINTS:
                    out.append(f"key {k}: {a['reviewer']}={va:g} vs {b['reviewer']}={vb:g}")
            shared = {k for k in weights if a["dims"].get(k) is not None and b["dims"].get(k) is not None}
            if shared and abs(tot(a, shared) - tot(b, shared)) >= DISAGREE_TOTAL:
                out.append(f"total: {a['reviewer']}={tot(a, shared):.1f} vs {b['reviewer']}={tot(b, shared):.1f}")
            if bool(a["critical"]) != bool(b["critical"]):
                out.append(f"critical: {a['reviewer']}={a['critical']} vs {b['reviewer']}={b['critical']}")
    return out


def parse_adjudication(path: Path, weights: dict, *, split: list[str] | None = None, critical: int = 0, d: Path | None = None) -> tuple[dict, dict, list[str]]:
    """Validate bounded rulings and identifiable evidence; counts also holds TOTAL ACCEPTED."""
    keys, counts, problems = {}, {}, []
    if not path.exists():
        return keys, counts, [f"{path} not found"]
    evidence = (r"https?://\S+|[\w.-]+[/\\][\w./\\-]+|\b[\w.-]+:\d+\b|"
                r"[\w.-]+\.(?:py|pyi|js|jsx|ts|tsx|html|css|scss|json|md|txt|csv|tsv|xml|yaml|yml|toml|ini|cfg|"
                r"png|jpe?g|gif|webp|svg|pdf|log|sh|ps1|bat|cmd|sql|go|rs|java|c|cpp|h|hpp|cs|vue|svelte|rb|php)\b|"
                r"\b(?:screenshot|shot|step)\s*#?\s*\d+\b|\btest[_-]\w+")
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        s = line.strip().lstrip("-* ")
        if not re.match(r"(?:KEY|CRITICAL|MAJOR|TOTAL)\b", s, re.I):
            continue
        parts = re.split(r"\s+because\s+", s, maxsplit=1, flags=re.I)
        if len(parts) != 2 or len(parts[1].strip()) < 10 or not re.search(evidence, parts[1], re.I):
            problems.append(f"{path.name}: every ruling needs a because reason of at least 10 characters citing evidence")
            continue
        ruling = parts[0]
        mk = re.fullmatch(r"KEY\s+([a-z0-9_]+)\s*=\s*(\S+)", ruling, re.I)
        mc = re.fullmatch(r"(CRITICAL|MAJOR)\s*=\s*(\d+)", ruling, re.I)
        if mk:
            k = mk.group(1).lower()
            try:
                value = float(mk.group(2))
            except ValueError:
                value = float("nan")
            if k not in weights:
                problems.append(f"{path.name}: unknown key {k}")
            elif not 0 <= value <= 10:
                problems.append(f"{path.name}: KEY {k} must be 0-10")
            else:
                keys[k] = value
        elif mc:
            counts[mc.group(1).lower()] = int(mc.group(2))
        elif re.fullmatch(r"TOTAL\s+ACCEPTED", ruling, re.I):
            counts["total_accepted"] = True
        else:
            problems.append(f"{path.name}: malformed ruling (KEY 0-10; CRITICAL/MAJOR non-negative integers): {ruling}")
    if not keys and not counts:
        problems.append(f"{path.name}: no valid rulings")
    if split is not None:
        disputed = {x.split(":")[0].split()[-1] for x in split if x.startswith("key ")}
        total = any(x.startswith("total:") for x in split)
        if not total and keys.keys() - disputed:
            problems.append(f"{path.name}: no dispute covers KEY rulings {sorted(keys.keys() - disputed)}")
        if not split and not (set(counts) == {"critical"} and not keys and counts["critical"] < critical):
            problems.append(f"{path.name}: no dispute to adjudicate (only a confirmed CRITICAL reduction is allowed)")
        for k in sorted(disputed - keys.keys()):
            problems.append(f"{path.name}: no ruling for disputed key {k}")
        if any(x.startswith("critical") for x in split) and "critical" not in counts:
            problems.append(f"{path.name}: no CRITICAL ruling for the disputed critical count")
        if total and not keys and not counts.get("total_accepted"):
            problems.append(f"{path.name}: no KEY ruling or TOTAL ACCEPTED ruling for the total dispute")
        if counts.get("critical", critical) < critical and not confirmed_dismissal(d, path):
            problems.append(f"{path.name}: lowering CRITICAL needs CONFIRMED BY <file path> to a confirming fresh review "
                            "containing REVIEWER: and CONFIRM: dismiss")
    return keys, counts, problems


def resolve_artifact(d: Path, ref: str) -> str | None:
    r = _run(["git", "-C", str(d), "rev-parse", "--verify", "--end-of-options", ref + "^{commit}"])
    return r.stdout.strip() if r and r.returncode == 0 else None


def gate_reviewers(fm: dict, reviewers: list[str], final: bool, pending: bool, reason: str, rnd: str = "") -> tuple[str, list[str]]:
    validate_platform(fm)
    expected = only_reviewers(fm)
    if expected:
        problems = []
        if sorted(reviewers) != sorted(expected):
            problems.append(f"{fm['profile']} needs exactly two independent reviews: {' and '.join(expected)}")
        if pending or reason:
            problems.append(f"{fm['profile']} requires both reviews every round; no pending or missing reviewer")
        return "", problems
    gate = run_value(fm, "gate") or DEFAULT_GATE
    claude = gate_claude(gate)
    gate = f"{claude}+astra" if final else gate
    families = {f: {r for r in reviewers if r.lower().startswith(model)}
                for f, model in (("claude", claude), ("gpt", "astra"))}
    required = {"claude": 1} | ({"gpt": 1} if gate.endswith("+astra") else {})
    # With Astra in the gate, Claude joins round 1, every third regular round and the final; Astra scores the others alone.
    claude_labels = any(r.lower().startswith(("fable", "opus", "sonnet")) for r in reviewers)
    if not final and gate.endswith("+astra") and rnd.isdigit() and int(rnd) != 1 and int(rnd) % 3 and not claude_labels:
        required = {"gpt": 1}
    missing = [f for f, n in required.items() if len(families[f]) < n]
    problems = ["reviewer labels must not contain +"] if any("+" in r for r in reviewers) else []
    # The fable gate means Fable 5.2 or later: an older Fable label (fable-5, fable-5.1) does not fill the slot.
    old_fable = [r for r in reviewers if (v := re.match(r"fable[-_]?(\d+)(?:[.-](\d+))?(?![\d.])", r.lower())) and (int(v[1]), int(v[2] or 0)) < (5, 2)]
    if claude == "fable" and old_fable:
        problems.append(f"{', '.join(old_fable)}: the fable gate needs Fable 5.2 or later (the bare 'fable' alias on an older CLI is Fable 5.1; use claude-fable-5-2)")
    if reason and len(reason.strip()) < 10:
        problems.append("--missing-reason must contain at least 10 characters")
    if pending and (final or missing != ["gpt"] or not families["claude"]):
        problems.append(f"--astra-pending is allowed only when Astra is the missing reviewer and {claude.title()} is present")
    if missing and not (pending and not final and missing == ["gpt"] and families["claude"]):
        allowed = bool(reason and len(reason.strip()) >= 10)
        if final:
            allowed = allowed and missing == ["gpt"] and len(families["claude"]) >= 2
        if not allowed:
            problems.append(f"gate {gate} needs required reviewer models ({claude}/claude, astra/gpt): {', '.join(missing)}" +
                            (f"; final gate needs two different reviewers, or two distinct {claude.title()} reviewers and --missing-reason for Astra" if final else
                             "; supply the reports, --astra-pending for Astra only, or --missing-reason"))
    return "".join(f"+missing:{f}" for f in missing) if reason else "", problems


def confirmed_dismissal(d: Path, path: Path) -> bool:
    for ref in re.findall(r"^\s*CONFIRMED BY\s+(.+?)\s*$", path.read_text(encoding="utf-8-sig"), re.M | re.I):
        file = Path(ref.strip().strip('"'))
        candidates = [file] if file.is_absolute() else [d / file, path.parent / file]
        for candidate in candidates:
            if candidate.is_file() and candidate.resolve() != path.resolve():
                text = candidate.read_text(encoding="utf-8-sig")
                if re.search(r"^\s*REVIEWER:\s*\S+", text, re.M | re.I) and re.search(r"^\s*CONFIRM:\s*dismiss\s*$", text, re.M | re.I):
                    return True
    return False


def previous_round(rows: list[dict], rnd: int) -> dict | None:
    eligible = [r for r in rows if r["round"].isdigit() and int(r["round"]) < rnd]
    return max(enumerate(eligible), key=lambda item: (int(item[1]["round"]), item[0]))[1] if eligible else None


def cmd_evidence(a) -> None:
    d = Path(a.dir).resolve()
    if a.round < 1:
        raise SystemExit("INVALID: --round must be positive")
    rows = read_scores(d)
    scored = {r["round"] for r in rows}
    gates = {(r["round"], (r.get("artifact") or "").removesuffix("-dirty")) for r in rows}
    fm_gate = read_state(d)[0]
    limit = int(fm_gate.get("max_gates") or MAX_GATES) if str(fm_gate.get("max_gates") or MAX_GATES).isdigit() else MAX_GATES
    if str(a.round) not in scored and len(gates) >= limit:
        raise SystemExit(f"GATE LIMIT: this project has {len(gates)} scored gates and max_gates is {limit}. Confirm fixes with a fix "
                         "check instead (gate.md). Another gate needs the user's word: ask (marathon.py ask, must-decide), then "
                         f"`marathon.py set <dir> max_gates={len(gates) + 1}`.")
    head = resolve_artifact(d, "HEAD")
    if not head or current_artifact(d).endswith("-dirty"):
        raise SystemExit("INVALID: evidence needs a committed, clean candidate")
    prev = previous_round(read_scores(d), a.round)
    if prev:
        base = resolve_artifact(d, prev["artifact"].removesuffix("-dirty"))
        if not base:
            raise SystemExit("INVALID: previous scored artifact cannot be resolved; restore it before gathering evidence")
        origin = f"round {prev['round']} ({base})"
    else:
        empty = _run(["git", "-C", str(d), "hash-object", "-t", "tree", "--stdin"], input="", errors="strict")
        base = empty.stdout.strip() if empty and empty.returncode == 0 else None
        origin = "project start (empty tree; includes the initial file inventory)"
    outputs = []
    for flag in ("--stat", "--name-status"):
        result = _run(["git", "-C", str(d), "diff", "--no-ext-diff", "--no-textconv", flag, base or "", head, "--"])
        if not result or result.returncode:
            raise SystemExit("INVALID: git diff failed; no evidence pack written")
        outputs.append(result.stdout.strip() or "(no changes)")
    pack = d / "audits" / f"round-{a.round}" / "evidence"
    if pack.exists():
        raise SystemExit("INVALID: evidence pack already exists; preserve it or archive it before rebuilding this round")
    changed = (f"# Changes for round {a.round}\n\nArtifact: {head}\nBaseline: {origin}\n\n"
               f"## git diff --stat\n\n```text\n{outputs[0]}\n```\n\n"
               f"## Changed files (git diff --name-status)\n\n```text\n{outputs[1]}\n```\n")
    prior = (f"Round {prev['round']}: critical={prev['critical']}, major={prev['major']}; "
             f"read audits/round-{prev['round']}/ reports and rulings.\n" if prev else "No earlier scored round.\n")
    index = (f"# Evidence for round {a.round}\n\nArtifact: {head}\nChanges: [CHANGED.md](CHANGED.md)\n"
             "Status: NOT FILLED — the pre-gate Codex ops worker must replace every TODO.\n\n"
             "## Hard-check outputs and test counts\n\nTODO: commands, environment, exit codes, passed/failed/skipped counts and log paths.\n\n"
             "## Screenshots/contact sheets\n\nTODO: paths, viewports/states and capture commands; include desktop/mobile when applicable.\n\n"
             "## Live URL checks\n\nTODO: URLs, timestamps, responses and deployed artifact identity; mark unavailable/not applicable explicitly.\n\n"
             "## Known open defects carried from the last round\n\n" + prior +
             "TODO: every open critical/major ID, rubric key, evidence, status, and links to frozen pack copies of the prior reports and rulings; verify before writing none.\n\n"
             "## Review inputs\n\nTODO: shared snapshot path, CHARTER/PROMPTS/benchmark copies and frozen external inputs.\n")
    pack.mkdir(parents=True)
    atomic_write(pack / "CHANGED.md", changed)
    atomic_write(pack / "EVIDENCE.md", index)
    print(pack)
    labels = only_reviewers(fm_gate)
    if labels:
        rd = f"audits/round-{a.round}"
        print(f"Complete EVIDENCE.md and freeze the inputs. Write {rd}/prompt.md from references/gate-prompt.md.")
        print(f"Use two fresh read-only sessions on the same snapshot {head}. Keep their reports separate until both finish.")
        if only_agent(fm_gate) == "claude":
            print("Prepare a detached worktree at that SHA. Run two separate Claude Code Fable high reviews there.")
        for label in labels:
            wid = f"G{a.round}{label[-1]}"
            output = f"{rd}/{label}.md"
            if only_agent(fm_gate) == "claude":
                print(f'  marathon.py worker "{d}" {wid} agent=claude model=fable effort=high class=gate status=running note=sha={head}')
                print(f"  Save REVIEWER: {label} in {output} and finalize the worker record.")
            else:
                print(f'  codex_worker.py run "{d}" --id {wid} --brief "{d / rd / "prompt.md"}" --class gate '
                      f'--sha {head} --minutes 45 --out {output}')
        reports = " ".join(f"--from {rd}/{label}.md" for label in labels)
        print(f'  marathon.py score "{d}" --round {a.round} {reports}   (add --final at the final gate)')
        return
    claude = gate_claude(run_value(fm_gate, "gate"))
    effort, rd = ("high" if claude == "fable" else "xhigh"), f"audits/round-{a.round}"
    print(f"""Next, for this gate (round {a.round}, {head}):
  1. One ops worker fills EVIDENCE.md: hard checks and test counts, desktop and phone screenshots or contact sheets, live-URL
     checks, every open critical/major from the last scored round, frozen copies of inputs that are not in Git. It does not
     edit or commit the candidate.
  2. Write {rd}/prompt.md from references/gate-prompt.md (the same pack path and SHA for every reviewer).
  3. Register the Claude reviewer, then start Astra:
       marathon.py worker "{d}" G{a.round}-{claude} agent=claude model={claude} effort={effort} class=gate status=running note=sha={head}
       codex_worker.py run "{d}" --id G{a.round}-astra --brief "{d / rd / 'prompt.md'}" --class gate --sha {head} --model astra --minutes 45 --out {rd}/astra.md
     Astra prints its snapshot folder (.tmp/gate/<sha7>/); give the Claude reviewer the same folder.
  4. marathon.py score "{d}" --round {a.round} --from {rd}/{claude}.md --from {rd}/astra.md   (add --final at the final gate)
  A Claude-only regular gate (gate=fable or opus, not the final): prepare a detached worktree at that SHA yourself, skip the
  Astra launch and omit --from {rd}/astra.md.""")


def cmd_gate_wait(a) -> None:
    d = Path(a.dir).resolve()
    fm, body = read_state(d)
    if a.start:
        fm["gate_started"], fm["gate_round_open"] = now().isoformat(timespec="seconds"), str(a.round)
        write_state(d, fm, body)
        print(f"gate round {a.round} started {fm['gate_started']}")
        return
    try:
        started = dt.datetime.fromisoformat(fm.get("gate_started") or "")
        elapsed = max(0, (now().astimezone() - started.astimezone()).total_seconds() / 60)
    except ValueError:
        raise SystemExit("INVALID: no valid gate_started; run gate-wait --start first")
    if fm.get("gate_round_open") != str(a.round):
        raise SystemExit("INVALID: this round has no open gate timer; run gate-wait --start")
    wait = int(run_value(fm, "astra_wait") or 0)
    print(f"round {a.round}: {elapsed:.1f} minutes elapsed")
    if only_agent(fm):
        print("WAIT for both independent reviews: " + " and ".join(only_reviewers(fm)))
        return
    print("GO: Astra is past astra_wait; score with --astra-pending" if wait and elapsed >= wait else
          f"WAIT ({elapsed:.1f} of {wait} min)" + ("; always wait" if not wait else ""))


def score_invalid(message: str) -> None:
    print("INVALID\n" + message)
    sys.exit(2)


def partial_score(a, fm: dict, rows: list[dict], rnd: str) -> tuple[dict | None, str]:
    before = next((r for r in reversed(rows) if r["round"] == rnd), None) if a.late else None
    if a.late and not before:
        score_invalid(f"--late: round {rnd} has no earlier score to merge into")
    pending = {r.strip() for r in fm.get("astra_pending", "").split(",") if r.strip()}
    if a.astra_pending or a.late:
        (pending.add if a.astra_pending else pending.discard)(f"round-{rnd}")
    fm["astra_pending"] = ",".join(sorted(pending, key=lambda r: int(r.removeprefix("round-"))))
    return before, ("+astra-pending" if a.astra_pending else "") + ("+late" if a.late else "")


def cmd_score(a) -> None:
    if a.final and a.carry_forward:
        score_invalid("final gate requires full reviews; no --carry-forward")
    if a.final and (a.astra_pending or a.late):
        score_invalid("the final gate waits for both reviewers (gate.md): no --astra-pending or --late")
    if a.reuse_round is not None and (not a.final or a.src or a.round or a.carry_forward or a.adjudication or a.missing_reason):
        score_invalid("--reuse-round requires --final without new reports, round, carry-forward or overrides")
    if not a.src and a.reuse_round is None:
        score_invalid("supply --from reports or --final --reuse-round N")
    d = Path(a.dir).resolve()
    rules = charter_rules(d)
    # The user's scores stay out of the snapshot: a new USER_SCORE must not block --reuse-round (score re-applies it).
    rubric = json.dumps({k: v for k, v in rules.items() if not k.startswith("user")} | {"na": sorted(rules["na"])}, sort_keys=True)
    weights, floors = rules["weights"], rules["floors"]
    ro = bool(rules.get("report_only"))  # scores are reference only: the gate passes on critical = 0 and every G row
    fm, body = read_state(d)
    if only_agent(fm) and (a.astra_pending or a.late or a.missing_reason or a.carry_forward):
        score_invalid(f"{fm['profile']} requires two full reviews each round; no missing, late, pending or carried scores")
    merged, crit, major, problems, reviewers, prev, reports, carried = {}, 0, 0, [], [], None, [], {}
    ruled: set = set()
    # CHARTER "Format: talk|report|tool|film|game|paper" binds the user's profile; no or unknown Format = generic rubric.
    profile = scoring_profile(rules.get("format"))
    if profile:
        want = {k["id"]: (float(k["weight"]), k["floor_pct"] / 10) for k in profile["keys"]}
        off = [k for k, (w, f) in want.items() if weights.get(k) != w or floors.get(k, DEFAULT_FLOOR) < f]
        if off or set(weights) - want.keys():
            problems.append(f"Format: {rules['format']}: RUBRIC/FLOOR must match templates/scoring/{rules['format']}.json "
                            f"(differs: {', '.join(off + sorted(set(weights) - want.keys()))}); only the user changes it, "
                            "by editing templates/scoring/*.json")
    rows = read_csv(d / "audits" / "scores.csv")
    m = re.search(r"round-(\d+)", str(a.src[0]) if a.src else "")
    rnd = "final" if a.final else str(a.round or (m.group(1) if m else ""))
    if not a.final and not rnd.isdigit():
        score_invalid("round number missing: use audits/round-N/ or --round N")
    if ro:  # the final gate counts within max_rounds: no review after the last allowed round
        used = max((int(r["round"]) for r in rows if r["round"].isdigit()), default=0)
        if (a.final and used >= rules["max_rounds"]) or (not a.final and int(rnd) > rules["max_rounds"]):
            score_invalid(f"report-only: max_rounds = {rules['max_rounds']} is used up (the final gate counts within it); "
                          f"round {used}'s result is final (gate.md)")
    before, partial = partial_score(a, fm, rows, rnd)
    core = json.dumps({"weights": weights, "floors": floors, "pass_total": rules["pass_total"], "na": sorted(rules["na"])}, sort_keys=True)

    def core_of(row):
        try:
            r = json.loads(row.get("rubric") or "")
        except ValueError:
            return None
        return json.dumps({k: r.get(k) for k in ("weights", "floors", "pass_total", "na")}, sort_keys=True) if r else None

    cores = [c for c in (core_of(r) for r in rows if r["round"].isdigit() and r["round"] != rnd) if c]
    if a.reuse_round is None and cores and cores[-1] != core:
        changes = sum(1 for x, y in zip(cores, cores[1:]) if x != y) + 1
        declared = len(re.findall(r"^RUBRIC_CHANGE:", (d / "CHARTER.md").read_text(encoding="utf-8-sig"), re.M))
        if changes > declared:
            problems.append("the scoring rules (keys, weights, floors, NA or pass total) changed since the last scored round: add a "
                            "line 'RUBRIC_CHANGE: <date> <why>' to CHARTER and tell the user in the next progress report")
    actual = current_artifact(d) if not a.late else None
    artifact = before["artifact"] if before else a.artifact or actual
    candidate = resolve_artifact(d, artifact.removesuffix("-dirty"))
    if a.artifact is not None:
        supplied = resolve_artifact(d, a.artifact)
        if not supplied:
            problems.append("--artifact must resolve to a real commit")
        elif a.late and supplied != candidate:
            problems.append("--late --artifact must match the artifact recorded for that round")
        elif not a.late:
            artifact, candidate = supplied, supplied
    if a.final:
        if actual.endswith("-dirty") or actual == "uncommitted":
            problems.append("final gate needs a committed, clean candidate (tracked and untracked product files)")
        if candidate != resolve_artifact(d, "HEAD"):
            problems.append("final gate --artifact must match HEAD")
    if a.carry_forward or a.reuse_round is not None:
        prior = (next((r for r in reversed(rows) if r["round"] == str(a.reuse_round)), None)
                 if a.reuse_round is not None else previous_round(rows, int(rnd)))
        prev = json.loads(prior["dims"]) if prior else None
        if a.carry_forward:
            if prev is None:
                problems.append("--carry-forward needs an earlier scored round")
            elif set(weights) - prev.keys():
                problems.append("--carry-forward cannot supply new rubric keys; obtain full reviews")
        elif not prior or prior["result"] not in ("TARGET MET", "USER CHECK", RO_DONE):
            problems.append("--reuse-round needs a passing regular round")
        elif json.loads(prior.get("carried") or "{}"):
            problems.append("--reuse-round needs full reviews; this round has carried scores")
        elif prior.get("rubric") != rubric:
            problems.append("--reuse-round needs unchanged scoring rules (rubric, floors, NA, pass total and targets)")
        elif prior["artifact"].endswith("-dirty") or resolve_artifact(d, prior["artifact"]) != candidate:
            problems.append("--reuse-round artifact must equal the current clean candidate SHA")
        else:
            reviewers = prior["reviewers"].split("+")
            if only_agent(fm):
                reviewers = [r for r in reviewers if r != "lead-ruling"]
            if any(r.startswith(("missing:", "astra-pending")) for r in reviewers):
                problems.append("--reuse-round needs a complete dual round")
            crit, major = int(prior["critical"]), int(prior["major"])
    for src in a.src or []:
        rp = Path(src) if os.path.isabs(src) else d / src
        if not rp.exists():
            problems.append(f"{rp} not found")
            continue
        keys = (report_keys(rp) & set(weights)) or set(weights) if prev else set(weights)
        r = parse_report(rp, keys, rules["na"])
        problems += r["problems"]
        reports.append(r)
        omitted = set(weights) - r["dims"].keys()
        if prev and omitted:
            if profile and pass_a_key(profile) in omitted:
                problems.append(f"{rp.name}: Format: {rules['format']} needs {pass_a_key(profile)} re-scored every round (Pass A)")
            if (r["reviewer"] or "").startswith("astra"):
                problems.append(f"{rp.name}: Astra must score every key every round")
            if (r["reviewer"] or "").startswith(gate_claude(run_value(fm, "gate"))) and int(rnd) % 3 == 0:
                problems.append(f"{rp.name}: {(r['reviewer'] or gate_claude(run_value(fm, 'gate'))).split('-')[0].title()} must score every key every third regular round")
            carried[r["reviewer"] or "?"] = {k: prev.get(k) for k in weights if k in omitted}
            if any(prev.get(k) is None and k not in rules["na"] for k in omitted):
                problems.append(f"{rp.name}: carried n/a is no longer allowed by CHARTER")
        if r["artifact"] and (not candidate or resolve_artifact(d, r["artifact"]) != candidate):
            problems.append(f"{rp.name}: reviewed artifact {r['artifact']} but the candidate is {artifact}")
        reviewers.append(r["reviewer"] or "?")
        crit, major = max(crit, r["critical"] or 0), max(major, r["major"] or 0)
        for k, v in (carried.get(r["reviewer"], {}) | r["dims"]).items():
            if merged.get(k) is None or (v is not None and v < merged[k]):
                merged[k] = v
    missing, more = gate_reviewers(fm, reviewers, a.final, a.astra_pending, a.missing_reason or "", "" if a.final else str(rnd))
    problems += more
    adjudicated = ""
    split = [] if problems else disagreements(reports, weights)
    if split or a.adjudication:
        if not a.adjudication:
            pair = " and ".join(only_reviewers(fm)) or gate_claude(run_value(fm, "gate")).title() + " and GPT"
            print(f"ADJUDICATE\n{pair} disagree; the lead rules in audits/round-N/ADJUDICATION.md and reruns "
                  "score with --adjudication <file>:\n" + "\n".join("  " + s for s in split) +
                  "\nLines: 'KEY <key> = <score> because …', 'CRITICAL = <n> because …', 'MAJOR = <n> because …', "
                  "'TOTAL ACCEPTED because …' (accept the merged total; rule separately on disputed keys or critical presence). Each 'because' cites evidence "
                  "(at least 10 characters). Pick either reviewer's score or set your own. Lowering the critical count also "
                  "needs 'CONFIRMED BY <file>': a separate fresh reviewer (never the lead or a disputing reviewer) who read "
                  "both reports, the ruling and the evidence; its file contains the separate lines 'REVIEWER: <identity>' and 'CONFIRM: dismiss'.")
            sys.exit(3)
        ap = Path(a.adjudication) if os.path.isabs(a.adjudication) else d / a.adjudication
        keys, counts, more = parse_adjudication(ap, weights, split=split, critical=crit, d=d)
        problems += more
        merged.update(keys)
        ruled = set(keys)
        crit, major = counts.get("critical", crit), counts.get("major", major)
        adjudicated = "+lead-ruling"
    if prev:
        for k in weights if a.carry_forward else prev:
            merged.setdefault(k, prev.get(k))
    scored = {k: v for k, v in merged.items() if v is not None}
    if not problems and sum(weights[k] for k in scored) < 0.6 * sum(weights.values()):
        problems.append("less than 60% of the rubric weight was scored")
    if problems:
        score_invalid("\n".join(problems))
    total = sum(weights[k] * v for k, v in scored.items()) / sum(weights[k] for k in scored) * 10
    low = [f"{k}={v:g}<{floors[k]:g}" for k, v in scored.items() if v < floors[k]]
    met, n_targets = rules["targets"]
    targets_ok = n_targets > 0 and met == n_targets
    if a.reuse_round is not None:
        uses = (prior or {}).get("use", "").split("+") if (prior or {}).get("use") else []
    else:
        uses = [r["use"] or "missing" for r in reports]
    would_use = bool(uses) and all(u == "yes" for u in uses)
    if ro:  # hard checks: critical = 0 and every G row (the profile's hard checks) ✅; totals, floors, majors, USE reported
        passed = crit == 0 and targets_ok
    else:
        passed = total >= rules["pass_total"] and not low and crit == 0 and major == 0 and would_use and targets_ok
    user_note, user_hold = user_calibration(d, rules, rows, candidate, total)
    if user_hold == "same":
        passed = False
    fm["targets_met"] = f"{met}/{n_targets}"
    rows = [r for r in rows if r is not before]
    history = {int(r["round"]): float(r["total"]) for r in rows if r["round"].isdigit() and core_of(r) in (None, core)}
    earlier = [r for r in rows if r["round"].isdigit() and not a.final and int(r["round"]) < int(rnd)]
    if not a.final:
        history[int(rnd)] = total
    totals = [history[k] for k in sorted(history) if a.final or k <= int(rnd)]
    # Stop-rule score: the reviewers' mean publishable this round (a lead ruling on it replaces the mean).
    fresh = [r["dims"][STOP_KEY] for r in reports if r["dims"].get(STOP_KEY) is not None]
    if a.reuse_round is not None and prior:
        stop_now = stop_value(prior, weights)
    elif STOP_KEY in weights and fresh and STOP_KEY not in ruled:
        stop_now = sum(fresh) / len(fresh)
    else:
        stop_now = stop_value({"dims": json.dumps(merged), "total": total}, weights)
    stops = {int(r["round"]): stop_value(r, weights) for r in rows if r["round"].isdigit() and core_of(r) in (None, core)}
    if not a.final:
        stops[int(rnd)] = stop_now
    stop_scores = [stops[k] for k in sorted(stops) if a.final or k <= int(rnd)]
    over_budget = work_hours(fm) >= hours(fm.get("budget_hours")) > 0
    past_allowance = work_hours(fm) >= hours(fm.get("budget_hours")) * (1 + BUDGET_GRACE) > 0
    result = "BUDGET" if over_budget else "FINAL FAIL" if a.final else "CONTINUE"
    stop_line = stop_why = ""
    if ro and not a.final:
        stop_line, stop_why = stop_rule(stop_scores, int(rnd), rules["max_rounds"], stop_label(rules))
        stop_why = stop_why if stop_why.startswith("stop") else ""
    if ro and not a.final:
        # Report-only: passing the hard checks ships only once the stop rule (STOP_RULE) says stop; before that, keep
        # improving. Stopping with a hard check failed goes through the plateau review. Majors and the user's score are
        # reference only (user_hold is never set), but the delivery summary lists them first.
        if passed and (stop_why or over_budget):
            result = RO_DONE
        elif passed:
            result = "CONTINUE"
        elif stop_why and not over_budget:
            result = "PLATEAU"
    elif passed:
        result = RO_DONE if ro else "USER CHECK" if user_hold == "earlier" else "FINAL PASS" if a.final else "TARGET MET"
    elif not a.final and len(totals) > PLATEAU_ROUNDS and totals[-1] - totals[-1 - PLATEAU_ROUNDS] < PLATEAU_GAIN:
        result = "PLATEAU"
    elif a.final and not ro and not past_allowance and crit == 0 and user_hold != "same":
        result = FIX_SHIP  # no critical problem: fix the list, one fix check, ship; no further gate
    if result == "PLATEAU":
        last_due = int(fm.get("plateau_round") or 0)
        if not (fm.get("plateau_review") or "").startswith("due") and int(rnd) - last_due >= (1 if ro else PLATEAU_ROUNDS):
            fm["plateau_review"], fm["plateau_round"] = f"due after round {rnd}", rnd
            if not fm.get("next", "").startswith("Plateau review first"):
                fm["next"] = ("Plateau review first: 2–3 options (hours, expected gain) with a recommendation, sent with marathon.py ask "
                              "(default: the recommendation); keep working on it and set plateau_review=sent. Then: " + fm.get("next", ""))
    who = "+".join(reviewers) + missing + adjudicated + partial
    if a.reuse_round is not None:
        who += f"+reuse-round:{a.reuse_round}"
    rows.append({"round": rnd, "date": iso(), "reviewers": who, "artifact": artifact, "total": f"{total:.1f}",
                 "critical": crit, "major": major, "result": result, "dims": json.dumps(merged, ensure_ascii=False),
                 "hours": f"{work_hours(fm):.2f}", "rubric": rubric,
                 "carried": json.dumps({"round": prior["round"], "reviewers": carried} if carried else {}),
                 "use": "+".join(uses), "stop_mean": f"{stop_now:.2f}" if STOP_KEY in weights else ""})
    rows.sort(key=lambda r: (r["round"] == "final", int(r["round"]) if r["round"].isdigit() else 0))
    write_csv(d / "audits" / "scores.csv", rows, CSV_FIELDS)
    if not a.final and int(rnd) >= max((int(r["round"]) for r in rows if r["round"].isdigit()), default=0):
        fm["gate_round"], fm["last_score"] = rnd, f"{total:.0f}/100"
    if before:
        print(f"LATE MERGE round {rnd}: was {float(before['total']):.1f} {before['result']} (critical {before['critical']}), "
              f"now {total:.1f} {result} (critical {crit}); using the current CHARTER rubric"
              + ("; the late review changed the verdict: act on it in the current wave" if before["result"] != result
                 or int(before["critical"] or 0) != crit else ""))
    if a.missing_reason:
        body = add_to_section(body, "Log", f"{iso()} · gate {rnd} {missing}: {a.missing_reason.strip()}")
    body = add_to_section(body, "Log", f"{iso()} · gate {rnd} ({who}, {artifact}) total {total:.1f}, critical {crit}, major {major}, "
                                       f"targets {met}/{n_targets} → {result}")
    write_state(d, fm, body)
    trend = " → ".join(f"{t:.0f}" for t in totals[-5:])
    if ro:
        print(f"round {rnd}: total {total:.1f} (report only / 总分只报告, no pass mark; trend {trend}); "
              f"below 参考 floor (reference only): {', '.join(low) or 'none'}; critical {crit}; major {major}; "
              f"would use as is: {'+'.join(uses) or 'none'}; targets {met}/{n_targets}")
        print(f"hard checks: {'pass' if passed else 'FAIL'} (critical = {crit}, G rows {met}/{n_targets}; the gate passes on "
              "critical = 0 and every G row ✅)")
        if not a.final:
            print(f"stop rule: {stop_line} · " + (stop_why or f"keep going ({rules['max_rounds'] - int(rnd)} round(s) left)"))
    else:
        print(f"round {rnd}: total {total:.1f} (pass {rules['pass_total']:g}; trend {trend}); below floor: {', '.join(low) or 'none'}; "
              f"critical {crit}; major {major}; would use as is: {'+'.join(uses) or 'none'}; "
              f"targets {met}/{n_targets}{'' if targets_ok else ' (not all met)'}")
    if earlier:
        last = max(earlier, key=lambda r: int(r["round"]))
        old = json.loads(last.get("dims") or "{}")
        moves = sorted(((k, v - old[k]) for k, v in merged.items() if v is not None and old.get(k) is not None and v != old[k]), key=lambda x: x[1])
        print(f"since round {last['round']}: total {total - float(last['total']):+.1f}"
              + (" (" + ", ".join(f"{k} {dv:+g}" for k, dv in moves) + ")" if moves else "")
              + "; say why in the next report: what was fixed, what is newly found")
    if result == "PLATEAU":
        print("plateau review due: write 2–3 options with a recommendation, send them with marathon.py ask and keep going on the "
              "recommendation (gate.md); STATE next is set")
    for r in reports:
        if r["use"] is None and not ro:
            print(f"USE line missing in {r['reviewer'] or 'a report'}: ask that reviewer for the line (gate-prompt.md) and score again.")
        elif r["use"] == "no" and not (r["critical"] or r["major"]):
            print(f"{r['reviewer'] or 'a reviewer'} would not use it as is but lists no critical or major problem: ask which "
                  "problems stop it and add them to the problem list.")
    for r in reports:
        label = r["reviewer"] or "a reviewer"
        if r["better"]:
            print(f"BETTER from {label}: " + " | ".join(r["better"]))
        elif a.final:
            print(f"no BETTER lines from {label}: ask that reviewer for 1-3 ways to make the work better (gate-prompt.md)")
    if any(r["better"] for r in reports):
        print("decide each BETTER idea in DECISIONS: adopt (G row marked added), propose in the next ask, or drop with a reason "
              "(better.md)")
    if result == FIX_SHIP:
        print("no critical problem: fix every listed problem from the top; one fix check (gate.md) confirms the major problems and "
              "any unmet G row; minor problems are fixed without a check; then ship. No further gate.")
    elif a.final and not ro and not passed and crit:
        print("a critical problem at the final gate: fix the list, confirm with a fix check (gate.md), then one more final gate.")
    elif not a.final and not ro and not passed:
        print("fix the problem list from the top and confirm the fixes with a fix check (gate.md), not another gate; the next "
              "gate is the final one before delivery.")
    if rnd == "1" and not fm.get("direction"):
        print("direction check not sent yet: send the user a preview, ask about direction and add 1-3 improvement "
              "proposals with your pick preselected (marathon.py ask, default: keep going; SKILL.md)")
    for reviewer, dims in carried.items():
        values = ", ".join(f"{k}={'n/a' if v is None else f'{v:g}'}" for k, v in dims.items())
        print(f"carried from round {prior['round']} for {reviewer}: {values}")
    if user_note:
        print(user_note)
    if result == RO_DONE:
        print(delivery_summary(rules, major))
    print(result)


def user_calibration(d: Path, rules: dict, rows: list, candidate: str | None, total: float) -> tuple[str, str]:
    """Compare the reviewers with the user's latest USER_SCORE or USER_GO. Returns (note, hold): hold is "same" when the user
    already scored this exact artifact below the pass total (it cannot pass), "earlier" when the user's latest score
    is below the pass total on an earlier artifact (a reviewer pass becomes USER CHECK), else ""."""
    notes = [f"warning: unreadable CHARTER line {line!r} (USER_SCORE: <n> sha=<sha> or USER_GO: sha=<sha>)"
             for line in rules.get("user_bad", [])]
    current = None
    pass_total = rules.get("pass_total")  # None for report-only scores: the user's score is a reference, never a hold
    for u in rules.get("user") or []:
        sha = resolve_artifact(d, u["sha"])
        if not sha and (u["score"] is None or pass_total is None or u["score"] >= pass_total):
            notes.append(f"warning: user approval on unknown commit {u['sha']} ignored")  # a typo must not release
            continue
        current = u | {"resolved": sha}
    if not current:
        return "\n".join(notes), ""
    u, sha = current, current["resolved"]
    if u["score"] is None:
        return "\n".join(notes + [f"user: go on {u['sha'][:7]} (USER_GO)"]), ""
    same_rules = [float(r["total"]) for r in rows if r.get("artifact") and sha
                  and json.loads(r.get("rubric") or "{}").get("weights") == rules["weights"]
                  and resolve_artifact(d, r["artifact"].removesuffix("-dirty")) == sha]
    note = f"user: {u['score']:g} on {u['sha'][:7]}" + ("" if sha else " (commit not found)")
    if same_rules:
        gap = same_rules[-1] - u["score"]
        note += f"; reviewers gave that artifact {same_rules[-1]:.1f} (gap {gap:+.1f}); calibrated estimate now {total - gap:.1f}"
    notes.append(note)
    if pass_total is None:
        notes[-1] += " (reference only: scores are report only; take the user's reasons into the problem list)"
        return "\n".join(notes), ""
    if u["score"] >= pass_total:
        return "\n".join(notes), ""
    if sha and sha == candidate:
        notes[-1] += f"; the user scored this artifact below {pass_total:g}: it cannot pass"
        return "\n".join(notes), "same"
    notes[-1] += ("; reviewers alone cannot release: preview it, show the user how each of their reasons was fixed and "
                  "record a new USER_SCORE or USER_GO (gate.md, references/review-principles.md)")
    return "\n".join(notes), "earlier"


# ---------- environment ----------
def _run(cmd: list, timeout: int = 15, *, input: str | None = None, errors: str = "replace") -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors=errors, timeout=timeout, input=input, stdin=subprocess.DEVNULL if input is None else None, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return None


LESSONS_MAX = 3000  # lessons.md is read at every kickoff; dated case notes belong in each project


def lessons_check(path: Path | None = None) -> tuple[bool, str]:
    n = len((path or SKILL / "lessons.md").read_text(encoding="utf-8"))
    return n <= LESSONS_MAX, f"{n:,} chars" + ("" if n <= LESSONS_MAX else "; move dated notes into the project, keep short rules")


def doctor_codex():
    from codex_worker import codex_version, find_codex

    exe = find_codex()
    return exe, codex_version(exe) if exe else ""


def cmd_preflight(a) -> None:
    if getattr(a, "logins", None):
        a.urls = a.logins
        return cmd_logins(a)
    rows = []

    def ok(name, good, note=""):
        rows.append((name, "OK" if good else "MISSING", note))

    ok("python 3.10+", sys.version_info >= (3, 10), sys.executable)
    profile = getattr(a, "profile", DEFAULT_PROFILE)
    ok("git", bool(shutil.which("git")))
    if profile in ("claude-only", "claude", "classic", "codex", "gemini"):
        ok("Claude Code", bool(shutil.which("claude")), "sign-in and reviewer access require a real run")
    if profile in ("codex", "gemini", "codex-only"):
        codex, version = doctor_codex()
        ok("Codex CLI", bool(codex), f"{codex} ({version or 'version unavailable'})" if codex else "install Codex CLI")
    if profile in ("gemini", "gemini-only"):
        ok("Gemini (agy)", bool(shutil.which("agy")), "sign in to Antigravity CLI")
    rows.append(("Project tools", "optional", "only required when the project uses them"))
    for exe in ("node", "npx", "gh"):
        ok(exe, bool(shutil.which(exe)))
    for mod, note in (("playwright", "pip install playwright"), ("PIL", "pip install pillow")):
        try:
            __import__(mod)
            ok(f"python {mod}", True)
        except ImportError:
            ok(f"python {mod}", False, note)
    ok("Chrome", bool(chrome_exe()))
    root = Path(os.environ.get("MARATHON_REPOS_ROOT") or Path.home() / "repos")
    ok("repositories folder", root.is_dir(), str(root))
    need = {"research": 200, "game": 50}.get(a.type, 20)
    free = shutil.disk_usage(Path.home()).free / 1e9
    ok(f"disk free (need ≥{need} GB)", free >= need, f"{free:.0f} GB")
    rows.append(("CPU cores", "OK", f"{os.cpu_count()} (respect your hardware limits)"))
    good, note = lessons_check()
    rows.append((f"lessons.md ≤{LESSONS_MAX:,} chars", "OK" if good else "WARN", note))
    if profile not in ("codex-only", "gemini-only"):
        s = HOME / "settings.json"
        hooked = s.exists() and HOOK_ID in s.read_text(encoding="utf-8")
        rows.append(("marathon Stop hook", "OK", "installed" if hooked else "added automatically for a running Claude lead"))
    w = max(len(r[0]) for r in rows)
    for name, st, note in rows:
        print(f"{name:<{w}}  {st:<7}  {note}")


def chrome_exe():
    candidates = [os.environ.get("MARATHON_CHROME", ""), shutil.which("google-chrome"), shutil.which("chromium"), shutil.which("chromium-browser"),
                  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
    if os.name == "nt":
        candidates += [str(Path(os.environ.get(key, "")) / "Google/Chrome/Application/chrome.exe") for key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
    return next((p for p in candidates if p and Path(p).is_file()), None)


def cmd_logins(a) -> None:
    chrome = chrome_exe()
    if not chrome:
        raise SystemExit("Chrome not found")
    prof = HOME / "playwright-profile"
    subprocess.Popen([chrome, "--mute-audio", f"--user-data-dir={prof}", "--new-window", *a.urls], close_fds=True, stdin=subprocess.DEVNULL)
    print(f"opened {len(a.urls)} tab(s) on {prof}; close the window after logging in so the cookies are saved")


HOOK_ID = "marathon/scripts/stop_hook.py"
COMPACT_HOOK_ID = "marathon/scripts/compact_hook.py"


def _hook_cmd(script: str) -> str:
    return f'"{Path(sys.executable).resolve().as_posix()}" "{(SKILL / "scripts" / script).resolve().as_posix()}"'


HOOK_CMD = _hook_cmd("stop_hook.py")
# (event, matcher, id, command). Stop keeps a running lead going; PreCompact tells Claude Code's summary what a lead must
# keep, and SessionStart(compact) re-anchors the lead from its files after any compaction (idle or window), 2026-11-17.
MARATHON_HOOKS = (("Stop", "", HOOK_ID, HOOK_CMD),
                  ("PreCompact", "", COMPACT_HOOK_ID, _hook_cmd("compact_hook.py")),
                  ("SessionStart", "compact", COMPACT_HOOK_ID, _hook_cmd("compact_hook.py")))


def set_hook(enabled: bool) -> str:
    """Add or remove marathon's hooks in settings.json. They are present only while some marathon project is running here,
    and each exits at once for a session that is not a registered lead."""
    p = HOME / "settings.json"
    for _ in range(3):
        before = p.read_text(encoding="utf-8-sig") if p.exists() else "{}"
        s = json.loads(before)
        hooks = s.setdefault("hooks", {})
        changed = False
        for event, matcher, hid, cmd in MARATHON_HOOKS:
            entries = hooks.setdefault(event, [])
            matches = [(e, h) for e in entries for h in e.get("hooks", []) if hid in h.get("command", "")]
            wanted = (len(matches) == 1 and matches[0][1].get("command") == cmd and (matches[0][0].get("matcher") or "") == matcher
                      ) if enabled else not matches
            if not wanted:
                changed = True
                kept = []
                for entry in entries:
                    remaining = [h for h in entry.get("hooks", []) if hid not in h.get("command", "")]
                    if remaining or not entry.get("hooks"):
                        kept.append(dict(entry, hooks=remaining) if entry.get("hooks") else entry)
                entries[:] = kept
                if enabled:
                    entries.append({"matcher": matcher, "hooks": [{"type": "command", "command": cmd, "timeout": 10}]})
            if not entries:
                hooks.pop(event)
        if not changed:
            return "hook already " + ("installed" if enabled else "absent")
        if (p.read_text(encoding="utf-8-sig") if p.exists() else "{}") != before:
            continue  # changed underneath us: redo on the fresh content
        atomic_write(p, json.dumps(s, indent=2, ensure_ascii=False) + "\n")
        return "hook installed" if enabled else "hook removed (no marathon running here)"
    return "settings.json kept changing; hook not updated"


def cmd_install_hook(a) -> None:
    print(set_hook(not a.remove))


# ---------- worker ledger (audits/workers.csv), usage ledger, lead rotation ----------
WORKER_FIELDS = ["id", "started", "ended", "agent", "model", "effort", "class", "status", "first_pass", "fix_lines",
                 "critical", "major", "minutes", "input", "cached", "output", "thread", "report", "note", "backend"]
# asking: the worker stopped with questions for the lead and keeps its thread and scratch; a steer with the answer
# continues it. It has ended (wait returns), but it is not a result: worker_stats leaves it out.
TERMINAL_WORKER_STATUSES = {"done", "partial", "failed", "timeout", "fallback", "asking"}
WORKER_CLASSES = ("build", "ui", "test", "data", "research", "ops", "gate")


def workers_path(d: Path) -> Path:
    return d / "audits" / "workers.csv"


def read_workers(d: Path, _locked: bool = False) -> list[dict]:
    p = workers_path(d)
    if not p.exists():
        return []
    if not _locked:
        with worker_lock(d):
            return read_workers(d, _locked=True)
    return [dict(r, backend=r.get("backend") or "") for r in read_csv(p, encoding="utf-8-sig")]


def write_workers(d: Path, rows: list[dict], _locked: bool = False) -> None:
    if not _locked:
        with worker_lock(d):
            return write_workers(d, rows, _locked=True)
    p = workers_path(d)
    p.parent.mkdir(parents=True, exist_ok=True)
    fields = list(dict.fromkeys(WORKER_FIELDS + [k for row in rows for k in row]))
    write_csv(p, rows, fields, lineterminator="\n")


@contextmanager
def worker_lock(d: Path, timeout: float = 10, stale: float = 60):
    """Serialize the entire ledger transaction, with bounded recovery from a crashed writer."""
    with file_lock(workers_path(d).with_suffix(".csv.lock"), timeout, stale, "worker ledger"):
        yield


@contextmanager
def file_lock(p: Path, timeout: float = 10, stale: float = 60, label: str = "file"):
    p.parent.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    deadline, delay = time.monotonic() + timeout, 0.01
    while True:
        try:
            fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            break
        except (FileExistsError, PermissionError):
            try:
                before = p.stat()
                if time.time() - before.st_mtime > stale and p.stat() == before:
                    p.unlink()
                    continue
            except OSError:
                pass
            left = deadline - time.monotonic()
            if left <= 0:
                raise SystemExit(f"{label} locked for {timeout:g}s: {p}")
            time.sleep(min(delay, left))
            delay = min(delay * 1.5, 0.25)
    written = False
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(token)
            f.flush()
            written = True
            yield   # keep the Windows handle open: a live owner cannot be unlinked by a stale contender
    finally:
        for attempt in range(5):
            try:
                if not written or p.read_text(encoding="utf-8") == token:
                    p.unlink()
                break
            except FileNotFoundError:
                break
            except OSError:
                if attempt < 4:
                    time.sleep(0.05)


def update_worker_row(rows: list[dict], wid: str, fields: dict) -> dict:
    """Update rows held under worker_lock; the caller commits them together."""
    row = next((r for r in rows if r.get("id") == wid), None)
    if row is None:
        row = {k: "" for k in WORKER_FIELDS}
        row.update(id=wid, started=iso())
        rows.append(row)
    for k, v in fields.items():
        if k not in WORKER_FIELDS[1:]:
            raise SystemExit(f"unknown worker field '{k}'; allowed: {', '.join(WORKER_FIELDS[1:])}")
        v = str(v)
        if k == "class" and v and v not in WORKER_CLASSES:
            raise SystemExit(f"class must be one of {', '.join(WORKER_CLASSES)}")
        if v.startswith("+") and v[1:].replace(".", "", 1).isdigit():
            v = f"{hours(row.get(k)) + float(v[1:]):g}"
        row[k] = v
    if "status" in fields and (fields["status"] == "" or
                               fields["status"] not in TERMINAL_WORKER_STATUSES and "ended" not in fields):
        row["ended"] = ""
    elif row.get("status") in TERMINAL_WORKER_STATUSES and not row.get("ended"):
        row["ended"] = iso()
    return row


def benchmark_problem(d: Path) -> str:
    """Before the first build/ui worker: 3+ examples in research/benchmark/ and BORROW.md, or a CHARTER 'BENCHMARK: none <why>'."""
    if not (d / "CHARTER.md").exists() or not (d / "STATE.md").exists():
        return ""
    charter = (d / "CHARTER.md").read_text(encoding="utf-8-sig")
    if "## What the user will do with it" not in charter:
        return ""  # a CHARTER from before this rule (2026-11-05): the project keeps its old workflow
    if re.search(r"^BENCHMARK:\s*none\s+\S", charter, re.M | re.I):
        return ""
    bench = d / "research" / "benchmark"
    examples = [p for p in bench.iterdir() if not p.name.startswith(".") and p.name.lower() != "borrow.md"] if bench.is_dir() else []
    if len(examples) >= 3 and (bench / "BORROW.md").exists():
        return ""
    return ("no benchmark yet: before the first build worker put 3–5 of the best examples of the same kind (screenshots, clips "
            "or saved pages) in research/benchmark/ and write research/benchmark/BORROW.md, the things to borrow (research.md). "
            "When nothing of the same kind exists, add 'BENCHMARK: none <why>' to CHARTER.")


def upsert_worker(d: Path, wid: str, fields: dict) -> dict:
    """Create or update one worker atomically; numeric fields given as +N are added."""
    touch_activity(d)
    with worker_lock(d):
        rows = read_workers(d, _locked=True)
        cls = fields.get("class") or next((r.get("class") for r in rows if r.get("id") == wid), "")
        if (fields.get("status") == "running" and cls in ("build", "ui")
                and not any(r.get("class") in ("build", "ui") and r.get("id") != wid for r in rows)):
            problem = benchmark_problem(d)
            if problem:
                raise SystemExit(problem)
        row = update_worker_row(rows, wid, fields)
        if (d / "STATE.md").exists():
            fm = read_state(d)[0]
            check_platform(fm, row.get("agent"), row.get("model"))
        write_workers(d, rows, _locked=True)
        return row


def model_family(r: dict) -> str:
    a, m = (r.get("agent") or "").lower(), (r.get("model") or "").lower()
    if a == "codex" or "gpt" in m:
        return "codex"
    if a == "agy" or "gemini" in m:
        return "gemini"
    return next((k for k in ("opus", "sonnet", "haiku", "fable") if k in m), m or a or "?")


def model_key(r: dict) -> str:
    """Canonical model and effort, retaining versioned model identities in old ledgers."""
    name, effort = (r.get("model") or "?").strip().lower(), (r.get("effort") or "").strip().lower()
    try:
        qualified = name.partition("-")[2] in ("low", "medium", "high", "xhigh", "max")
        _, name, default = resolve_model(name)
        effort = effort or (default if qualified else "")
    except SystemExit:
        pass
    return f"{name}/{effort or 'unspecified'}"


def model_role(model: str) -> str:
    """Any 'gpt-<version>-astra' -> 'astra' (sol and luna alike); other names unchanged. Old ledger rows keep their id but count as their role."""
    m = re.fullmatch(r"gpt-\d+(?:\.\d+)?-(astra|sol|luna)", model or "")
    return m[1] if m else model


def assessed_worker(r: dict) -> bool:
    return r.get("first_pass") in ("y", "n") and all(re.fullmatch(r"[0-9]+", str(r.get(k, "")))
                                                        for k in ("critical", "major"))


def worker_stats(rows: list[dict]) -> dict:
    """(exact model/effort, class) -> usage and fully assessed quality samples."""
    out: dict = {}
    for r in rows:
        if (r.get("status") not in TERMINAL_WORKER_STATUSES - {"fallback", "asking"} or r.get("class") == "gate"
                or (r.get("note") or "").startswith("bake-off ")):
            continue
        s = out.setdefault((model_key(r), r.get("class") or "?"),
                           {"runs": 0, "fp_n": 0, "fp_y": 0, "unassessed": 0, "defects": 0.0,
                            "minutes": 0.0, "tokens": 0.0})
        s["runs"] += 1
        if assessed_worker(r):
            s["fp_n"] += 1
            s["fp_y"] += r["first_pass"] == "y"
            s["defects"] += int(r["critical"]) + int(r["major"])
        else:
            s["unassessed"] += 1
        s["minutes"] += hours(r.get("minutes"))
        s["tokens"] += hours(r.get("input")) + hours(r.get("output"))
    return out


def running_workers(d: Path) -> list[str]:
    return [r["id"] for r in read_workers(d) if r.get("started") and not r.get("ended")
            and r.get("status") not in TERMINAL_WORKER_STATUSES]


def asking_workers(d: Path) -> list[dict]:
    """Workers that stopped with questions for the lead and wait for a steer with the answer."""
    return [r for r in read_workers(d) if r.get("status") == "asking"]


def asking_line(rows: list[dict]) -> str:
    return (f"Asking the lead ({len(rows)}): " + ", ".join(f"{r['id']} ({r.get('report') or 'report ?'})" for r in rows)
            + ". Answer each from CHARTER, PROMPTS, STATE and research with `codex_worker.py steer <dir> --id <id> \"<answer>\"`; "
            "a question only the user can decide goes through `marathon.py ask`.") if rows else ""


def cmd_worker(a) -> None:
    if not getattr(a, "id", None):
        return cmd_workers(a)
    d = Path(a.dir).resolve()
    fields = dict(p.split("=", 1) for p in a.pairs if "=" in p)
    row = upsert_worker(d, a.id, fields)
    print(f"{a.id}: " + ", ".join(f"{k}={row[k]}" for k in WORKER_FIELDS[1:] if row.get(k)))


def project_key(d: Path) -> str:
    return os.path.normcase(str(d.resolve()))


def pooled_workers(d: Path, pool: bool) -> list[dict]:
    projects = {project_key(d): d}
    if pool:
        override = os.environ.get("MARATHON_OVERVIEW_GLOBS")
        patterns = project_globs()
        if not override and os.environ.get("MARATHON_REPOS_ROOT"):
            root = os.environ["MARATHON_REPOS_ROOT"]
            patterns += [str(Path(root) / "*" / "STATE.md"), str(Path(root) / "*" / "*" / "STATE.md")]
        for g in patterns:
            for st in glob.glob(g):
                p = Path(st).parent.resolve()
                projects.setdefault(project_key(p), p)
    rows = {}
    for project, p in projects.items():
        for r in read_workers(p):
            rows[(project, r.get("id"))] = r
    return list(rows.values())


def cmd_workers(a) -> None:
    d = Path(a.dir).resolve()
    stats = worker_stats(pooled_workers(d, a.pool))
    if not stats:
        print("no finished workers in audits/workers.csv yet")
        return
    print(f"{'model/effort':<32}{'class':<10}{'runs':>5}{'assessed':>10}{'1st pass':>10}{'defects/run':>13}{'minutes':>10}{'tokens':>12}")
    for (model, cls), s in sorted(stats.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        fp = f"{s['fp_y'] / s['fp_n'] * 100:.0f}%" if s["fp_n"] else "-"
        defects = f"{s['defects'] / s['fp_n']:.2f}" if s["fp_n"] else "-"
        print(f"{model:<32}{cls:<10}{s['runs']:>5}{s['fp_n']:>10}{fp:>10}{defects:>13}"
              f"{s['minutes']:>10.1f}{s['tokens']:>12.0f}")


def lead_sessions(fm: dict, include_current: bool = True) -> list[str]:
    if only_agent(fm) in ("codex", "agy"):
        return []
    ids = list(dict.fromkeys(s.strip() for s in (fm.get("lead_sessions") or "").split(",") if s.strip()))
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID")
    return ids + ([sid] if include_current and sid and sid not in ids else [])


USAGE_KEYS = ("msgs", "input", "cache_write", "cache_read", "output", "w5", "w1h")
USAGE_TYPES = ("input", "cache_write", "cache_read", "output")
USAGE_PRICES = {"opus-5-6": (4, 20, .20), "opus-5-5": (4, 20, .20), "sonnet-5-5": (2, 10, .20), "opus-5": (5, 25, .50),
                "sonnet-5": (2, 10, .20), "fable-5-2": (8, 40, .20), "fable-5-1": (10, 50, .25), "haiku-5-5": (.10, .50, .01)}


def transcript_usage(path: Path, since_utc: dt.datetime | None) -> dict:
    tot = dict.fromkeys(USAGE_KEYS, 0)
    tot["models"] = {}
    seen = set()
    try:
        f = path.open(encoding="utf-8", errors="replace")
    except OSError:
        return tot
    with f:
        for line in f:
            if '"usage"' not in line:
                continue
            try:
                j = json.loads(line)
            except ValueError:
                continue
            if not isinstance(j, dict):
                continue
            msg = j.get("message") if isinstance(j.get("message"), dict) else {}
            u = msg.get("usage")
            if not isinstance(u, dict):
                continue
            ts = j.get("timestamp") or ""
            if since_utc and ts:
                try:
                    if dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(dt.timezone.utc) < since_utc:
                        continue
                except (ValueError, TypeError):
                    pass
            key = msg.get("id") or j.get("uuid")
            if key and key in seen:
                continue
            if key:
                seen.add(key)
            cc = u.get("cache_creation") or {}
            w5, w1h = int(cc.get("ephemeral_5m_input_tokens") or 0), int(cc.get("ephemeral_1h_input_tokens") or 0)
            if not w5 + w1h:
                w5 = int(u.get("cache_creation_input_tokens") or 0)
            r = dict(msgs=1, input=int(u.get("input_tokens") or 0), cache_write=w5 + w1h,
                     cache_read=int(u.get("cache_read_input_tokens") or 0), output=int(u.get("output_tokens") or 0), w5=w5, w1h=w1h)
            model = str(msg.get("model") or "unknown")
            dest = tot["models"].setdefault(model, dict.fromkeys(USAGE_KEYS, 0))
            for k, v in r.items():
                tot[k] += v
                dest[k] += v
    return tot


def usage_cost(model: str, r: dict) -> dict:
    name = model.removeprefix("claude-")
    # An unknown minor release must not inherit the list price of the older major model.
    if name.startswith("opus-"):
        key = re.sub(r"-\d{8}$", "", name)
        if key not in USAGE_PRICES:
            return dict.fromkeys(USAGE_TYPES)
    else:
        key = next((k for k in sorted(USAGE_PRICES, key=len, reverse=True) if name == k or name.startswith(k + "-")), None)
    if key is None:
        return dict.fromkeys(USAGE_TYPES)
    pin, pout, pread = USAGE_PRICES[key]
    return dict(input=r["input"] * pin / 1e6, cache_write=(r["w5"] * 1.25 + r["w1h"] * 2) * pin / 1e6,
                cache_read=r["cache_read"] * pread / 1e6, output=r["output"] * pout / 1e6)


def usage_role(path: Path) -> str:
    try:
        desc = json.loads(path.with_suffix(".meta.json").read_text(encoding="utf-8")).get("description", "")
    except (OSError, ValueError, AttributeError):
        desc = ""
    desc = str(desc or "").strip()
    if re.match(r"W\d+", desc): return "build workers"
    if "gate round" in desc.lower(): return "gate reviewers"
    if re.search(r"review|strategic", desc, re.I): return "reviews"
    if re.search(r"research|teardown|benchmark", desc, re.I): return "research"
    return "other"


def usage_ledger(d: Path, by_role: bool = False) -> list[dict]:
    """Deduplicated Claude transcripts at model/TTL list prices; Codex worker tokens are subscription usage."""
    fm, _ = read_state(d)
    try:
        since = dt.datetime.fromisoformat(fm.get("started", "")).astimezone(dt.timezone.utc)
    except ValueError:
        since = None
    cache_path = d / ".tmp" / "usage-cache.json"
    since_key = since.isoformat() if since else ""
    try:
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
        if cache.get("version") != 1 or cache.get("since") != since_key:
            cache = {}
    except (OSError, ValueError, AttributeError):
        cache = {}
    entries = cache.get("transcripts", {})
    fresh = {}

    def scan(path):
        try:
            st = path.stat()
        except OSError:
            return transcript_usage(path, since)
        key = str(path.resolve())
        sig = [st.st_size, st.st_mtime_ns]
        old = entries.get(key, {})
        u = old["usage"] if old.get("stat") == sig and "usage" in old else transcript_usage(path, since)
        fresh[key] = {"stat": sig, "usage": u}
        return u

    def part(name, lower=False):
        return dict(dict.fromkeys(USAGE_KEYS, 0), part=name, runs=0, models={}, lower_bound=lower)

    def add(dest, u):
        dest["runs"] += 1
        for k in USAGE_KEYS:
            dest[k] += u[k]
        for model, r in u["models"].items():
            target = dest["models"].setdefault(model, dict(dict.fromkeys(USAGE_KEYS, 0), runs=0))
            target["runs"] += 1
            for k in USAGE_KEYS:
                target[k] += r[k]

    lead, subs = part("lead"), {}
    if not by_role:
        subs["Claude sub-agents"] = part("Claude sub-agents", True)
    # The calling session counts only when registered for this project; saved leads survive rotation.
    for sid in lead_sessions(fm, include_current=registry_info(d) is not None):
        for t in (HOME / "projects").glob(f"*/{sid}.jsonl"):
            add(lead, scan(t))
            for st in t.with_suffix("").glob("subagents/*.jsonl"):
                u = scan(st)
                if u["msgs"]:
                    role = usage_role(st) if by_role else "Claude sub-agents"
                    add(subs.setdefault(role, part(role, True)), u)
    if fresh or cache_path.exists():
        updated = {"version": 1, "since": since_key, "transcripts": fresh}
        if updated != cache:
            try:
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                atomic_write(cache_path, json.dumps(updated))
            except OSError:
                pass   # accounting still works when the optional cache cannot be written
    out = [lead, *subs.values()]
    for dest in out:
        costs = dict.fromkeys(USAGE_TYPES, 0.0)
        for model, r in dest["models"].items():
            r["costs"] = usage_cost(model, r)
            r["usd"] = sum(r["costs"].values()) if all(v is not None for v in r["costs"].values()) else None
            r["total"] = sum(r[k] for k in USAGE_TYPES)
            r["lower_bound"] = dest["lower_bound"]
            for k in USAGE_TYPES:
                costs[k] = costs[k] + r["costs"][k] if costs[k] is not None and r["costs"][k] is not None else None
        dest["costs"] = costs
        dest["usd"] = sum(costs.values()) if all(v is not None for v in costs.values()) else None
        dest["total"] = sum(dest[k] for k in USAGE_TYPES)
    subs = {"codex": part("Codex runs"), "gemini": part("Gemini runs")}
    for r in read_workers(d):
        if (dest := subs.get(model_family(r))) is not None:
            u = dict.fromkeys(USAGE_KEYS, 0)
            u.update(input=int(hours(r.get("input")) - hours(r.get("cached"))),
                     cache_read=int(hours(r.get("cached"))), output=int(hours(r.get("output"))))
            u["models"] = {r.get("model") or "unknown": dict(u)}
            add(dest, u)
    for cx in subs.values():
        for r in [cx, *cx["models"].values()]:
            r.update(total=sum(r[k] for k in USAGE_TYPES), usd=None, costs=dict.fromkeys(USAGE_TYPES), lower_bound=False)
    out.append(subs["codex"])
    if subs["gemini"]["runs"]:   # only projects that ran Gemini workers show the row
        out.append(subs["gemini"])
    return out


def usage_dollars(r: dict, key: str | None = None) -> str:
    usd = r["costs"][key] if key else r["usd"]
    lower = "≥" if r["lower_bound"] and (key is None or key == "output") else ""
    if usd is None:
        return "unknown"
    return lower + (f"${usd:,.0f}" if usd >= 10 else f"${usd:.2f}")


def cmd_usage(a) -> None:
    full = getattr(a, "full", False) or getattr(a, "by_role", False)
    rows = usage_ledger(Path(a.dir).resolve(), by_role=getattr(a, "by_role", False))
    claude = [r for r in rows if r["part"] not in SUBSCRIPTION_PARTS]
    total = sum(r["usd"] for r in claude) if all(r["usd"] is not None for r in claude) else None
    print("API-equivalent $ (list prices); tokens in millions; Codex and Gemini runs are on subscriptions")
    print(f"{'part / model':<30}{'runs':>5}{'tokens':>9}{'read':>6}{'$ input':>9}{'$ write':>9}{'$ read':>9}{'$ output':>10}{'$ total':>10}{'share':>7}")

    def show(label, r, codex):
        tok = r["total"] / 1e6
        read = f"{r['cache_read'] / r['total'] * 100:.0f}%" if r["total"] else "-"
        if codex:
            print(f"{label:<30}{r['runs']:>5}{tok:>8.1f}M{read:>6}{'subscription':>47}")
            return
        share = f"{r['usd'] / total * 100:.0f}%" if total and r["usd"] is not None else "-"
        print(f"{label:<30}{r['runs']:>5}{tok:>8.1f}M{read:>6}" + "".join(
            f"{usage_dollars(r, k):>{w}}" for k, w in zip(USAGE_TYPES, (9, 9, 9, 10))) + f"{usage_dollars(r):>10}{share:>7}")

    for r in rows:
        codex = r["part"] in SUBSCRIPTION_PARTS
        if not full or len(r["models"]) == 1 or codex:
            show(r["part"], r, codex)
        else:
            for model, values in sorted(r["models"].items()):
                show(r["part"] + " / " + model.removeprefix("claude-"), values, codex)
            show(r["part"] + " / total", r, codex)
    print("Claude total: " + usage_dollars(dict(usd=total, lower_bound=any(r["runs"] and r["lower_bound"] for r in claude))))
    if full and any(r["runs"] and r["lower_bound"] for r in claude):
        print("≥ lower bound: Claude sub-agent transcripts record output at response start, not final output; output tokens/$ and totals are undercounted.")
    if full and total is None:
        print("unknown: no supplied API price for one or more recorded models.")




def cmd_config(a) -> None:
    fm = read_state(Path(a.dir).resolve())[0] if a.dir else {"profile": DEFAULT_PROFILE}
    if getattr(a, "models", False) and a.name:
        resolved = resolve_model(a.name)
        check_platform(fm, *resolved[:2])
        print(" ".join(x for x in resolved if x))
        return
    if getattr(a, "models", False):
        if only_agent(fm) in (None, "codex"):
            print("codex_backends " + run_value(fm, "codex_backends"))
        if only_reviewers(fm):
            print("reviewers " + " ".join(only_reviewers(fm)))
        choice = len(AUTO_PAIR) if auto_workers(fm) else 0   # auto: either of the first two, picked per task by quota
        for i, n in enumerate(worker_chain(fm)):
            agent, model, eff = resolve_model(n)
            print(f"{'auto    ' if i < choice else 'primary ' if i == 0 else 'fallback'} {n:<8} {agent:<7}{model}{' ' + eff if eff else ''}")
    elif a.profiles:
        for k, p in PROFILES.items():
            if k != LEGACY_PROFILE or run_value(fm, "profile") == LEGACY_PROFILE:
                print(f"{k:<14}{p['name']:<17}{p['about']}")
    else:
        print("\n".join(run_config(fm, short=a.short)))


def cmd_handoff(a) -> None:
    """Save checkpoint notes, or prepare a quiet-point transfer completed by successor claim."""
    d = Path(a.dir).resolve()
    fm, body = read_state(d)
    if only_agent(fm) in ("codex", "agy") and not (a.save_only or getattr(a, "abort", False)):
        raise SystemExit(f"{fm['profile']} uses checkpoints. Run handoff with --save-only.")
    if getattr(a, "watch", None) is not None:
        # In the Claude app a successor started by the lead is a card that waits for the user's click (2026-11-17: 16 h idle).
        start = fm.get("handoff_pending")
        if not start:
            print("no hand-off pending")
            return
        deadline = time.time() + a.watch * 60
        while time.time() < deadline:
            time.sleep(max(0.2, min(30.0, deadline - time.time())))
            if read_state(d)[0].get("handoff_pending") != start:
                print("hand-off no longer pending (the successor claimed, or it was aborted): check STATE before ending this lead")
                return
        print(f"no successor claimed within {a.watch:g} min: run marathon.py handoff-abort {d}, withdraw the successor card "
              "(dismiss_task), and keep leading here; Claude Code compacts the context by itself")
        return
    if getattr(a, "abort", False):
        fm.pop("handoff_pending", None)
        write_state(d, fm, body)
        print("handoff aborted; the old lead keeps running")
        return
    running = [] if a.save_only else running_workers(d)
    if running and not a.force:
        raise SystemExit(f"workers still running ({', '.join(running)}): their notices come back to this session. "
                         "Rotate after they report (or --force if they are dead and marked)")
    n = int(hours(fm.get("rotations"))) + (0 if fm.get("handoff_pending") else 1)
    if not a.save_only:
        fm["rotations"] = str(n)
        fm["lead_sessions"] = ",".join(lead_sessions(fm))
        fm["handoff_pending"] = fm.get("handoff_pending") or iso()
    label = "checkpoint" if a.save_only else f"rotation {n}"
    live = [r for r in read_workers(d) if r["id"] in set(running_workers(d))]
    lines = ([f"- {iso()} {label}: {a.why or 'before going idle'}", f"- next: {fm.get('next', '?')}"]
             + [f"- running {r['id']} ({r.get('model') or '?'}, since {r.get('started') or '?'}): report {r.get('report') or '?'}" for r in live]
             + [f"- asking {r['id']}: questions in {r.get('report') or '?'}; answer with steer" for r in asking_workers(d)]
             + [f"- {x}" for x in (a.note or [])])
    resume_prompt = (f"Resume marathon {d} (lead rotation {n}). Read STATE.md (Handoff section first) and CHARTER.md, "
                     f"run marathon.py claim {d}, then continue from next. Do not re-read old transcripts.")
    if not a.save_only:
        lines.append("- Resume prompt: " + resume_prompt)
    body = set_section(body, "Handoff", lines) if "## Handoff\n" in body else body.rstrip("\n") + "\n\n## Handoff\n" + "\n".join(lines) + "\n"
    stamp = now().isoformat(timespec="seconds")  # compared with file times by stop_hook.handoff_stale, so seconds
    if a.save_only:
        raw = (d / "STATE.md").read_text(encoding="utf-8-sig").replace("\r\n", "\n")
        head = re.match(r"^---\n.*?\n---\n?", raw, re.S).group(0)  # raw front matter: custom keys and quoting stay as written
        if re.search(r"(?m)^handoff_at:.*$", head):
            head = re.sub(r"(?m)^handoff_at:.*$", f"handoff_at: {stamp}", head, count=1)
        else:
            head = re.sub(r"\n---\n?$", f"\nhandoff_at: {stamp}\n---\n", head, count=1)
        state_transaction(d, head + body)
        print("Handoff notes saved (checkpoint)" + (f"; running: {', '.join(r['id'] for r in live)}" if live else ""))
        return
    fm["handoff_at"] = stamp
    write_state(d, fm, body)
    print("handoff pending: start the successor; keep this lead running until the successor runs claim.")
    print(f"If the successor cannot start, run marathon.py handoff-abort {d}.")
    print(f"Claude app: the successor card waits for a click. Start `marathon.py handoff {d} --watch 15` in the background "
          "right after it and abort when it reports no claim.")
    print("RESUME PROMPT (start the new lead session with exactly this):")
    print(f"Resume marathon {d} (lead rotation {n}). Read STATE.md (Handoff section first) and CHARTER.md, "
          f"run marathon.py claim {d}, then continue from next. Do not re-read old transcripts.")


# ---------- bounded state, questions and machine-wide resources ----------
def history_sections(text: str, title: str):
    return re.finditer(r"(?m)^## " + re.escape(title) + r"\n(?P<content>.*?)(?=^## |\Z)", text, re.S)


def state_transaction(d: Path, text: str | None = None) -> None:
    with file_lock(d / ".tmp" / "state-write.lock"):
        journal = d / ".tmp" / "state-write.json"
        def state_hash():
            return hashlib.sha256((d / "STATE.md").read_bytes()).hexdigest() if (d / "STATE.md").exists() else None
        def finish(data):
            if (d / "DECISIONS.md").exists() and not marathon_archive(d):
                raise SystemExit("DECISIONS.md is not marathon's archive; preserve it and move it before retrying")
            atomic_write(d / "DECISIONS.md", data["archive"])
            atomic_write(d / "STATE.md", data["state"])
            journal.unlink()
        if journal.exists():
            data = json.loads(journal.read_text(encoding="utf-8"))
            current = state_hash()
            # atomic_write uses UTF-8 with LF on every host.
            target = hashlib.sha256(data["state"].encode("utf-8")).hexdigest()
            if "before" in data and current in (data["before"], target):
                finish(data)
            else:
                stale = journal.with_suffix(".stale")
                if stale.exists():
                    stale = journal.with_name(journal.stem + "." + uuid.uuid4().hex + ".stale")
                journal.rename(stale)
                print(f"STATE changed after journal creation; kept newer file; lead must reconcile {stale}", file=sys.stderr)
                if text is not None:
                    raise SystemExit("STATE changed; reread before writing")
        if text is not None:
            text, archive = cap_state(d, text)
            if archive is None:
                atomic_write(d / "STATE.md", text)
            else:
                data = {"state": text, "archive": archive, "before": state_hash()}
                atomic_write(journal, json.dumps(data, ensure_ascii=False))
                finish(data)


def cap_state(d: Path, body: str) -> tuple[str, str | None]:
    pointer, moved = "Older decisions and log: DECISIONS.md", []
    def trim(m):
        content = m.group("content")
        entries = list(re.finditer(r"(?m)^(?:[-*+] |\d+[.)] )", content))
        if len(entries) <= 5:
            return m.group(0)
        start, end = entries[0].start(), entries[-5].start()
        moved.append(m.group(0)[:m.start("content") - m.start()] + content[start:end])
        return m.group(0)[:m.start("content") - m.start()] + content[:start] + content[end:]
    body = re.sub(r"(?m)^## (?:Decisions|Log)\n(?P<content>.*?)(?=^## |\Z)", trim, body, flags=re.S)
    archive, appended = d / "DECISIONS.md", None
    if moved:
        if archive.exists() and not marathon_archive(d):
            raise SystemExit("DECISIONS.md is not marathon's archive; preserve it and move it before retrying")
        previous = archive.read_text(encoding="utf-8") if archive.exists() else ARCHIVE_MARKER + "\n\n"
        appended = ARCHIVE_MARKER + "\n\n"
        for title in ("Decisions", "Log"):
            chunks = [m.group("content").strip("\n") for text in (previous, *moved) for m in history_sections(text, title)]
            if chunks:
                appended += "## " + title + "\n" + "\n".join(chunks) + "\n\n"
    if moved or marathon_archive(d):
        body = re.sub(r"(?m)^" + re.escape(pointer) + r"\n?", "", body).rstrip("\n") + "\n\n" + pointer + "\n"
    return body, appended


def history_lines(d: Path, body: str, title: str) -> list[str]:
    p = d / "DECISIONS.md"
    texts = ([p.read_text(encoding="utf-8")] if marathon_archive(d) else []) + [body]
    return [line for text in texts for m in history_sections(text, title)
            for line in m.group("content").splitlines() if line.strip()]


def ask_questions(path: str) -> list[dict]:
    try:
        qs = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        raise SystemExit(f"questions: {e}")
    # The kickoff auto_resume question (intake.md) rides along outside the 5-question budget.
    if not isinstance(qs, list) or not qs or sum(isinstance(q, dict) and q.get("id") != "auto_resume" for q in qs) > 5:
        raise SystemExit("questions: supply 1–5 questions (plus auto_resume at kickoff)")
    ids = set()
    for q in qs:
        if not isinstance(q, dict) or not isinstance(q.get("id"), str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", q["id"]):
            raise SystemExit("questions: each id must be a simple unique name")
        opts = q.get("options")
        if q["id"] in ids or not isinstance(q.get("text"), str) or not q["text"].strip() or len(q["text"]) > 160:
            raise SystemExit("questions: duplicate id or text outside 1–160 characters")
        if (not isinstance(opts, list) or not 1 <= len(opts) <= 8 or
                any(not isinstance(x, str) or not x.strip() for x in opts) or len(set(opts)) != len(opts) or (not q.get("must_decide") or q.get("default") is not None) and q.get("default") not in opts):
            raise SystemExit("questions: unique options required; default must be in options")
        if "must_decide" in q and not isinstance(q["must_decide"], bool):
            raise SystemExit("questions: must_decide must be boolean")
        ids.add(q["id"])
    return qs


def ask_widget(data: dict) -> str:
    esc, fields = html.escape, []
    for q in data["questions"]:
        options = []
        compact = len(q["options"]) > 4
        for i, label in enumerate(q["options"]):
            code = chr(65 + i)
            chosen = not q.get("must_decide") and label == q["default"]
            options.append(f'<option value="{code}"{" selected" if chosen else ""}>{code} · {esc(label)}</option>' if compact else
                           f'<label><input type="radio" name="{q["id"]}" value="{code}"{" checked" if chosen else ""}><span>{code} · {esc(label)}</span></label>')
        choices = (f'<select name="{q["id"]}"><option value="" disabled{" selected" if q.get("must_decide") else ""}>Choose one</option>{"".join(options)}</select>'
                   if compact else '<div>' + "".join(options) + '</div>')
        fields.append(f'<fieldset><legend>{esc(q["text"])}{" (choose one)" if q.get("must_decide") else ""}</legend>{choices}</fieldset>')
    widget = '''<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Choose next steps</title>
<style>body{margin:0;background:var(--k-page,#fff);color:var(--k-ink,#222);font:16px/1.25 "Segoe UI",-apple-system,"Microsoft YaHei UI",sans-serif}form{padding:16px;max-width:640px;margin:auto}fieldset{border:0;padding:0;margin:0 0 10px;min-width:0}legend{font-weight:700;margin-bottom:4px;overflow-wrap:anywhere;max-height:2.5em;overflow:auto}fieldset div{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);gap:4px}label{display:flex;align-items:center;gap:4px;height:44px;border:1px solid #bbb;border-radius:5px;padding:0 6px;box-sizing:border-box;min-width:0;cursor:pointer}label:has(:checked){background:#eee;border-color:#333}input{margin:0;accent-color:#333;flex-shrink:0}span{overflow:auto;max-height:2.5em;overflow-wrap:anywhere}select{font:inherit;width:100%;height:44px;box-sizing:border-box}button{font:inherit;min-height:44px;width:100%;border:0;border-radius:5px;background:#222;color:#fff;cursor:pointer}button:disabled{opacity:.45;cursor:default}</style>
<form data-ask="SETID">FIELDS<button disabled>Confirm</button></form><script>(()=>{const f=document.querySelector('form[data-ask="SETID"]'),b=f.querySelector('button'),sets=[...f.querySelectorAll('fieldset')];const choice=s=>s.querySelector('select')||s.querySelector('input:checked');const ready=()=>b.disabled=sets.some(s=>!choice(s)?.value);f.onchange=ready;f.onsubmit=e=>{e.preventDefault();if(!b.disabled)sendPrompt('ASK SETID: '+sets.map(s=>{const x=choice(s);return x.name+'='+x.value}).join(' '))};ready()})();</script>'''
    widget = widget.replace("SETID", data["id"]).replace("FIELDS", "".join(fields))
    if len(widget.encode("utf-8")) > 6 * 1024:
        raise SystemExit("questions: widget exceeds 6 KB; shorten questions/options")
    return widget


def ask_answers(data: dict, text: str) -> dict:
    text = unicodedata.normalize("NFKC", text).strip()
    if text.startswith("ASK "):
        prefix, sep, text = text.partition(":")
        if not sep or prefix != "ASK " + data["id"]:
            raise SystemExit("answers: wrong question set")
    agree = re.match(r"^(同意|agree\b|ok\b)\s*", text.strip(), re.I)
    answers, explicit, qs = {}, set(), data["questions"]
    if agree:
        answers = {q["id"]: data["defaults"][q["id"]] for q in qs if not q.get("must_decide")}
        text = text.strip()[agree.end():]
    text = re.sub(r"\b(\d+)\s+([A-Za-z])\b", r"\1\2", text)
    text = re.sub(r"\s*=\s*", "=", text)
    for token in re.split(r"[\s,;；]+", text.strip()):
        if not token:
            continue
        key, sep, value = token.partition("=")
        if not sep:
            match = re.fullmatch(r"(\d+)([A-Za-z])", token)
            if not match:
                raise SystemExit(f"answers: invalid choice {token}")
            key, value = match[1], match[2]
        q = next((q for q in qs if q["id"] == key), None)
        if q is None and (match := re.fullmatch(r"q?(\d+)", key, re.I)) and 1 <= int(match[1]) <= len(qs):
            q = qs[int(match[1]) - 1]
        value = value.upper()
        if q is None or len(value) != 1 or not 0 <= ord(value) - 65 < len(q["options"]) or q["id"] in explicit:
            raise SystemExit(f"answers: invalid/duplicate choice {token}")
        answers[q["id"]] = value
        explicit.add(q["id"])
    return answers


def cmd_ask(a) -> None:
    if getattr(a, "question", None):
        if a.file or a.resolve or a.status:
            raise SystemExit("ask: give either a question or --file / --resolve / --status")
        opts = [o.strip() for o in (a.options or "").split("|") if o.strip()]
        if len(opts) < 2:
            raise SystemExit('ask: a one-line question needs --options "A|B" (each option says what happens if chosen)')
        default = a.default or opts[0]
        if default not in opts and re.fullmatch(r"[A-Ha-h]", default) and ord(default.upper()) - 65 < len(opts):
            default = opts[ord(default.upper()) - 65]  # --default B = the second option
        q = {"id": "q1", "text": a.question.strip(), "options": opts, "default": default}
        path = Path(a.dir).resolve() / ".tmp" / "question-one.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps([q], ensure_ascii=False), encoding="utf-8")
        a.file = str(path)
    elif not (a.file or a.resolve or a.status):
        raise SystemExit('ask: give a question (ask <dir> "question" --options "A|B" --default A), or --file, --resolve or --status')
    timer = getattr(a, "at_deadline", False)
    if (a.answers is not None and not a.resolve) or (a.wait is not None and not a.file) or (timer and not a.resolve):
        raise SystemExit("ask: --answers needs --resolve; --wait needs --file; --at-deadline needs --resolve")
    d, target = Path(a.dir).resolve(), None
    while True:
        with file_lock(d / ".tmp" / "state-command.lock", label="state command"), file_lock(d / ".tmp" / "ask.lock"):
            pending = ask_step(a, d, target)
        if not timer or not pending:
            return
        target = pending["id"]
        a.answers = None
        time.sleep(min(15, max(0, (dt.datetime.fromisoformat(pending["deadline"]) - now()).total_seconds())))


def ask_step(a, d: Path, target: str | None = None):
    fm, body = read_state(d)
    data = json.loads(fm["asking"]) if fm.get("asking") else None
    if target and (not data or data["id"] != target):
        outcome = next((line for line in reversed(history_lines(d, body, "Decisions")) if f"ASK {target}:" in line), "answered or replaced")
        print(f"CLOSED {target}: {outcome}", flush=True)
        return
    if a.status:
        pending = [q["id"] for q in data["questions"] if q["id"] not in data.get("answers", {})] if data else []
        print(f"OPEN {data['id']} · {max(0, math.ceil((dt.datetime.fromisoformat(data['deadline']) - now()).total_seconds()))} seconds left; unanswered: {', '.join(pending)}" if data else "CLOSED: no open question set")
        return
    if a.file:
        if data:
            raise SystemExit("asking: a question set is already open; resolve it first")
        qs = ask_questions(a.file)
        wait = a.wait if a.wait is not None else float(fm.get("ask_wait") or 10)
        if not math.isfinite(wait) or wait < 0:
            raise SystemExit("ask_wait must be finite and nonnegative")
        data = {"id": uuid.uuid4().hex[:8], "deadline": (now() + dt.timedelta(minutes=wait)).isoformat(),
                "defaults": {q["id"]: chr(65 + q["options"].index(q["default"])) for q in qs if q.get("default") in q["options"]}, "questions": qs}
        widget = ask_widget(data)
        fm["asking"] = json.dumps(data, ensure_ascii=True, separators=(",", ":"))
        write_state(d, fm, body)
        if wait:
            print(widget + "\n\nPlain-text fallback:")
            for i, q in enumerate(qs, 1):
                opts = "; ".join(f"{chr(65+j)}={v}" for j, v in enumerate(q["options"]))
                print(f"{i}. {q['id']}: {q['text']} · {opts} · " + ("must decide (no default)" if q.get("must_decide") else f"default {data['defaults'][q['id']]}"))
            print(f"ASK {data['id']}: reply 同意 / agree / ok, or e.g. 1A / {qs[0]['id']}=A. Deadline {data['deadline']}")
            return data
    if not data:
        if a.answers and a.answers.strip():
            line = f"late answer {a.answers.strip()} (not applied; lead decides)"
            write_state(d, fm, add_to_section(body, "Decisions", f"{iso()} · {line}"))
            print(line)
        else:
            print("CLOSED: no open question set")
        return
    reply_id = re.match(r"ASK ([^:]+):", (a.answers or "").strip())
    if reply_id and reply_id[1] != data["id"] and any(f"ASK {reply_id[1]}:" in line for line in history_lines(d, body, "Decisions")):
        line = f"late answer {a.answers.strip()} (not applied; lead decides)"
        write_state(d, fm, add_to_section(body, "Decisions", f"{iso()} · {line}"))
        print(line)
        return data
    answers = dict(data.get("answers", {}))
    answers.update(ask_answers(data, a.answers or ""))
    expired = now() >= dt.datetime.fromisoformat(data["deadline"])
    pending = [q["id"] for q in data["questions"] if q["id"] not in answers]
    if not expired and pending:
        if answers:
            data["answers"] = answers
            fm["asking"] = json.dumps(data, ensure_ascii=True, separators=(",", ":"))
            write_state(d, fm, body)
        print(f"WAIT {data['id']}: deadline {data['deadline']}; unanswered: {', '.join(pending)}", flush=True)
        return data
    outcomes = []
    for q in data["questions"]:
        value = answers.get(q["id"])
        if value is None and q.get("must_decide"):
            body = add_to_section(body, "Parked for the user", f"ASK {data['id']} {q['id']}: {q['text']} (must decide)")
            outcomes.append(f"{q['id']}=parked")
        else:
            value = value or data["defaults"][q["id"]]
            outcomes.append(f"{q['id']}={value} ({q['options'][ord(value)-65]}; {'answer' if q['id'] in answers else 'default'})")
    outcome = f"ASK {data['id']}: " + "; ".join(outcomes)
    body = add_to_section(body, "Decisions", f"{iso()} · {outcome}")
    fm["asking"] = ""
    write_state(d, fm, body)
    print(outcome, flush=True)


def cmd_lock(a) -> None:
    if a.force and not a.release:
        raise SystemExit("lock: --force needs --release")
    if not math.isfinite(a.ttl) or a.ttl <= 0 or not a.owner.strip():
        raise SystemExit("lock: owner and positive finite ttl required")
    p = REGISTRY.parent / "browser.lock"
    with file_lock(p.with_suffix(".guard")):
        try:
            info = json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
            if info is not None and (not isinstance(info, dict) or not all(k in info for k in ("owner", "dir", "time", "ttl"))):
                raise ValueError("incomplete lease")
        except ValueError:
            info = {"owner": "<incomplete>", "dir": "?", "time": p.stat().st_mtime, "ttl": 30}
        age = max(0, time.time() - info["time"]) if info else 0
        live = info and age < info["ttl"] * 60
        same = info and info["owner"] == a.owner and project_key(Path(info["dir"])) == project_key(Path(a.dir))
        if live and not same and not (a.release and a.force):
            print(f"HELD browser: {info['owner']} · {info['dir']} · age {age:.0f}s")
            raise SystemExit(2)
        if a.status:
            print(f"HELD browser: {info['owner']} · {info['dir']} · age {age:.0f}s" if live else "FREE browser")
            return
        if a.release:
            if info and not same and not a.force:
                print(f"HELD browser: {info['owner']} · {info['dir']} · age {age:.0f}s")
                raise SystemExit(2)
            p.unlink(missing_ok=True)
            print("RELEASED browser")
            return
        if info:
            p.unlink()
        with p.open("x", encoding="utf-8") as f:
            json.dump({"owner": a.owner, "dir": str(Path(a.dir).resolve()), "time": time.time(), "ttl": a.ttl}, f)
        print(f"ACQUIRED browser: {a.owner} · ttl {a.ttl:g} min")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    visible = "init claim status set note log wait score evidence preflight worker usage handoff config install-hook ask lock"
    sp = ap.add_subparsers(dest="cmd", required=True, metavar="{" + visible.replace(" ", ",") + "}")

    def parser(name, command, *aliases, directory=True, **kw):
        p = sp.add_parser(name, **kw)
        for alias in aliases:
            sp._name_parser_map[alias] = p
        if directory:
            p.add_argument("dir", **({"nargs": "?"} if directory == "?" else {}))
        p.set_defaults(f=command)
        return p
    p = parser("init", cmd_init); p.add_argument("--type", required=True, choices=["game", "site", "research"])
    p.add_argument("--profile", choices=tuple(PROFILES), default=DEFAULT_PROFILE,
                   help="worker and review platforms (default: codex; use a -only profile for a single platform)")
    p.add_argument("--format", choices=sorted(x.stem for x in SCORING_DIR.glob("*.json")),
                   help="the user's scoring profile for this kind of deliverable; omit when it fits none (generic rubric)")
    p.add_argument("--revamp", choices=["hold", "go"],
                   help="include a manual baseline, blind comparison, rollback record and local preview; scores become report-only, CHARTER gets the "
                        "revamp G rows (scorecard, blind review PASS, frozen), the Revamp line and the go-live rule; hold = wait "
                        "for the user's go-live words, go = the request already says to go live")
    p.add_argument("--go-quote", help="with --revamp go: the user's go-live words, verbatim (重做并上线)")
    p.add_argument("--title", required=True); p.add_argument("--budget", type=float, default=12)
    p.add_argument("--mode", default="balanced", choices=["fast", "balanced", "efficient"])
    p.add_argument("--anywhere", action="store_true", help="compatibility flag; init accepts any directory")
    p = parser("set-status", cmd_set); p.add_argument("status", choices=STATUSES)
    p.add_argument("--reason", required=True)
    p.add_argument("--keep-big", help="with done: record why large files are retained")
    p = parser("claim", cmd_claim)
    p = parser("wait", cmd_wait, "gate-wait"); p.add_argument("what", nargs="?"); p.add_argument("--clear", action="store_true")
    p.add_argument("--for", dest="for_ids", help="worker ids: block until they end, at most --max minutes")
    p.add_argument("--max", type=float, default=55, help="minutes (default 55, inside the 1-hour prompt cache)")
    p.add_argument("--gate", action="store_true"); p.add_argument("--round", type=int); p.add_argument("--start", action="store_true")
    p = parser("log", cmd_log); p.add_argument("text", nargs="?"); p.add_argument("--lead", action="store_true")
    p.add_argument("--at")
    p = parser("note", cmd_note); p.add_argument("section", choices=["parked", "decision", "next", "now"])
    p.add_argument("text"); p.add_argument("--add", action="store_true", help="now: add a bullet instead of replacing the section")
    p = parser("backends", cmd_backends, directory=False, help="this PC's Codex backend order for every project")
    p.add_argument("order", nargs="?", help="subscription or api (put first), a comma list, or default; omit to show")
    p = parser("deliver", cmd_deliver, help="record a live link or output file in STATE Deliverables (progress reports list them)")
    p.add_argument("name"); p.add_argument("target", nargs="?", help="URL, or a path relative to the project (folder or glob allowed)")
    p.add_argument("--remove", action="store_true")
    p = parser("set", cmd_set); p.add_argument("pairs", nargs="*")
    p.add_argument("--status", choices=STATUSES); p.add_argument("--reason")
    p.add_argument("--keep-big", help="with --status done: record why large files are retained")
    p = parser("status", cmd_status, "report", "overview", directory="?", description="Without dir: scan immediate child folders of MARATHON_REPOS_ROOT if set; otherwise ~/repos and the current folder\'s parent. MARATHON_OVERVIEW_GLOBS overrides these patterns (os.pathsep-separated). Include registered projects in either case.")
    p.add_argument("--full", action="store_true"); p.add_argument("--report", action="store_true")
    p.add_argument("--since", help="ISO time (default: last report, else project start)")
    p.add_argument("--mark", action="store_true", help="record that the report was sent")
    p.add_argument("--save", help="with --mark: file (or - for stdin) holding the answer, appended to REPORTS.md")
    p.add_argument("--forecast", help='with --mark: your forecast, e.g. "next=74 end=76 chance=40" (next gate, final score, %% chance of the pass mark)')
    p.add_argument("--no-live", action="store_true", help="skip the live-link check")
    p.add_argument("--days", type=float, default=14, help="include paused/done projects touched in the last N days (default 14)")
    p.add_argument("--json", action="store_true")
    p.add_argument("--sessions", help='JSON file mapping a project folder (or name) to {"id": "local_…", "title": "…"}')
    p.add_argument("--widget", help="write the overview cards as an inline-widget HTML fragment to this file")
    p.add_argument("--markdown", action="store_true", help="print the phone-friendly overview table")
    p = parser("score", cmd_score); p.add_argument("--from", dest="src", action="append")
    p.add_argument("--final", action="store_true"); p.add_argument("--round", type=int)
    p.add_argument("--artifact"); p.add_argument("--reuse-round", type=int, help="final: reuse a passing dual round on the same clean SHA and rubric")
    p.add_argument("--carry-forward", action="store_true", help="focused re-gate: each reviewer's omitted keys carry the previous scored round; Astra stays full")
    p.add_argument("--adjudication", help="the lead's ruling file when the reviewers disagree (score prints ADJUDICATE)")
    p.add_argument("--astra-pending", action="store_true", help="Astra is past astra_wait: score with the Claude reviewer now, merge Astra later")
    p.add_argument("--late", action="store_true", help="rescore an earlier round with the late Astra report added (replaces that row)")
    p.add_argument("--missing-reason", help="mixed profiles only: if Astra is unavailable, final requires two configured Claude reviewers and a reason (at least 10 characters)")
    p = parser("evidence", cmd_evidence, help="prepare changes and a pre-gate evidence index")
    p.add_argument("--round", type=int, required=True)
    p = parser("preflight", cmd_preflight, "logins", directory=False)
    p.add_argument("--profile", choices=tuple(PROFILES), default=DEFAULT_PROFILE,
                   help="check only the AI tools used by this profile")
    p.add_argument("--type", default="site", choices=["game", "site", "research"])
    p.add_argument("--logins", nargs="+"); p.add_argument("urls", nargs="*", help=argparse.SUPPRESS)
    p = parser("install-hook", cmd_install_hook, directory=False); p.add_argument("--remove", action="store_true")
    p = parser("worker", cmd_worker, "workers", help="list quality, or update a worker row by id (key=value; +N adds)",
               formatter_class=argparse.RawDescriptionHelpFormatter, epilog="""codex_worker.py records its own workers. Record native Claude agents and bridge workers yourself:
  worker <dir> W12 agent=claude model=sonnet effort=high class=build
  worker <dir> W12 status=done minutes=12 input=12345 output=678
  worker <dir> W12 first_pass=y fix_lines=0 critical=0 major=0
A final status fills an empty `ended`; an empty status clears it, and another status clears it unless `ended` is given.
`backend` is the Codex backend actually used. Without an id: finished-worker statistics by model, effort and class
(--pool adds the other marathon projects found on this PC). Token accounting: marathon.py usage.""")
    p.add_argument("id", nargs="?"); p.add_argument("pairs", nargs="*")
    p.add_argument("--pool", action="store_true", help="include every marathon project on this PC")
    p = parser("usage", cmd_usage, help="token ledger: lead sessions, Claude sub-agents, Codex runs")
    p.add_argument("--by-role", action="store_true", help="group Claude sub-agents by metadata role")
    p.add_argument("--full", action="store_true")
    p = parser("handoff", cmd_handoff, "handoff-abort", help="prepare lead rotation; retain the old lead until the successor claims")
    p.add_argument("--why", help="start a fresh-lead transfer (only when the user asks); prints the successor's prompt")
    p.add_argument("--abort", action="store_true", help="withdraw a transfer the successor never claimed")
    p.add_argument("--note", action="append", help='repeatable: "pending: <instructions not yet done, verbatim, or none>" and '
                                                   '"believe: <judgments not written anywhere else, or none>"')
    p.add_argument("--force", action="store_true"); p.add_argument("--save-only", action="store_true", help="write Handoff notes only; no transfer")
    p.add_argument("--watch", type=float, metavar="MIN", help="wait up to MIN minutes for the successor's claim (run in the background)")
    p = parser("config", cmd_config, "models", directory="?", help="the run configuration (profile, lead, workers, gate) to show the user")
    p.add_argument("--short", action="store_true"); p.add_argument("--profiles", action="store_true")
    p.add_argument("--models", action="store_true"); p.add_argument("--name")
    p = parser("ask", cmd_ask, help="question widget, answers and deadline defaults", formatter_class=argparse.RawDescriptionHelpFormatter,
               epilog="""Forms:
  one question   ask <dir> "question" --options "A|B" --default A
  several        ask <dir> --file <dir>/.tmp/questions.json
                 a UTF-8 JSON array: [{"id":"mode","text":"Worker mode?","options":["codex","gemini","claude"],"default":"codex"}]
                 at most five (auto_resume may be a sixth), text up to 160 characters, up to 8 options;
                 "must_decide": true for login, payment, publishing, deletion, more budget: no default is ever applied
  timer          ask <dir> --resolve --at-deadline   polls STATE at most 15 s apart until answered or expired; locks are
                 released while it sleeps.
                 Claude: run it in the background, its exit wakes the lead. Codex: foreground only when nothing else is
                 left to do, otherwise ask <dir> --status at the next step.
  reply          ask <dir> --resolve --answers "<reply>"   同意 / agree / ok accepts the ordinary defaults, with overrides
                 such as 同意 2A; before the deadline a partial reply stays WAIT and lists what is unanswered.
At or after the deadline, resolving takes the answers given, applies the ordinary defaults to the rest and parks unanswered
must-decide items. ask records the Decisions and clears the open set; the lead applies the choices to CHARTER and the
configuration. A reply to a set that has closed is recorded for the lead, not applied. Resolve an open set before replacing it. Show the printed HTML unchanged with show-widget when
available, else its text fallback.""")
    p.add_argument("question", nargs="?", help='one question: ask <dir> "question" --options "A|B" --default A')
    p.add_argument("--options", help='choices separated by |; each says in one sentence what happens if it is chosen')
    p.add_argument("--default", help="an option's text or letter; without it, the first option")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--file", help="several questions as a JSON array (see below)")
    g.add_argument("--resolve", action="store_true", help="close the open set: with --answers, or --at-deadline")
    g.add_argument("--status", action="store_true", help="show the open set and its deadline")
    p.add_argument("--wait", type=float, help="minutes before defaults apply (default ask_wait, 10; 0 applies them at once)")
    p.add_argument("--answers", help="the user's reply, as written")
    p.add_argument("--at-deadline", action="store_true", help="with --resolve: wait for the deadline, then apply the defaults")
    p = parser("lock", cmd_lock, help="machine-wide browser lease"); p.add_argument("resource", choices=["browser"])
    p.add_argument("--owner", required=True); p.add_argument("--ttl", type=float, default=30); p.add_argument("--force", action="store_true")
    g = p.add_mutually_exclusive_group(); g.add_argument("--release", action="store_true"); g.add_argument("--status", action="store_true")
    argv = sys.argv[1:]
    if argv[:2] == ["worker", "list"]:
        argv = ["worker", *argv[2:]]
    a = ap.parse_args(argv)
    for alias, flag in (("report", "report"), ("gate-wait", "gate"), ("handoff-abort", "abort"), ("models", "models")):
        if a.cmd == alias:
            setattr(a, flag, True)
    if getattr(a, "keep_big", None) and getattr(a, "status", None) != "done":
        ap.error("--keep-big requires status done")
    if a.cmd in ("status", "report", "overview"):
        if a.report and not a.dir: ap.error("status --report requires dir")
    elif a.cmd == "set":
        if a.status and (a.reason is None or a.pairs): ap.error("--status requires --reason and no key=value pairs")
        if not a.status and (not a.pairs or a.reason): ap.error("set requires key=value pairs or --status with --reason")
    elif a.cmd in ("wait", "gate-wait"):
        if a.gate and a.round is None: ap.error("--gate requires --round")
    elif a.cmd in ("preflight", "logins"):
        if a.cmd == "logins":
            if not a.urls: ap.error("logins requires urls")
            a.logins = a.urls
    elif a.cmd in ("handoff", "handoff-abort"):
        if not a.abort and a.watch is None and a.why is None and not a.save_only: ap.error("handoff requires --why or --abort")
    elif a.cmd in ("config", "models"):
        if not (a.models or a.profiles) and not a.dir: ap.error("config requires dir or --models")
    if a.f == cmd_log and a.text == "-":
        a.piped_text = input_text()
    if a.f == cmd_status and a.report and a.mark and a.save == "-":
        a.saved_text = sys.stdin.buffer.read().decode("utf-8-sig")
    d = Path(a.dir).resolve() if getattr(a, "dir", None) else None
    writes = a.f in (cmd_claim, cmd_set, cmd_note, cmd_log, cmd_wait, cmd_score, cmd_handoff) and not getattr(a, "for_ids", None)
    writes = writes or (a.f == cmd_status and a.report and a.mark)
    if d and (d / "STATE.md").exists() and writes:
        with file_lock(d / ".tmp" / "state-command.lock", timeout=10, label="state command"):
            a.f(a)
    else:
        a.f(a)


if __name__ == "__main__":
    main()
