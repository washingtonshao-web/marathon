#!/usr/bin/env python3
"""Count machine-sounding writing patterns ("AI 味") in Chinese or English text, per page and per site.

Usage:
    python ai_tells.py <file.html | file.md | file.txt | folder> [--json] [--examples N] [--skip method,sources]
    python ai_tells.py narration.txt --spoken      # a TTS script or subtitle text, written for the ear

Measures what the de-ai skill (patterns.md) defines:
  tells       sentence-level patterns (document tallies, meta narration, not-X-but-Y, signposts, inflated
              words, 进行+verb, stacked 的, four-character runs, English slop words), per 1,000 characters
  notes       annotation load in body text: 来源/出处/截至/截止/数据：/as of/[S12]-style refs, per 1,000 characters
  openers     tallies or meta lines inside the first 600 characters of a page (the first screen)
  repeats     stock frames (不等于, N 件事, 下一轮, 真正的…, 对我们意味着, 关键在于) used 3+ times: on a page and across
              the whole site, every use from the third counts as a tell
Characters = CJK characters, or words/2 for mostly-English text. nav, buttons, form controls, scripts,
styles, SVG, footer, aside and <details> drawers are skipped (drawers and footers are where sources belong).
In a folder, pages under 600 characters are ignored. Pages whose path contains a --skip word (default: method, source,
references, glossary) are listed but left out of the site verdict, since method talk belongs there.

The site verdict is character-weighted over the counted pages and gives a SUGGESTED cap for the `voice`
rubric key (10 = no cap):
  tells > 6/1k, or openers on >= 1/3 of pages -> 4;  tells > 3/1k, openers on any page, or notes > 7/1k -> 6;
  tells > 1.5/1k -> 8.
It is advisory evidence, not a verdict: a reviewer applies it unless they quote the hits and show they are
false positives, and a clean count with a dull voice still fails the read-aloud test. Thresholds were set on
one case (a talk site, owner score 60-65) and must be recalibrated as more user scores arrive.
--spoken adds two ear checks per sentence: number runs (3+ numbers read aloud in one sentence, e.g.
"百分之八十四、六十九、八十五", Chinese integers included) and long sentences (over 40 CJK characters), plus the
structure of a script (patterns.md D): route signs (先说…再说…最后说, 2+), attribution chains ("作者认为 / 专家提醒",
from the third), no view of our own (3+ attributions, no 我们认为/觉得/判断), footnotes read aloud (数的是, 说的是,
分母, 口径), closing hedges (不能代表, 仅供参考), unnamed drugs (一个新的 ADC) and an ending that restates the opening.
--genre BASELINE.json compares a paper with the human papers of its genre (a genre model built with
--make-baseline): every genre feature per 1,000 characters (the tells above plus hedges, novelty claims, self-reference,
signposts, contribution and limitation statements, list and bold use, sentence-length spread) against the human
median and 10th-90th percentile; features outside the human range are flagged and give a suggested genre_fit cap
(10 for 0-3 flags, 8 for 4-5, 6 for 6-7, else 4). Both sides are measured on the main-language body: the reference
list or endnotes (with or without a heading) and lines in the other language (the English abstract of a Chinese
paper) are left out, and only features of the paper's language count (no *_en flags on a Chinese paper).
--make-baseline OUT.json builds that baseline from a folder of human papers (Markdown or text); bodies under 1,500
CJK characters or 1,500 English words, holdout/ folders and our own drafts (s0-*, ours-*) are skipped and listed.
Exit code 0, except for a missing file, a .docx/.pdf input, or --genre on a folder.
"""
import argparse
import html
import json
import re
import sys
from pathlib import Path

