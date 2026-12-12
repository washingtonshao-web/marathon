"""python -m pytest test_fact_diff.py"""
import importlib.util, pathlib

spec = importlib.util.spec_from_file_location("fact_diff", pathlib.Path(__file__).with_name("fact_diff.py"))
fd = importlib.util.module_from_spec(spec); spec.loader.exec_module(fd)


def diff(a, b):
    x, y = fd.facts(a), fd.facts(b)
    return sorted((x - y).elements()), sorted((y - x).elements())


def test_unchanged_wording_change_is_ok():
    assert diff("Sol 首字 1.7–5.6 秒，12-05 起过期。", "停用后 Sol 首字只要 1.7–5.6 秒；12-05 起就过期了。") == ([], [])


def test_number_change_is_caught():
    missing, added = diff("失败率 3.8%，共 2,100 次。", "失败率约 4%，共 2100 次。")
    assert ("number", "3.8%") in missing and ("number", "4%") in added
    assert ("number", "2100次") not in missing  # 2,100 and 2100 are the same number


def test_quote_link_and_code_kept():
    a = "他说“先别动”，见 https://example.com/a ，账号 Example-3h.test。"
    missing, added = diff(a, "他说“先不动”，见 https://example.com/a ，账号 Example-3h.test。")
    assert missing == [("quote", "“先别动”")] and added == [("quote", "“先不动”")]


def test_date_digits_not_double_counted():
    assert fd.facts("2026-12-07 发布") == fd.facts("2026-12-07发布")
