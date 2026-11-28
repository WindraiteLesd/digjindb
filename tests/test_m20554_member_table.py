"""用户 m20554 / m20566: 成员档案表、职业别名聚合、多社团不关注、系列删除."""

from __future__ import annotations

import re
import time
import unittest
from pathlib import Path

from dddb import models
from dddb.db import Store
from dddb.public import auth, data as data_mod, site as site_mod, templates as T
from dddb.public.users import UserStore
from tests import _tmp

ROOT = Path(__file__).resolve().parent.parent


def _ctx():
    return T.SiteContext(lang="zh", csrf_token="tk", is_editor=True,
                         is_superuser=True)


def _artist_view(**extra):
    view = {
        "name": "MK",
        "nationality": "JP",
        "occupations": ["作曲", "编曲"],
        "aliases": ["DJ KIYOSHI VS REIKO"],
        "alias_links": {"DJ KIYOSHI VS REIKO": "/artist/dj"},
        "member_type": "组合成员",
        "nature": "同人",
        "status": "仍在使用",
        "orgs": [
            {"name": "Fenmie Music", "href": "/circle/Fenmie%20Music",
             "owner": True},
            {"name": "Wavforme", "href": "", "owner": False},
        ],
        "albums": [],
        "circles": ["Fenmie Music"],
        "relations": [],
        "album_count": 0,
    }
    view.update(extra)
    return view


class TestMemberStatusColor(unittest.TestCase):
    """用户 m20554: 绿=活动中, 红=休止/暂停/退出/注销/不再使用, 其余灰."""

    def test_active_words_are_green(self) -> None:
        for value in ("活动中", "仍在使用", "活跃", "在籍"):
            self.assertEqual("is-active", T.member_status_class(value), value)

    def test_stopped_words_are_red(self) -> None:
        for value in ("休止", "暂停", "退出", "注销", "不再使用", "解散"):
            self.assertEqual("is-stopped", T.member_status_class(value), value)

    def test_other_and_empty_are_grey(self) -> None:
        for value in ("", "不知道", "随便写的"):
            self.assertEqual("is-unknown", T.member_status_class(value), value)


class TestMemberTypeChoices(unittest.TestCase):
    def test_type_has_combo_member(self) -> None:
        # 用户 m20566: 「类型」除了「个人」还要有「组合成员」
        self.assertIn("组合成员", T.MEMBER_TYPE_CHOICES)
        self.assertIn("个人", T.MEMBER_TYPE_CHOICES)

    def test_status_choices_cover_both_colors(self) -> None:
        colors = {T.member_status_class(v) for v in T.MEMBER_STATUS_CHOICES}
        self.assertIn("is-active", colors)
        self.assertIn("is-stopped", colors)


class TestMemberTableRender(unittest.TestCase):
    def test_headers_are_the_six_columns(self) -> None:
        html = T.member_table(_artist_view())
        for head in ("职责", "名义", "类型", "性质", "组织 / 归属关系", "活动状态"):
            self.assertIn(">{}<".format(head), html, head)

    def test_values_render(self) -> None:
        html = T.member_table(_artist_view())
        self.assertIn("作曲", html)
        self.assertIn(">组合成员<", html)
        self.assertIn(">同人<", html)
        self.assertIn("仍在使用", html)
        self.assertIn("member-status is-active", html)

    def test_owner_marked_and_circle_linked(self) -> None:
        html = T.member_table(_artist_view())
        self.assertIn("org-owner", html)
        self.assertIn("*拥有者", html)
        self.assertIn('class="org-link"', html)
        self.assertIn("/circle/Fenmie%20Music", html)
        # 对不上社团的用纯文本
        self.assertIn('class="org-text"', html)

    def test_defaults_when_empty(self) -> None:
        html = T.member_table({"name": "无名"})
        self.assertIn(">个人<", html)
        self.assertIn("is-unknown", html)
        self.assertIn("未知", html)


class TestAggregateCard(unittest.TestCase):
    def test_occupations_and_alias_are_on_one_card(self) -> None:
        html = T._aggregate_card(_artist_view())
        self.assertIn("职责与名义", html)
        self.assertIn("person-chip is-static", html)
        self.assertIn('class="alias-link"', html)
        self.assertEqual(1, html.count("<dt>职业</dt>"))

    def test_artist_page_has_both_cards_and_no_name_en_ja(self) -> None:
        html = T.artist_detail_page(_ctx(), artist=_artist_view(), comments=[])
        # 用户 m21268: 成员档案并进「职责与名义」大卡片, 三样只占一张卡。
        self.assertIn("member-table", html)
        self.assertIn("职责与名义", html)
        self.assertEqual(1, html.count("member-table"),
                         "职责与名义 只应有一处表格(三卡已合并)")
        # 用户 m20554: 艺人取消 (英) / (日) 两个条目
        self.assertNotIn("艺名(英)", html)
        self.assertNotIn("艺名(日)", html)


