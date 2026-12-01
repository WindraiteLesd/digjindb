"""测试: 删掉词条行/词条里的人员后, 上方只读汇总也要跟着消失.

用户 m23834: 「这张专辑里没有黑魔参与, 我在下面删除了但是预览里仍在显示」.

原因是上方汇总 `rebuildSummary()` 每次都从 `data-artists` 起头重建, 而
「词条里删人」（`[data-credit-person-del]`）当初只调 `dropFromBase()`
删属性、**删整行（`[data-pair-del]`）那条路径完全不碰 `data-artists`**,
于是被删的人还留在基础名单里, 重建后照旧以「艺人」身份出现。

修法: 两条路径统一走 `dropIfUncredited()` —— 词条里已经查无此人才摘掉基础
名单。不能无条件删: 一个人既有 artists 又有两条不同职责的词条时, 删其中一条
不该把他整条艺人身份抹掉。
"""

from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _js() -> str:
    return (ROOT / "dddb/public/static/public.js").read_text(encoding="utf-8")


def _block(src: str, name: str) -> str:
    """按花括号配平截出一个函数体（从 ``function name(`` 到收尾 ``}``）."""
    start = src.index("function " + name + "(")
    i = src.index("{", start)
    depth = 0
    for pos in range(i, len(src)):
        if src[pos] == "{":
            depth += 1
        elif src[pos] == "}":
            depth -= 1
            if depth == 0:
                return src[start:pos + 1]
    raise AssertionError("花括号不配平: " + name)


class TestUncreditedHelper(unittest.TestCase):
    """`dropIfUncredited` / `stillCredited` 必须存在且语义正确."""

    def setUp(self) -> None:
        self.src = _js()

    def test_still_credited_walks_rows(self) -> None:
        body = _block(self.src, "stillCredited")
        self.assertIn('card.querySelectorAll(".credit-row")', body)
        self.assertIn("valuesOf(row)", body)
        self.assertIn("return found", body)

    def test_drop_if_uncredited_guards(self) -> None:
        body = _block(self.src, "dropIfUncredited")
        self.assertIn("stillCredited(name)", body,
                      "必须先确认没有别的词条引用他")
        self.assertIn("dropFromBase(name)", body)

    def test_chip_delete_uses_guard(self) -> None:
        body = _block(self.src, "setupCreditPeople")
        self.assertIn("dropIfUncredited(gone)", body,
                      "点 × 删单个人也要走守卫")
        self.assertNotIn("\n      if (gone) { dropFromBase(gone); }", body,
                         "不能无条件从基础名单删人")


class TestRowDeleteDropsPeople(unittest.TestCase):
    """删整行（✕）也必须把这一行的人从基础名单里处理掉."""

    def setUp(self) -> None:
        self.src = _js()
        self.body = _block(self.src, "setupCreditPeople")

    def test_row_delete_collects_people(self) -> None:
        self.assertIn('t.closest("[data-pair-del]")', self.body)
        self.assertIn('t.closest(".credit-row")', self.body)
        self.assertIn("valuesOf(delRow)", self.body,
                      "行被移除前要先把人读出来")

    def test_row_delete_defers_judgement(self) -> None:
        # 行是 setupPairRows 删的, 「还有没有别的词条」必须等行真的没了
        self.assertIn("window.setTimeout(function () {", self.body)
        self.assertIn("dropped.forEach(dropIfUncredited)", self.body)

    def test_summary_still_rebuilt(self) -> None:
        self.assertIn("window.setTimeout(rebuildSummary, 60)", self.body)


class TestSummarySourceOfTruth(unittest.TestCase):
    """汇总只从 `data-artists` + 现存词条重建, artists 隐藏域只写 base."""

    def setUp(self) -> None:
        self.body = _block(_js(), "rebuildSummary")

    def test_base_comes_from_attribute(self) -> None:
        self.assertIn('splitPeopleText(host.getAttribute("data-artists"))',
                      self.body)

    def test_hidden_gets_base_only(self) -> None:
        self.assertIn("artistsHidden.value = base.join", self.body)
        self.assertNotIn("artistsHidden.value = order.join", self.body)


if __name__ == "__main__":
    unittest.main()
