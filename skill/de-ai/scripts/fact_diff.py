#!/usr/bin/env python3
"""Fact lock for a rewrite: every number, date, link, e-mail, code-like name and quotation in the original must
still be in the rewrite, and the rewrite must not add new ones.

Usage:
    python fact_diff.py before.(md|txt|html) after.(md|txt|html) [--json]
Exit 0 and "FACTS OK" when nothing changed; exit 1 and a list of what went missing or appeared otherwise.
A listed change is either restored or named in the report as intended (a typo fixed, a date the owner corrected).
Checks wording-independent facts only: it cannot tell whether "可能" became "已经" (read for that yourself).
"""
import argparse, collections, html, json, re, sys
from pathlib import Path

PATTERNS = {
    "link": r"https?://[^\s<>\"'）)，。]+",
    "email": r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+",
    "date": r"\d{4}[-/.年]\d{1,2}(?:[-/.月]\d{1,2}日?)?|\d{1,2}月\d{1,2}日|\d{1,2}-\d{2}(?=\D|$)",
    "time": r"\d{1,2}:\d{2}(?::\d{2})?",
    "number": r"[-+]?\d[\d,]*(?:\.\d+)?(?:\s?[–~-]\s?\d[\d,]*(?:\.\d+)?)?\s?(?:%|‰|万|亿|千|百|k|K|M|G|GB|MB|TB|ms|s|秒|分钟|小时|天|周|月|年|次|条|个|人|元|美元|tok/s|x|×)?",
    "code": r"\b(?=[A-Za-z0-9._-]*[A-Za-z])(?=[A-Za-z0-9._-]*[\d._-])[A-Za-z][A-Za-z0-9]*(?:[._-][A-Za-z0-9]+)+\b|\b[A-Z][a-z]+[A-Z]\w*\b|\b[A-Z]{2,}\d*\b",
    "quote": r"“[^”]{2,200}”|「[^」]{2,200}」|\"[^\"\n]{2,200}\"",
}
ORDER = ["link", "email", "date", "time", "quote", "code", "number"]  # earlier kinds blank their match out first


def text_of(path: Path) -> str:
    t = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix.lower() in (".html", ".htm"):
        t = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", t)
        t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    return t


def norm(kind: str, s: str) -> str:
    s = s.strip()
    if kind == "number":
        s = re.sub(r"\s+", "", s).replace(",", "").replace("~", "–").replace("-", "–")
        s = re.sub(r"^\+", "", s)
    if kind == "link":
        s = s.rstrip(".,;:")
    return s


def facts(text: str) -> collections.Counter:
    c = collections.Counter()
    for kind in ORDER:
        for m in re.finditer(PATTERNS[kind], text):
            v = norm(kind, m.group(0))
            if kind == "number" and not re.search(r"\d", v):
                continue
            c[(kind, v)] += 1
        text = re.sub(PATTERNS[kind], " ", text)  # a date's digits are not counted again as numbers
    return c


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("before"); ap.add_argument("after"); ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    b, f = facts(text_of(Path(a.before))), facts(text_of(Path(a.after)))
    missing = sorted((b - f).elements())
    added = sorted((f - b).elements())
    if a.json:
        print(json.dumps({"ok": not missing and not added, "missing": missing, "added": added}, ensure_ascii=False))
    elif not missing and not added:
        print(f"FACTS OK: {sum(b.values())} facts kept ({', '.join(f'{k} {n}' for k, n in sorted(collections.Counter(k for k, _ in b.elements()).items()))})")
    else:
        for label, items in (("MISSING from the rewrite", missing), ("ADDED by the rewrite", added)):
            if items:
                print(f"{label}:")
                for kind, v in items:
                    print(f"  {kind:7} {v}")
    sys.exit(0 if not missing and not added else 1)


if __name__ == "__main__":
    main()