class TestEditFormMemberFields(unittest.TestCase):
    """用户 m20827: 成员档案从「三个平铺输入框」改成「一栏一行的行编辑」。"""

    def _html(self) -> str:
        return T.edit_profile_page(
            _ctx(), kind="artist", name="MK",
            values={"name": "MK", "member_type": "组合成员",
                    "nature": "同人", "status": "仍在使用",
                    "links": "", "bio": "", "aliases": "",
                    "occupations_text": "作曲"})

    def test_member_row_fields_present(self) -> None:
        html = self._html()
        for field in ("member_roles", "member_name", "member_type",
                      "member_nature", "member_status"):
            self.assertIn('name="{}"'.format(field), html, field)

    def test_rows_can_be_added_and_removed(self) -> None:
        html = self._html()
        self.assertIn('data-pair-add="member"', html)
        self.assertIn('data-pair-del="member"', html)
        self.assertIn('data-pair-row="member"', html)

    def test_type_and_status_have_datalists(self) -> None:
        html = self._html()
        self.assertIn('<datalist id="dl-member-type">', html)
        self.assertIn('<datalist id="dl-member-status">', html)
        self.assertIn('<option value="组合成员">', html)

    def test_values_are_written_back(self) -> None:
        html = self._html()
        self.assertIn('name="member_type" value="组合成员"', html)
        self.assertIn('name="member_status" value="仍在使用"', html)

    def test_no_name_en_ja_inputs(self) -> None:
        html = self._html()
        self.assertNotIn('name="name_en"', html)
        self.assertNotIn('name="name_ja"', html)


class TestSeriesDelete(unittest.TestCase):
    def test_route_parses_delete(self) -> None:
        hit = site_mod.parse_route("/event-series/C%E7%B3%BB%E5%88%97/delete")
        self.assertIsNotNone(hit)
        self.assertEqual("event_series_delete", hit.get("name"))

    def test_template_has_danger_zone(self) -> None:
        src = (ROOT / "dddb" / "public" / "templates.py").read_text(encoding="utf-8")
        self.assertIn("danger-zone", src)
        self.assertIn("/event-series/{0}/delete", src)

    def test_site_has_handler(self) -> None:
        src = (ROOT / "dddb" / "public" / "site.py").read_text(encoding="utf-8")
        self.assertIn("def _do_series_delete", src)
        self.assertIn("delete_series(", src)


class TestMultiCircleNoFollow(unittest.TestCase):
    def _detail(self, circles):
        # 视图里 ``circles`` 是 [{"name", "href"}]; 两个以上时关注按钮要消失。
        album = {"key": "k1", "title": "T",
                 "circles": [{"name": c, "href": "/circle/" + c} for c in circles],
                 "circle": circles[0] if circles else "", "tracks": [],
                 "credits": [], "urls": [], "photos": [], "discs": {},
                 "title_original": "", "release_date": "2026-01-01"}
        ctx = T.SiteContext(lang="zh", csrf_token="tk", is_editor=False,
                            is_superuser=False, user={"name": "u"})
        return T.album_detail_page(ctx, album=album, comments=[])

    def test_single_circle_keeps_follow(self) -> None:
        self.assertIn("circle-follow", self._detail(["某社团"]))

    def test_two_circles_drop_follow(self) -> None:
        self.assertNotIn("circle-follow", self._detail(["社团A", "社团B"]))


class TestArtistOrgsFromStore(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = _tmp.temp_path("m20554-")
        self.db = self.tmp / "dddb.sqlite3"
        store = Store(self.db)
        try:
            store.upsert_circle(models.Circle.from_dict({
                "name": "Fenmie Music", "activity_type": "both",
                "staff": [{"role": "owner", "name": "MK"}]}))
        finally:
            store.close()

    def tearDown(self) -> None:
        import shutil
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_owner_flag_and_href(self) -> None:
        store = Store(self.db)
        try:
            pd = data_mod.PublicData(store, covers_dir=self.tmp / "covers")
            orgs = pd._artist_orgs("MK", ["Fenmie Music", "Wavforme"])
        finally:
            store.close()
        by_name = {o["name"]: o for o in orgs}
        self.assertTrue(by_name["Fenmie Music"]["owner"])
        self.assertTrue(by_name["Fenmie Music"]["href"].startswith("/circle/"))
        # 不存在的社团: 纯文本, 没有链接
        self.assertFalse(by_name["Wavforme"]["owner"])
        self.assertEqual("", by_name["Wavforme"]["href"])


class TestVersionsBumped(unittest.TestCase):
    def test_css_version(self) -> None:
        html = T.page_shell(_ctx(), "T", "<p>x</p>") if hasattr(T, "page_shell") else ""
        tpl = (ROOT / "dddb" / "public" / "templates.py").read_text(encoding="utf-8")
        found = re.search(r"public\.css\?v=(\d+)", tpl)
        self.assertIsNotNone(found)
        self.assertGreaterEqual(int(found.group(1)), 90)


if __name__ == "__main__":
    unittest.main()
