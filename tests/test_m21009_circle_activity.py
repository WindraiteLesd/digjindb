"""用户 m21009: 社团的「活动类型」改复选 + 新增「活动状态」+ 编辑页版式.

三件事:
1. 活动类型不再是「东方 / 原创 / 两者」单选 —— ``both`` 表达不了「同时还是
   商业社团」。现在是四个勾选框(独立原创同人 / 东方同人 / 商业 / 其它),
   「其它」后面跟一个自由文本框。
2. 新增 ``state``(活动中 / 暂停 / 解散 / 未知)。
3. 社团编辑/新建页: 左边 LOGO、右边基本信息(社团名与活动合并), 下面简介 /
   成员 / 链接三张长卡片。
"""

from __future__ import annotations

import re
import shutil
import time
import urllib.parse
import unittest
from pathlib import Path

from dddb import models
from dddb.db import Store
from dddb.public import auth, templates as T
from dddb.public.site import PublicSite
from dddb.public.users import UserStore
from tests import _tmp

ROOT = Path(__file__).resolve().parent.parent


def _ctx() -> T.SiteContext:
    return T.SiteContext(lang="zh", csrf_token="tk", is_editor=True,
                         is_superuser=True)


class TestActivityModel(unittest.TestCase):
    def test_choices_have_no_both(self) -> None:
        self.assertNotIn("both", models.CIRCLE_ACTIVITY_KEYS)
        self.assertEqual(("original", "touhou", "commercial", "other"),
                         models.CIRCLE_ACTIVITY_KEYS)

    def test_both_expands_to_two_keys(self) -> None:
        self.assertEqual("original、touhou",
                         models.normalize_activity_type("both"))
        self.assertEqual("original、touhou",
                         models.normalize_activity_type("两者"))

    def test_multi_value_from_list(self) -> None:
        # 顺序按 CIRCLE_ACTIVITY_KEYS(与用户勾选顺序无关), 这样同一组选项
        # 无论怎么勾都存成一样, 便于比较/去重。
        self.assertEqual("touhou、commercial",
                         models.normalize_activity_type(["touhou", "commercial"]))
        self.assertEqual("touhou、commercial",
                         models.normalize_activity_type(["commercial", "touhou"]))

    def test_key_order_is_stable(self) -> None:
        self.assertEqual("original、touhou、commercial、other",
                         models.normalize_activity_type(
                             ["other", "commercial", "touhou", "original"]))

    def test_free_text_goes_last(self) -> None:
        self.assertEqual("touhou、舰娘",
                         models.normalize_activity_type(["舰娘", "touhou"]))

    def test_label_joins_with_slash(self) -> None:
        self.assertEqual("独立原创同人 / 东方同人",
                         models.activity_label("both"))
        self.assertEqual("", models.activity_label(""))

    def test_circle_state(self) -> None:
        self.assertEqual("活动中", models.normalize_circle_state("活跃"))
        self.assertEqual("暂停", models.normalize_circle_state("休止"))
        self.assertEqual("解散", models.normalize_circle_state("注销"))
        self.assertEqual("未知", models.normalize_circle_state(""))
        # 认不出来的原样保留(与活动类型同一条原则: 存原文好过整次保存失败),
        # 界面上它会长成一个额外的下拉项并选中。
        self.assertEqual("瞎写", models.normalize_circle_state("瞎写"))

    def test_circle_round_trip_keeps_state(self) -> None:
        circle = models.Circle.from_dict({
            "name": "X", "activity_type": "东方、商业", "state": "解散"})
        self.assertEqual("touhou、commercial", circle.activity_type)
        self.assertEqual("解散", circle.state)
        self.assertEqual("解散", circle.to_dict()["state"])


class TestActivityPicker(unittest.TestCase):
    def _keys(self, html: str) -> list[str]:
        return re.findall(
            r'<input type="checkbox" name="activity_choice" value="([^"]*)"',
            html)

    def test_four_boxes(self) -> None:
        self.assertEqual(["original", "touhou", "commercial", "other"],
                         self._keys(T.activity_picker()))

    def test_checked_from_value(self) -> None:
        html = T.activity_picker("touhou、other、舰娘")
        self.assertIn('value="touhou" checked', html)
        self.assertIn('value="other" checked', html)
        self.assertNotIn('value="original" checked', html)
        self.assertIn('name="activity_other" value="舰娘"', html)

    def test_split_activity(self) -> None:
        self.assertEqual((["other"], "舰娘"),
                         T.split_activity("other、舰娘"))
        self.assertEqual(([], ""), T.split_activity(""))

    def test_state_select(self) -> None:
        html = T.state_select("暂停")
        self.assertIn('<select name="state">', html)
        for text in ("活动中", "暂停", "解散", "未知"):
            self.assertIn('<option value="{}"'.format(text), html)
        self.assertIn('<option value="暂停" selected>', html)

    def test_state_select_keeps_unknown_legacy(self) -> None:
        """认不出来的老自由文本也要出现在下拉里并选中, 免得一保存被改掉."""
        html = T.state_select("休止")
        self.assertIn('<option value="休止" selected>', html)