SKIP_TAGS = r"script|style|svg|nav|button|select|option|template|noscript|textarea|label|footer|aside|details"
MIN_CHARS = 600
CJK = re.compile(r"[一-鿿]")
NUM = r"(?:\d+|[一二两三四五六七八九十]+)"
DOC_NOUN = r"(?:判断|信号|趋势|主题|看点|结论|倾向|要点|发现|启示|关键词|观察)"
TELLS = {
    # 12 条判断 / 五个信号 / 三大趋势 / 6 条倾向发生、4 条倾向不发生 (counts of the document's own claims)
    "tally": rf"{NUM}\s*(?:条|个|大|项)\s*{DOC_NOUN}|{NUM}\s*条[^。；\n]{{0,8}}[，,、]\s*{NUM}\s*条",
    # narration about the document instead of the subject
    "meta": r"本页|本节|本站|本报告|本文将|如下所示|以下将|口径|按照?[^。，；\n]{1,12}写",
    "not_but": r"(?:不是|并非|不只是|不仅仅是)[^。；\n]{1,30}(?:而是|更是)|，而非",
    "signpost": r"首先[^。]{1,80}其次|值得注意的是|需要指出的是|总的来说|综上所述?|总而言之|换句话说|一方面[^。]{1,40}另一方面",
    "inflated": r"赋能|闭环|抓手|底层逻辑|范式转移|全景|深度洞察|重塑|颠覆|里程碑式|标志着|彰显|见证了|助力|引领|生态位|新纪元|关键一步",
    "jinxing": r"进行了?(?:分析|评估|研究|讨论|比较|验证|优化|探索|布局|梳理)",
    "de_stack": r"[^，。；：、\n]{0,30}的[^，。；：、\n]{1,12}的[^，。；：、\n]{1,12}的",
    "four_run": r"(?:[一-鿿]{4}[、，]){2,}[一-鿿]{4}(?=[，。；])",
    "en_slop": r"(?i)\b(?:delve|tapestry|testament to|pivotal|underscores?|navigat(?:e|ing) the|landscape of|seamless(?:ly)?|"
               r"leverag(?:e|ing)|in conclusion|it'?s worth noting|not just [^.]{1,40} but)\b",
}
NUMBER = (r"\d+(?:\.\d+)?%?|百分之[零一二两三四五六七八九十百点]+|[零一二两三四五六七八九十百]+点[零一二三四五六七八九]+"
          r"|[零一二两三四五六七八九十百千万]{2,}")
SPOKEN = {"number_run": lambda s: len(re.findall(NUMBER, s)) >= 3, "long_sentence": lambda s: len(CJK.findall(s)) > 40}
# Spoken structure (--spoken): what makes a cleanly worded script still sound machine-made aloud (the films of one
# talk: 0 sentence tells, yet the user heard "非常 AI 化").
ROUTE = r"(?:先|再|接着|然后|最后)来?(?:说|讲|看)"  # 先说…再说…最后说: a table of contents read aloud
ATTRIB = (r"作者(?:认为|据此|指出|表示|提出)|研究者(?:认为|指出)"
          r"|(?:专家|嘉宾|讨论者|点评人)[^，。；\n]{0,6}?(?:认为|指出|提醒|建议|强调|说)")
VIEW = r"我们(?:认为|觉得|判断|看好|的判断|的看法)|我认为|我觉得|在我们看来"
SPOKEN_TELLS = {
    "footnote_read": r"(?:数|算|统计|指|说)的是|分母|口径",  # a denominator note or definition read out
    "hedge_close": r"不能代表|仅供参考|并不意味着|有待(?:进一步)?验证|还需要?更多",
    "vague_name": r"一[个款种](?:新的?)?[^，。；、\d]{0,6}?(?:组合|新药|ADC|疗法|方案)",  # name the drug or trial
}
STOP_BIGRAMS = {"我们", "这个", "一个", "不是", "就是", "这些", "他们", "可以", "没有", "什么", "如果", "因为", "所以",
                "还是", "已经", "自己", "以及", "能不", "不能", "这次", "会上"}
# Stock frames that are fine once and read as a template when repeated (one talk site: 不等于 ×11, N 件事 ×5).
REPEATS = {
    "不等于": r"不等于",
    "N 件事 / N 句话": rf"{NUM}\s*(?:件事|句话|样东西|个关键)",
    "下一轮 / 下一步": r"下一[轮步]",
    "真正的…": r"真正的(?:问题|门槛|关键|变化|分水岭|难点)",
    "对我们意味着 / 对我们来说": r"对我们(?:意味着|来说)",
    "关键是 / 关键在于": r"关键(?:是|在于)",
}
NOTES = r"来源|出处|截至|截止|(?:数据|资料)[：:]|[Aa]s of\b|\[\s*S?\d{1,4}\s*\]"


