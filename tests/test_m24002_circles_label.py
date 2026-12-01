"""编辑页「社团 / 出品方」控件不能把 dict 拼成字符串.

用户 m24002 截图: 编辑页那两个 chip 下面那个输入框, 内容是一整串
``{'name': "BlackY's BEATFLOOR", 'href': '/circle/BlackY%27s%20BEATFLOOR'}``。

根因在 ``edit_values_from_album()``: 视图里的 ``circles`` 是
``[{"name","href"}]``, 而那里写成 ``"\\n".join(str(one) for one in ...)`` ——
``str()`` 一个 dict 得到的就是它的 repr。老调用方给的是 ``list[str]``,
所以两种形状都得认, 由 ``_circle_text()`` 归一。
"""

from __future__ import annotations

import pathlib
import unittest

from dddb.public.templates import edit_values_from_album

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = (ROOT / "dddb" / "public" / "templates.py").read_text(encoding="utf-8")

BASE = {
    "title": "X", "title_alt": "", "romaji": "",
    "circle": "BlackY's BEATFLOOR",
    "artists": [], "credits": [], "urls": [], "tracks": [],
    "tags": [], "genres": [],
}


def _album(**over) -> dict:
    data = dict(BASE)
    data.update(over)
    return data


class TestCircleText(unittest.TestCase):
    """``_circle_text()`` 把两种形状都归一成名字."""

    def test_helper_exists(self) -> None:
        self.assertIn("def _circle_text(", SRC)

    def test_dict_item_gives_name(self) -> None:
        from dddb.public.templates import _circle_text
        self.assertEqual("甲", _circle_text({"name": "甲", "href": "/circle/%E7%94%B2"}))

    def test_str_item_passes_through(self) -> None:
        from dddb.public.templates import _circle_text
        self.assertEqual("乙", _circle_text("乙"))

    def test_blank_and_none(self) -> None:
        from dddb.public.templates import _circle_text
        self.assertEqual("", _circle_text(None))
        self.assertEqual("", _circle_text({"href": "/x"}))
        self.assertEqual("", _circle_text("   "))


class TestEditValuesCircleField(unittest.TestCase):
    """编辑页回填值必须是纯名字, 一行一个."""

    def test_dict_view_renders_names(self) -> None:
        got = edit_values_from_album(_album(circles=[
            {"name": "BlackY's BEATFLOOR", "href": "/circle/a"},
            {"name": "Luminaria", "href": "/circle/Luminaria"},
        ]))["circle"]
        self.assertEqual("BlackY's BEATFLOOR\nLuminaria", got)

    def test_dict_view_has_no_repr_noise(self) -> None:
        """用户看到的必须是名字, 不是 ``{'name': ..., 'href': ...}``."""
        got = edit_values_from_album(_album(circles=[
            {"name": "甲", "href": "/circle/a"},
        ]))["circle"]
        for noise in ("{'name'", '"href"', "href=", "'href'"):
            self.assertNotIn(noise, got, got)

    def test_str_list_still_works(self) -> None:
        """老调用方给 list[str], 不能因为这次修复就坏掉."""
        got = edit_values_from_album(_album(circles=["A", "B"]))["circle"]
        self.assertEqual("A\nB", got)

    def test_empty_circles_falls_back_to_circle(self) -> None:
        got = edit_values_from_album(_album(circles=[]))["circle"]
        self.assertEqual("BlackY's BEATFLOOR", got)

    def test_missing_name_is_skipped(self) -> None:
        got = edit_values_from_album(_album(circles=[
            {"href": "/x"}, {"name": "OK", "href": "/ok"},
        ]))["circle"]
        self.assertEqual("OK", got)

    def test_round_trips_through_parse(self) -> None:
        """回填值再交给 parse_album_form 拆出来的名单要一致."""
        from dddb.public.site import parse_album_form
        values = {"title": ["X"], "circle": ["BlackY's BEATFLOOR\nLuminaria"]}
        patch, errors = parse_album_form(values, {"title": "X"})
        self.assertEqual({}, errors)
        self.assertEqual(["BlackY's BEATFLOOR", "Luminaria"], patch["circles"])
        self.assertEqual("BlackY's BEATFLOOR", patch["circle"])


class TestNoBareStrJoin(unittest.TestCase):
    def test_old_shape_is_gone(self) -> None:
        old = ('"circle": "\\n".join(\n'
               '          str(one) for one in (_attr(album, "circles", default=[]) or [])')
        self.assertNotIn(old, SRC, "circles 又变回裸 str() 拼接了")

    def test_uses_helper(self) -> None:
        self.assertIn('_circle_text(one) for one in (_attr(album, "circles"', SRC)


if __name__ == "__main__":
    unittest.main()