class TestCirclePages(unittest.TestCase):
    def test_edit_page_layout(self) -> None:
        html = T.edit_profile_page(_ctx(), "circle", "X",
                                   values={"name": "X",
                                           "activity_type": "touhou",
                                           "state": "暂停"})
        self.assertIn('class="edit-cards is-profile"', html)
        # 左 LOGO / 右基本信息 —— CSS 里两个 class 都在, 顺序由样式决定
        self.assertIn("edit-card-image", html)
        self.assertIn("edit-card-profile-main", html)
        self.assertIn("<h3>基本信息</h3>", html)
        for title in ("徽标", "简介", "成员", "相关链接"):
            self.assertIn("<h3>{}</h3>".format(title), html)
        self.assertNotIn("<h3>基本资料</h3>", html)

    def test_new_page_layout(self) -> None:
        html = T.new_entity_page(_ctx(), "circle")
        self.assertIn('class="edit-cards is-profile"', html)
        self.assertIn("edit-card-image", html)
        self.assertIn("edit-card-profile-main", html)
        for cls in ("edit-card-bio", "edit-card-staff", "edit-card-links"):
            self.assertIn(cls, html)
        self.assertIn('name="activity_choice"', html)
        self.assertIn('<select name="state">', html)

    def test_css_puts_image_left(self) -> None:
        css = (ROOT / "dddb/public/static/public.css").read_text(encoding="utf-8")
        image = re.search(r"\.edit-card-image\s*\{([^}]*)\}", css)
        main = re.search(r"\.edit-card-profile-main\s*\{([^}]*)\}", css)
        self.assertIsNotNone(image)
        self.assertIsNotNone(main)
        self.assertIn("grid-column: 1", image.group(1))
        self.assertIn("grid-column: 2", main.group(1))

    def test_css_has_checkbox_rules(self) -> None:
        css = (ROOT / "dddb/public/static/public.css").read_text(encoding="utf-8")
        for needle in (".activity-field .check-row", ".check-opt",
                       'input[type="checkbox"]'):
            self.assertIn(needle, css)


class _SiteCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = _tmp.temp_path("m21009-")
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.db_path = self.tmp / "dddb.sqlite3"
        users = self.tmp / "users.sqlite3"
        Store(self.db_path).close()
        UserStore(users).create_user("ed1", "pw-123456", role="editor")
        self.uid = (UserStore(users).get("ed1") or {})["id"]
        self.site = PublicSite.__new__(PublicSite)
        from dddb.public import site as site_mod
        self.site = site_mod.build_site(
            None, root=self.tmp, db_path=self.db_path, users_db=users,
            sessions_db=self.tmp / "sessions.sqlite3",
            covers_dir=self.tmp / "covers")
        state = auth.AuthState(session=auth.Session(
            sid="s1", user_id=self.uid, username="ed1", role="editor",
            expires_at=time.time() + 3600))
        self.site.sessions.state = lambda cookies: state
        self.site.same_origin = lambda *a, **k: (True, "")
        self.site.sessions.signer.check = lambda b, g: True

    def post(self, path: str, fields: dict[str, object]):
        pairs = [("csrf_token", "tk"), *fields.items()]
        body = urllib.parse.urlencode(pairs, doseq=True).encode()
        return self.site.handle(
            "POST", path, body=body,
            headers={"content-type": "application/x-www-form-urlencoded",
                     "origin": "http://x", "host": "x", "referer": "http://x/"})


class TestCircleSave(_SiteCase):
    def test_checkbox_saves_two_keys_and_state(self) -> None:
        resp = self.post("/new/circle", {
            "name": "复选社团", "activity_choice": ["touhou", "commercial"],
            "activity_other": "", "state": "活动中"})
        self.assertEqual(303, resp.status)
        store = Store(self.db_path)
        try:
            circle = store.get_circle("复选社团")
        finally:
            store.close()
        self.assertEqual("touhou、commercial", circle.activity_type)
        self.assertEqual("活动中", circle.state)

    def test_other_text_saved(self) -> None:
        self.post("/new/circle", {
            "name": "其它社团", "activity_choice": ["other"],
            "activity_other": "舰娘", "state": "未知"})
        store = Store(self.db_path)
        try:
            circle = store.get_circle("其它社团")
        finally:
            store.close()
        self.assertEqual("other、舰娘", circle.activity_type)
        self.assertEqual("其它 / 舰娘", circle.activity_label)

    def test_edit_keeps_description_and_switches_type(self) -> None:
        self.post("/new/circle", {
            "name": "编辑社团", "activity_choice": ["original"],
            "state": "活动中", "description": "老简介",
            "staff_role": "owner", "staff_name": "甲",
            "url_key": "官网", "url_value": "https://x.example/"})
        resp = self.post("/circle/编辑社团/edit", {
            "name": "编辑社团", "activity_choice": ["commercial"],
            "activity_other": "", "state": "解散", "description": "老简介"})
        self.assertEqual(303, resp.status)
        store = Store(self.db_path)
        try:
            circle = store.get_circle("编辑社团")
        finally:
            store.close()
        self.assertEqual("commercial", circle.activity_type)
        self.assertEqual("解散", circle.state)
        self.assertEqual("老简介", circle.description)
        self.assertEqual([("owner", "甲")],
                         [(p.role, p.name) for p in circle.staff])

    def test_detail_shows_label_and_state(self) -> None:
        self.post("/new/circle", {
            "name": "详情社团", "activity_choice": ["touhou"], "state": "暂停"})
        resp = self.site.handle(
            "GET", "/circle/" + urllib.parse.quote("详情社团"),
            headers={"host": "x"}, body=b"")
        self.assertEqual(200, resp.status)
        html = resp.body.decode("utf-8")
        self.assertIn("东方同人", html)
        self.assertIn("暂停", html)


class TestVersionsBumped(unittest.TestCase):
    def test_css_version(self) -> None:
        src = (ROOT / "dddb/public/templates.py").read_text(encoding="utf-8")
        match = re.search(r"public\.css\?v=(\d+)", src)
        self.assertIsNotNone(match)
        self.assertGreaterEqual(int(match.group(1)), 92)


if __name__ == "__main__":
    unittest.main()