def visible_text(raw: str, is_html: bool) -> str:
    if is_html:
        raw = re.sub(rf"(?is)<({SKIP_TAGS})\b[^>]*>.*?</\1\s*>", " ", raw)
        main = re.search(r"(?is)<(main|article)\b[^>]*>(.*)</\1\s*>", raw)
        raw = main.group(2) if main else raw
        raw = re.sub(r"(?is)<br\s*/?>|</(p|li|h\d|div|tr|figcaption|header)>", "。\n", raw)
        raw = html.unescape(re.sub(r"(?s)<[^>]+>", " ", raw))
    else:
        raw = re.sub(r"(?m)^\s*[#>|*-]+\s*", "", raw)
    return re.sub(r"[ \t\r\f\v]+", " ", raw)


def size(text: str) -> float:
    cjk = len(CJK.findall(text))
    words = len(re.findall(r"[A-Za-z]{2,}", text))
    return float(cjk) if cjk >= words / 2 else words / 2


def cap(tells_k: float, notes_k: float, opener_share: float) -> int:
    if tells_k > 6 or opener_share >= 1 / 3:
        return 4
    if tells_k > 3 or opener_share > 0 or notes_k > 7:
        return 6
    return 8 if tells_k > 1.5 else 10


class Hit:
    def __init__(self, start, end):
        self.start, self.end = (lambda: start), (lambda: end)


def spoken_hits(text: str) -> dict:
    found = {k: [] for k in SPOKEN}
    pos = 0
    for sent in re.split(r"(?<=[。！？!?\n])", text):
        for k, test in SPOKEN.items():
            if sent.strip() and test(sent):
                found[k].append(Hit(pos, pos + len(sent)))
        pos += len(sent)
    route = list(re.finditer(ROUTE, text))
    found["route_signs"] = route if len(route) >= 2 else []
    attrib = list(re.finditer(ATTRIB, text))
    found["attribution_chain"] = attrib[2:]  # one or two "作者认为" are fine; every one from the third is a tell
    found["no_own_view"] = attrib[:1] if len(attrib) >= 3 and not re.search(VIEW, text) else []
    for k, p in SPOKEN_TELLS.items():
        found[k] = list(re.finditer(p, text))
    found["echo_close"] = echo_close(text)
    return found


def echo_close(text: str) -> list:
    """The last two sentences restate the opening: 6+ shared content bigrams with the first 30% of the script."""
    sents = [s for s in re.split(r"(?<=[。！？!?])", text) if CJK.search(s)]
    if len(sents) < 8:
        return []
    def grams(s):
        return {a + b for a, b in zip(s, s[1:]) if CJK.match(a) and CJK.match(b)} - STOP_BIGRAMS
    head = text[:int(len(text) * 0.3)]
    tail = "".join(sents[-2:])
    if len(grams(head) & grams(tail)) < 6:
        return []
    start = text.rfind(sents[-2].strip())
    return [Hit(start, start + len(sents[-2].strip()))]


