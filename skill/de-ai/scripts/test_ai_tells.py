"""Tests for the genre baseline (--make-baseline / --genre). Run: python test_ai_tells.py"""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "ai_tells.py"
sys.path.insert(0, str(HERE))
import ai_tells  # noqa: E402

HUMAN_ZH = "笔者以为此字当释为某。旧说以为从水，恐未必然。细审拓本，左旁实从木。" * 60
HUMAN_EN = ("We read the sign as a variant. Earlier readings may be mistaken, as the rubbing shows a clear stroke. "
            "The count is small, and the case rests on two inscriptions. ") * 120
AI_EN = ("**Key finding:** This novel study, for the first time, delves into the landscape of signs. "
         "Moreover, it underscores a pivotal shift — notably, our contributions are threefold.\n- point one\n- point two\n") * 40


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, encoding="utf-8")


def test_features_and_baseline():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        corpus = d / "corpus"
        corpus.mkdir()
        for i in range(4):
            (corpus / f"zh{i}.md").write_text(HUMAN_ZH + "\n# 参考文献\n首次 novel novel\n", encoding="utf-8")
            (corpus / f"en{i}.md").write_text(HUMAN_EN, encoding="utf-8")
        r = run(str(corpus), "--make-baseline", str(d / "b.json"))
        assert r.returncode == 0, r.stderr
        b = json.loads((d / "b.json").read_text(encoding="utf-8"))
        assert set(b["by_lang"]) == {"zh", "en"} and b["by_lang"]["zh"]["papers"] == 4
        assert b["by_lang"]["zh"]["features"]["novelty_claim"]["median"] == 0  # reference list is cut off
        (d / "ai.md").write_text(AI_EN, encoding="utf-8")
        out = json.loads(run(str(d / "ai.md"), "--genre", str(d / "b.json"), "--json").stdout)
        flagged = {r["feature"] for r in out["features"] if r["flag"] == "above"}
        assert {"novelty_claim", "bold", "bullet_line", "en_slop"} <= flagged, flagged
        assert out["suggested_genre_fit_cap"] <= 6
        (d / "h.md").write_text(HUMAN_EN, encoding="utf-8")
        out = json.loads(run(str(d / "h.md"), "--genre", str(d / "b.json"), "--json").stdout)
        assert out["flags"] <= 1 and out["suggested_genre_fit_cap"] == 10


def test_plain_mode_unchanged():
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "x.md"
        p.write_text("值得注意的是，本文将进行分析。" * 40, encoding="utf-8")
        r = run(str(p), "--json")
        s = json.loads(r.stdout)["summary"]
        assert s["tells_per_1k"] > 3 and "suggested_voice_cap" in s


def test_reference_block_cut():
    body = "正文。" * 400 + "\n"
    for h in ["## References", "References", "**References**", "## 5. References", "## Notes", "## Literature Cited",
              "## 参考文献：", "参考文献", "參考文獻", "注释：", "注：", "【参考文献】", "## 注 释"]:
        t = body + h + "\n[1] Smith J. 2020.\n"
        assert ai_tells.body_only(t) == body, h
    t = body + "## 三、注释\n释文的注释是正文。\n"
    assert ai_tells.body_only(t) == t  # the commentary section of a 考释 paper is body text
    t = body + "[1] 王国维：《观堂集林》，1959年。\n[2] 同上。\n[3] 李学勤：《新出青铜器研究》，1990年。\n本文收稿日期为2017年\n"
    assert ai_tells.body_only(t) == body  # a run of notes at the end, no heading
    t = "## 注释:\n" + body + "## 注释:\n" + body + "## 注释:\n" + body
    assert ai_tells.body_only(t) == t  # a per-page label repeated through the text is not the reference list


def test_language_matched_and_cap():
    assert [ai_tells.genre_cap(n) for n in (0, 3, 4, 5, 6, 7, 8)] == [10, 10, 8, 8, 6, 6, 4]
    assert not re.search(ai_tells.GENRE["hedge_en"], "Published in May 2020 in the US.")
    assert not re.search(ai_tells.GENRE["self_ref_en"], "Approved in the US.")
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        corpus = d / "corpus"
        corpus.mkdir()
        for i in range(4):
            (corpus / f"zh{i}.md").write_text(HUMAN_ZH, encoding="utf-8")
        (corpus / "short_en.md").write_text(HUMAN_EN[: len(HUMAN_EN) * 2 // 3], encoding="utf-8")  # about 2,100 words
        (corpus / "tiny_en.md").write_text(HUMAN_EN[:3000], encoding="utf-8")
        (corpus / "holdout").mkdir()
        (corpus / "holdout" / "control.md").write_text(HUMAN_ZH, encoding="utf-8")
        run(str(corpus), "--make-baseline", str(d / "b.json"))
        b = json.loads((d / "b.json").read_text(encoding="utf-8"))
        assert b["by_lang"]["en"]["papers"] == 1 and b["by_lang"]["zh"]["papers"] == 4  # short English paper kept
        why = {s["file"].replace("\\", "/"): s["why"] for s in b["skipped"]}
        assert b["skipped_n"] == 2 and "English words" in why["tiny_en.md"] and "holdout" in why["holdout/control.md"]
        abstract = ("\nAbstract: We argue that the pits may be later than suggested, and our reading could support it. "
                    "Moreover, we show that the evidence might be read differently; overall, our results suggest this.\n") * 3
        (d / "zh_abs.md").write_text(HUMAN_ZH + abstract, encoding="utf-8")
        out = json.loads(run(str(d / "zh_abs.md"), "--genre", str(d / "b.json"), "--json").stdout)
        assert out["language"] == "zh" and out["flags"] == 0, out["flags"]
        assert not any(r["feature"].endswith("_en") or r["feature"] == "en_slop" for r in out["features"])


def test_bad_inputs():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "b.json").write_text("{}", encoding="utf-8")
        (d / "x.docx").write_bytes(b"PK")
        assert run(str(d), "--genre", str(d / "b.json")).returncode != 0
        assert run(str(d / "x.docx")).returncode != 0
        assert run(str(d / "missing.md")).returncode != 0


if __name__ == "__main__":
    test_features_and_baseline()
    test_plain_mode_unchanged()
    test_reference_block_cut()
    test_language_matched_and_cap()
    test_bad_inputs()
    print("ok: 5 tests")
