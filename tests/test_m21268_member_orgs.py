"""用户 m21268: 手填「组织 / 归属关系」、三卡合一、搜索能搜到艺人 / 社团."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from dddb.public import data as data_mod  # noqa: F401
from dddb.public import templates as T

ROOT = Path(__file__).resolve().parent.parent


def _ctx():
    return T.SiteContext(lang="zh", csrf_token="tk", is_editor=True)


def _url_for(**params) -> str:
    """假的 url_for: 把非空参数拼成查询串(测试里只要不炸就行)."""
    pairs = ["{}={}".format(k, v) for k, v in sorted(params.items())
             if v not in (None, "")]
    return "/albums" + ("?" + "&".join(pairs) if pairs else "")


def _artist_view(**extra):
    view = {
        "name": "MK",
        "aliases": ["EMU", "MK (JPN)"],
        "alias_links": {"EMU": "/artist/emu"},
        "occupations": ["作曲", "编曲"],
        "occupations_text": "作曲、编曲",
        "nationality": "JP",
        "orgs": [
            {"name": "Fenmie Music", "href": "/circle/Fenmie%20Music", "owner": True},
            {"name": "Wavforme", "href": "", "owner": False},
        ],
    }
    view.update(extra)
    return view


class TestMemberOrgsEditable(unittest.TestCase):
    """用户 m21268: 「组织 / 归属关系」允许手填, 但不会因此建条目。"""

    def test_field_is_in_the_row_editor(self) -> None:
        self.assertIn("member_orgs", [name for name, _, _ in T.MEMBER_ROW_FIELDS])
        html = T.member_rows_editor([{"roles": "作曲", "orgs": "Wavforme"}])
        self.assertIn('name="member_orgs"', html)
        self.assertIn('value="Wavforme"', html)

    def test_split_tolerates_many_separators(self) -> None:
        for text in ("A / B", "A、B", "A，B", "A；B", "A|B"):
            self.assertEqual(["A", "B"], T._org_split(text), text)

    def test_typed_orgs_link_only_when_circle_exists(self) -> None:
        html = T.member_table(_artist_view(member_rows=[{
            "roles": "作曲", "name": "MK", "type": "个人", "nature": "同人",
            "orgs": "Fenmie Music / 某公司", "status": "活动中"}]))
        # 对得上社团 → 链接; 对不上 → 纯文本
        self.assertIn('class="org-link" href="/circle/Fenmie%20Music"', html)
        self.assertIn('<span class="org-text">某公司</span>', html)

    def test_blank_orgs_fall_back_to_inferred(self) -> None:
        html = T.member_table(_artist_view(member_rows=[{
            "roles": "作曲", "name": "MK", "type": "个人"}]))
        # 没手填时用自动汇总(参与专辑 / 成员身份)
        self.assertIn("/circle/Fenmie%20Music", html)
        self.assertIn("org-owner", html)

    def test_manual_hint_removed(self) -> None:
        html = T.edit_profile_page(
            _ctx(), kind="artist", name="MK",
            values={"name": "MK", "links": "", "bio": "", "aliases": "",
                    "occupations_text": ""})
        self.assertNotIn("不用手填", html)


class TestCardsMerged(unittest.TestCase):
    """用户 m21268: 成员档案 + 职业 + 别名 合成一张「职责与名义」大卡片."""

    def test_detail_has_one_merged_card(self) -> None:
        html = T.artist_detail_page(_ctx(), artist=_artist_view(), comments=[])
        self.assertIn("职责与名义", html)
        self.assertNotIn("职业与别名", html)
        self.assertNotIn("成员档案", html)
        self.assertEqual(1, html.count("member-table"))
        # 职业 / 别名 / 六列表 都在同一张卡里
        self.assertIn("person-chip is-static", html)
        self.assertIn('class="alias-link"', html)
        self.assertIn("<th>职责</th>", html)

    def test_aliases_are_visible_not_just_internal(self) -> None:
        html = T.artist_detail_page(_ctx(), artist=_artist_view(), comments=[])
        self.assertIn("EMU", html)
        self.assertIn('href="/artist/emu"', html)

    def test_edit_page_has_single_member_card(self) -> None:
        html = T.edit_profile_page(
            _ctx(), kind="artist", name="MK",
            values={"name": "MK", "links": "", "bio": "", "aliases": "",
                    "occupations_text": "作曲"})
        self.assertIn("职责与名义", html)
        self.assertEqual(1, html.count("edit-card-member"))
        self.assertNotIn("edit-card-occupations", html)
        self.assertNotIn("edit-card-alias", html)

    def test_new_page_card_renamed(self) -> None:
        html = T.new_entity_page(_ctx(), "artist", values={})
        self.assertIn("职责与名义", html)
        self.assertNotIn("不用手填", html)

    def test_image_card_stays_left(self) -> None:
        css = (ROOT / "dddb/public/static/public.css").read_text(encoding="utf-8")
        image = re.search(r"\.edit-card-image\s*\{([^}]*)\}", css)
        profile = re.search(r"\.edit-card-profile-main\s*\{([^}]*)\}", css)
        self.assertIsNotNone(image)
        self.assertIsNotNone(profile)
        self.assertIn("grid-column: 1", image.group(1))
        self.assertIn("grid-column: 2", profile.group(1))


class TestSearchFindsEntities(unittest.TestCase):
    """用户 m21268: 搜索不能只出专辑, 艺人 / 社团等也要能搜到."""

    def test_suggestions_include_artists(self) -> None:
        source = (ROOT / "dddb/public/data.py").read_text(encoding="utf-8")
        self.assertIn('out["artists"]', source)
        self.assertIn('"/artist/" + quote_segment', source)

    def test_suggestions_html_renders_artists(self) -> None:
        html = T.suggestions_html({"artists": [
            {"value": "MK", "count": 3, "href": "/artist/MK"}]})
        self.assertIn('href="/artist/MK"', html)
        self.assertIn("艺人", html)

    def test_titles_are_neutral(self) -> None:
        html = T.suggestions_html({"circles": [
            {"value": "某团", "count": 2, "href": "/circle/x"}]}, title="其他匹配")
        self.assertIn("其他匹配", html)
        self.assertNotIn("没有匹配的专辑", html)

    def test_empty_search_still_shows_suggestions(self) -> None:
        html = T.suggestions_html({"artists": [
            {"value": "MK", "count": 0, "href": "/artist/MK"}]})
        self.assertIn("没有匹配的专辑", html)

    def test_albums_page_renders_entity_hits(self) -> None:
        html = T.albums_page(
            _ctx(), items=[], pager={"total": 0, "page": 1, "per": 24, "pages": 1},
            filters={"q": "MK"}, url_for=_url_for,
            filter_html="", entity_hits={"artists": [
                {"value": "MK", "count": 1, "href": "/artist/MK"}]})
        self.assertIn("其他匹配", html)
        self.assertIn('href="/artist/MK"', html)


class TestVersionsBumped(unittest.TestCase):
    def test_assets(self) -> None:
        tpl = (ROOT / "dddb/public/templates.py").read_text(encoding="utf-8")
        css = int(re.search(r"public\.css\?v=(\d+)", tpl).group(1))
        js = int(re.search(r"public\.js\?v=(\d+)", tpl).group(1))
        self.assertGreaterEqual(css, 93)
        self.assertGreaterEqual(js, 79)


if __name__ == "__main__":
    unittest.main()