def scan(path: Path, root: Path, skip: list, n_ex: int, spoken: bool = False) -> dict:
    raw = path.read_text(encoding="utf-8", errors="ignore")
    text = visible_text(raw, path.suffix.lower() in (".html", ".htm"))
    chars = max(size(text), 1.0)
    hits = {k: [m for m in re.finditer(p, text)] for k, p in TELLS.items()}
    if spoken:
        hits |= spoken_hits(text)
    repeats = {name: len(re.findall(pat, text)) for name, pat in REPEATS.items()}
    base = sum(len(v) for v in hits.values())
    for name, pat in REPEATS.items():  # a stock frame used 3+ times on one page: every use from the third counts
        ms = list(re.finditer(pat, text))
        if len(ms) >= 3:
            hits["repeat " + name] = ms[2:]
    notes = len(re.findall(NOTES, text))
    head = text.lstrip()[:600]
    openers = len(re.findall(TELLS["tally"], head)) + len(re.findall(TELLS["meta"], head))
    total = sum(len(v) for v in hits.values())
    rel = str(path.relative_to(root)) if path != root else path.name
    counted = not any(w in rel.lower() for w in skip)
    examples = []
    for k, ms in hits.items():
        for m in ms[:n_ex]:
            examples.append(f"{k}: …{text[max(0, m.start() - 20):m.end() + 20].strip()}…")
    return {"page": rel, "chars": int(chars), "tells": total, "tells_per_1k": round(total / chars * 1000, 1),
            "by_kind": {k: len(v) for k, v in hits.items() if v}, "notes": notes,
            "notes_per_1k": round(notes / chars * 1000, 1), "counted": counted, "openers": openers,
            "tells_base": base, "repeats": repeats,
            "voice_cap": cap(total / chars * 1000, notes / chars * 1000, 1.0 if openers else 0.0), "examples": examples}


# Genre features: counted per 1,000 characters on papers and compared with human papers of the same genre.
GENRE = {
    "hedge_zh": r"可能|或许|大概|似乎|推测|疑|恐怕|未必|尚难|待考|存疑|姑且",
    # "may" lower-case only, so the month May is not a hedge
    "hedge_en": r"\bmay\b|(?i:\b(?:might|could|possibly|likely|suggests?|appears? to|potentially|perhaps)\b)",
    "novelty_claim": r"(?i)首次|首创|填补[^。]{0,6}空白|前所未有|for the first time|\bnovel\b|to (?:the best of )?our knowledge|first (?:study|report|to)",
    "contribution": r"(?i)本文的?贡献|贡献(?:在于|有[一二三两])|our contributions?|we (?:make|offer) (?:three|two|four) contributions",
    "limitation": r"(?i)局限|不足之处|limitations?\b|caveat",
    "self_ref_zh": r"笔者|本文|我们",
    "self_ref_en": r"\b(?:[Ww]e|[Oo]ur|us)\b",  # case-sensitive "us", so "US" (the country) does not count
    "signpost_en": r"(?i)\b(?:first(?:ly)?|second(?:ly)?|third(?:ly)?|moreover|furthermore|additionally|notably|importantly|overall|taken together)\b",
    "em_dash": r"——|—|--",
    "bullet_line": r"(?m)^\s*(?:[-*•]|\d+[.)])\s+",
    "bold": r"\*\*[^*\n]{1,60}\*\*|<(?:b|strong)>",
    "colon_heading": r"(?m)^#{1,4} [^\n]{1,60}[:：][^\n]+$",
}
# Features that only make sense in one language: a Chinese paper is not flagged on English hedges and vice versa.
EN_ONLY = {"hedge_en", "self_ref_en", "signpost_en", "en_slop"}
ZH_ONLY = {"hedge_zh", "self_ref_zh", "tally", "meta", "not_but", "signpost", "inflated", "jinxing", "de_stack", "four_run"}
# Bold left by PDF/XML conversion, not by the author: figure and table labels, structured-abstract labels, p-value stars.
CONVERSION_BOLD = re.compile(
    r"\*\*\s*(?:(?:Extended Data |Supplementary )?(?:Fig(?:ure)?s?\.?|Tables?)\s*[\dA-Z]+[a-z]?\.?|[A-Z][A-Z &]{2,40}:?"
    r"|(?:Abstract|Background|Purpose|Methods?|Results?|Conclusions?|Keywords?|摘\s*要|关键词)[:：]?"
    r"|[^*\n]{0,20}\b[pPq]\s*[<≤=][^*\n]{0,40}|[,;/#\s][^*\n]{0,40})\s*\*\*")
# Start of the reference list or endnotes: a heading line (Markdown #, bold, numbering, trailing colon all optional).
# Chinese-ordinal headings ("三、注释") are left alone: in a 考释 paper that is the commentary, i.e. body text.
REF_SPLIT = (r"(?im)^[ \t]*(?:#{1,4}[ \t]*)?(?:\*\*)?[ \t]*(?:(?:\d{1,2}|[IVX]{1,4})[.)．][ \t]*|\d{1,2}[ \t]+)?[【\[〔]?"
             r"(?:references?(?:[ \t]+(?:and[ \t]+notes|cited))?|notes(?:[ \t]+and[ \t]+references)?|bibliography"
             r"|works[ \t]+cited|literature[ \t]+cited|footnotes|endnotes|[参參][ \t]*考[ \t]*[文書书][ \t]*[献獻目]|参考资料|[引徵征][用引]?[文書书][献獻目]"
             r"|[注註][ \t]*[释釋]|附[ \t]*[注註]|注)[】\]〕]?[ \t]*(?:\*\*)?[ \t]*[:：]?[ \t]*(?:\*\*)?[ \t]*$")
# One line of a note or reference list: [1] / ［1］ / 【1】 / ①, 注1, "1 Author.Title[M]" (GB/T 7714), "Smith, J. 1994",
# or a Chinese entry with a year or page: 田煒（2010）《古璽探研》 / 刘戈 《回鹘文买卖契约译注》, 中华书局, 2006 年.
NOTE_LINE = re.compile(r"^\s*(?:[\[［【〔]\s*\d{1,3}\s*[\]］】〕]|[①-⑳㉑-㉟㊱-㊿]|注\s*[\d①-⑳]"
                       r"|\d{1,3}[.．、]?\s*\S.{0,200}\[(?:M|J|C|D|N|R|EB/OL|Z)\]"
                       r"|[A-Z][A-Za-z'\u2019\-]+,\s+(?:[A-Z]\.|[A-Z][a-z]+).{0,120}\b(?:1[89]|20)\d\d[a-z]?\b"
                       r"|(?:\d{1,4}\s?)?[^，,。；;《\n]{2,25}?\s?(?:[（(]\d{4}[a-z]?[）)]|[:：]?\s?《.*?"
                       r"(?:\d{4}|第\s*\d+\s*[页頁册冊辑輯期卷])))")
BACK_FLOOR = 0.35  # a reference block starts after the first 35% of the file (Chinese endnotes can fill half of it)


def body_only(raw: str) -> str:
    """The paper without its reference list or endnotes, with or without a heading."""
    n = len(raw)
    cuts = []
    heads = list(re.finditer(REF_SPLIT, raw))
    seen = {}
    for m in heads:
        seen[m.group(0).strip()] = seen.get(m.group(0).strip(), 0) + 1
    for m in heads:
        if m.start() < n * BACK_FLOOR or seen[m.group(0).strip()] >= 3:
            continue  # too early, or a per-page footnote label repeated through the text
        near = [s.strip() for s in raw[max(0, m.start() - 80):m.end() + 80].splitlines() if s.strip()]
        if len(near) >= 3 and all(len(s) <= 15 for s in near):
            continue  # one word per line: a broken-up sentence, not a heading
        cuts.append(m.start())
        break
    # A run of note lines at the end without a heading (a few trailer lines such as 收稿日期 or a page number allowed).
    lines = raw.splitlines(keepends=True)
    offs, pos = [], 0
    for ln in lines:
        offs.append(pos)
        pos += len(ln)
    top, marks, gap, trailer = None, 0, 0, 0
    for i in range(len(lines) - 1, -1, -1):
        s = lines[i].strip()
        if not s:
            continue
        if NOTE_LINE.match(s):
            top, marks, gap = i, marks + 1, 0
        elif top is None:
            trailer += 1
            if trailer > 8 or len(s) > 80:
                break
        else:
            gap += 1
            if gap > 3:
                break
    if top is not None and marks >= 3 and offs[top] >= n * BACK_FLOOR:
        cuts.append(offs[top])
    return raw[:min(cuts)] if cuts else raw


def main_language(raw: str, lang: str) -> str:
    """Drop lines written in the other language (the English abstract of a Chinese paper, a Chinese abstract in an
    English one), so they do not add features to the main text."""
    keep = []
    for ln in raw.splitlines(keepends=True):
        cjk, words = len(CJK.findall(ln)), len(re.findall(r"[A-Za-z]{2,}", ln))
        if lang == "zh" and words >= 4 and cjk < words / 2:
            continue
        if lang == "en" and cjk >= 10 and cjk >= words / 2:
            continue
        keep.append(ln)
    return "".join(keep)


def genre_features(raw: str, is_html: bool = False) -> dict:
    """Per-1,000-character rates of every tell kind and genre feature, plus sentence-length mean and spread."""
    text = visible_text(raw, is_html)
    bullets = len(re.findall(GENRE["bullet_line"], raw))
    headings = len(re.findall(GENRE["colon_heading"], raw))
    # counted on the source (visible_text drops leading ** of a line), minus bold left by format conversion
    bold = len(re.findall(GENRE["bold"], raw)) - len(CONVERSION_BOLD.findall(raw))
    chars = max(size(text), 1.0)
    out = {k: len(re.findall(p, text)) / chars * 1000 for k, p in TELLS.items()}
    out["notes"] = len(re.findall(NOTES, text)) / chars * 1000
    for k, p in GENRE.items():
        n = {"bullet_line": bullets, "colon_heading": headings, "bold": max(bold, 0)}.get(k)
        n = len(re.findall(p, text)) if n is None else n
        out[k] = n / chars * 1000
    zh = len(CJK.findall(text)) >= len(re.findall(r"[A-Za-z]{2,}", text)) / 2
    sents = [s for s in re.split(r"(?<=[。！？!?])\s*|(?<=\.)\s+(?=[A-Z])", text) if len(s.strip()) > 3]
    lens = [len(CJK.findall(s)) if zh else len(s.split()) for s in sents]
    if len(lens) >= 5:
        m = sum(lens) / len(lens)
        sd = (sum((x - m) ** 2 for x in lens) / len(lens)) ** 0.5
        out["sent_len_mean"], out["sent_len_cv"] = m, sd / m if m else 0.0
    return {k: round(v, 3) for k, v in out.items()}


def pct(vals: list, q: float) -> float:
    v = sorted(vals)
    if not v:
        return 0.0
    i = (len(v) - 1) * q
    lo, hi = int(i), min(int(i) + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (i - lo)


def is_zh(text: str) -> bool:
    return len(CJK.findall(text)) >= len(re.findall(r"[A-Za-z]{2,}", text)) / 2


def summarise(rows: list) -> dict:
    feats = {}
    for k in sorted({k for r in rows for k in r}):
        vals = [r[k] for r in rows if k in r]
        feats[k] = {"median": round(pct(vals, .5), 3), "p10": round(pct(vals, .1), 3), "p90": round(pct(vals, .9), 3), "n": len(vals)}
    return feats


def paper_text(raw: str, is_html: bool = False):
    """(main-language body as source text, language) of a paper: references cut, other-language lines dropped."""
    lang = "zh" if is_zh(visible_text(body_only(raw), is_html)) else "en"
    # other-language lines go first, so an English abstract printed after the notes (《考古》 style) does not hide them
    return body_only(main_language(raw, lang)), lang


# Minimum body length for a baseline paper: 1,500 CJK characters, or 1,500 English words (size() counts words / 2).
FLOOR = {"zh": 1500, "en": 750}


def make_baseline(folder: Path, out: Path) -> None:
    """Human-paper baseline, split by language (zh / en): a paper is compared with papers in its own language.
    Files in a holdout/ folder (blind-comparison controls) and our own drafts (s0-*, ours-*) are skipped."""
    files = sorted(p for p in folder.rglob("*") if p.suffix.lower() in (".md", ".txt", ".html", ".htm"))
    rows, skipped = {"zh": [], "en": []}, []
    for f in files:
        rel = f.relative_to(folder)
        if "holdout" in rel.parts[:-1] or re.match(r"(?:s0|ours)-", f.name):
            skipped.append({"file": str(rel), "why": "holdout or our own draft"})
            continue
        is_html = f.suffix.lower() in (".html", ".htm")
        raw, lang = paper_text(f.read_text(encoding="utf-8", errors="ignore"), is_html)
        n = size(visible_text(raw, is_html))
        if n < FLOOR[lang]:
            words = lang == "en"
            skipped.append({"file": str(rel), "lang": lang, "size": int(n * 2 if words else n),
                            "why": "body under 1500 English words" if words else "body under 1500 CJK characters"})
            continue
        rows[lang].append(genre_features(raw, is_html))
    by_lang = {lang: {"papers": len(r), "features": summarise(r)} for lang, r in rows.items() if r}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"folder": str(folder), "papers": sum(len(r) for r in rows.values()), "files": len(files),
                               "floor": {"zh": "1500 CJK characters", "en": "1500 English words"},
                               "skipped_n": len(skipped), "skipped": skipped, "by_lang": by_lang},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"baseline from {sum(len(r) for r in rows.values())} papers (of {len(files)} files, {len(skipped)} skipped, "
          f"reasons in the JSON): " + ", ".join(f"{k} {v['papers']}" for k, v in by_lang.items()) + f" -> {out}")


def genre_cap(flags: int) -> int:
    """Set on the two human corpora (2026-11): about 90% of published human papers have 3 or fewer flags."""
    return 10 if flags <= 3 else 8 if flags <= 5 else 6 if flags <= 7 else 4


def compare_genre(path: Path, base: Path, as_json: bool = False) -> None:
    bj = json.loads(base.read_text(encoding="utf-8"))
    is_html = path.suffix.lower() in (".html", ".htm")
    raw, lang = paper_text(path.read_text(encoding="utf-8", errors="ignore"), is_html)
    f = genre_features(raw, is_html)
    if "by_lang" in bj:
        if lang not in bj["by_lang"]:
            sys.exit(f"baseline has no {lang} papers; build one from {lang} papers of this genre")
        bj = {"papers": bj["by_lang"][lang]["papers"], "features": bj["by_lang"][lang]["features"]}
    b = bj["features"]
    other = EN_ONLY if lang == "zh" else ZH_ONLY
    rows, flags = [], 0
    for k, v in f.items():
        if k not in b or k in other:
            continue
        lo, hi, med = b[k]["p10"], b[k]["p90"], b[k]["median"]
        flag = "above" if v > hi and v - hi > 0.05 else "below" if v < lo and lo - v > 0.05 else ""
        if flag and k != "sent_len_mean":
            flags += 1
        rows.append({"feature": k, "ours": v, "median": med, "p10": lo, "p90": hi, "flag": flag})
    if as_json:
        sys.stdout.buffer.write((json.dumps({"paper": str(path), "language": lang, "baseline_papers": bj.get("papers"),
                                             "flags": flags, "suggested_genre_fit_cap": genre_cap(flags), "features": rows},
                                            ensure_ascii=False, indent=1) + chr(10)).encode("utf-8"))
        return
    out = [f"{'feature':16} {'ours':>7} {'median':>7} {'p10':>7} {'p90':>7}  flag"]
    out += [f"{r['feature']:16} {r['ours']:7.2f} {r['median']:7.2f} {r['p10']:7.2f} {r['p90']:7.2f}  {r['flag']}" for r in rows]
    out.append(f"outside the human 10-90% range: {flags} features -> suggested genre_fit cap {genre_cap(flags)} "
               f"(baseline: {bj.get('papers')} human {lang} papers; references and other-language lines left out)")
    sys.stdout.buffer.write(("\n".join(out) + "\n").encode("utf-8"))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("target")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--examples", type=int, default=2)
    ap.add_argument("--skip", default="method,source,references,glossary")
    ap.add_argument("--spoken", action="store_true", help="narration/subtitle script: add the ear checks")
    ap.add_argument("--genre", help="baseline.json of the genre (from --make-baseline): compare this paper with human papers")
    ap.add_argument("--make-baseline", dest="make_baseline", help="write a genre baseline JSON from the human papers in target folder")
    a = ap.parse_args()
    root = Path(a.target)
    if a.make_baseline:
        return make_baseline(root, Path(a.make_baseline))
    if not root.exists():
        sys.exit(f"not found: {root}")
    if root.is_file() and root.suffix.lower() in (".docx", ".doc", ".pdf", ".odt", ".rtf"):
        sys.exit(f"{root.name} is not plain text: convert it to Markdown or .txt first (pandoc, or the pdf / docx skill)")
    if a.genre:
        if not root.is_file():
            sys.exit("--genre compares one paper: give a .md, .txt or .html file, not a folder")
        if not Path(a.genre).is_file():
            sys.exit(f"--genre needs the baseline.json file of a genre model, not {a.genre}")
        return compare_genre(root, Path(a.genre), a.json)
    files = [root] if root.is_file() else sorted(p for p in root.rglob("*") if p.suffix.lower() in (".html", ".htm", ".md", ".txt"))
    skip = [w for w in a.skip.split(",") if w]
    floor = MIN_CHARS if root.is_dir() else 100  # folders: ignore stub pages; a single file is always scanned
    pages = [p for p in (scan(f, root, skip, a.examples, a.spoken) for f in files) if p["chars"] >= floor]
    counted = [p for p in pages if p["counted"]] or pages
    if not pages:
        sys.exit(f"no page with {floor}+ characters of text found")
    chars = sum(p["chars"] for p in counted)
    # Site verdict: page tells without the per-page repeat counts, plus stock frames repeated across the whole site.
    site_repeats = {name: sum(p["repeats"][name] for p in counted) for name in REPEATS}
    repeat_excess = sum(max(0, n - 2) for n in site_repeats.values())
    tells_k = (sum(p["tells_base"] for p in counted) + repeat_excess) / chars * 1000
    notes_k = sum(p["notes"] for p in counted) / chars * 1000
    opened = sum(1 for p in counted if p["openers"])
    summary = {"pages": len(counted), "chars": chars, "tells_per_1k": round(tells_k, 1), "notes_per_1k": round(notes_k, 1),
               "pages_with_openers": opened, "repeated_frames": {k: v for k, v in site_repeats.items() if v >= 3},
               "suggested_voice_cap": cap(tells_k, notes_k, opened / len(counted)),
               "leave_as_is": tells_k <= 1.5 and notes_k <= 7 and opened == 0}
    if a.json:
        sys.stdout.buffer.write((json.dumps({"summary": summary, "pages": pages}, ensure_ascii=False, indent=1) + chr(10)).encode("utf-8"))
        return
    out = [f"{'page':40} {'chars':>6} {'tells/1k':>8} {'notes/1k':>8} {'open':>4} cap"]
    for p in pages:
        out.append(f"{p['page'][:40]:40} {p['chars']:6d} {p['tells_per_1k']:8.1f} {p['notes_per_1k']:8.1f}"
                   f"{'' if p['counted'] else '*':1} {p['openers']:3d} {p['voice_cap']:3d}")
    out.append(f"ALL: {summary['pages']} counted pages, {chars} chars, tells {summary['tells_per_1k']}/1k, notes "
               f"{summary['notes_per_1k']}/1k, first-screen tallies/meta on {opened} pages → suggested voice cap "
               f"{summary['suggested_voice_cap']}   (* not counted in the site verdict)")
    out.append("VERDICT: LEAVE AS IS - below every threshold; change only what the read-aloud test flags (patterns.md Grades)"
               if summary["leave_as_is"] else
               "VERDICT: EDIT - fix the Act patterns, then Combine patterns where they cluster; leave the Leave patterns (patterns.md Grades)")
    if summary["repeated_frames"]:
        out.append("repeated stock frames across the site (3+ uses; each use from the third is a tell): "
                   + ", ".join(f"{k} ×{v}" for k, v in summary["repeated_frames"].items()))
    for p in pages:
        for e in p["examples"]:
            out.append(f"  {p['page'][:30]} {e}")
    sys.stdout.buffer.write(("\n".join(out) + "\n").encode("utf-8"))


if __name__ == "__main__":
    main()
