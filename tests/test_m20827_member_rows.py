"""用户 m20827: 艺人的成员档案要能增删(一栏一行的行编辑)."""

from __future__ import annotations

import re
import time
import unittest
from pathlib import Path

from dddb.db import Store
from dddb.public import auth, data as data_mod, site as site_mod, templates as T
from dddb.public.users import UserStore
from tests import _tmp

ROOT = Path(__file__).resolve().parent.parent


def _ctx():
    return T.SiteContext(lang="zh", csrf_token="tk", is_editor=True)


class TestMemberRowEditor(unittest.TestCase):
    def test_new_page_has_row_editor(self) -> None:
        html = T.new_entity_page(_ctx(), "artist")
        self.assertIn('data-pair-add="member"', html)
        self.assertIn('data-pair-row="member"', html)
        self.assertIn('data-pair-del="member"', html)

    def test_five_columns_render(self) -> None:
        html = T.member_rows_editor([{"roles": "作曲", "name": "甲",
                                      "type": "组合成员", "nature": "同人",
                                      "status": "活动中"}])
        for field in ("member_roles", "member_name", "member_type",
                      "member_nature", "member_status"):
            self.assertIn('name="{}"'.format(field), html, field)

    def test_accepts_storage_keys(self) -> None:
        html = T.member_rows_editor([{"roles": "编曲", "type": "个人"}])
        self.assertIn('name="member_roles" value="编曲"', html)
        self.assertIn('name="member_type" value="个人"', html)

    def test_edit_page_renders_each_row(self) -> None:
        html = T.edit_profile_page(
            _ctx(), kind="artist", name="MK",
            values={"name": "MK", "links": "", "bio": "", "aliases": "",
                    "occupations_text": "",
                    "member_rows": [{"roles": "作曲", "name": "甲",
                                     "type": "组合成员", "nature": "同人",
                                     "status": "仍在使用"},
                                    {"roles": "编曲", "name": "乙",
                                     "type": "个人", "nature": "独立",
                                     "status": "休止"}]})
        self.assertEqual(2, html.count('data-pair-row="member"'))
        self.assertIn('name="member_name" value="乙"', html)
        self.assertIn('name="member_status" value="休止"', html)

    def test_legacy_scalars_still_show(self) -> None:
        html = T.edit_profile_page(
            _ctx(), kind="artist", name="MK",
            values={"name": "MK", "links": "", "bio": "", "aliases": "",
                    "occupations_text": "", "member_type": "组合成员",
                    "nature": "同人", "status": "仍在使用"})
        self.assertIn('name="member_type" value="组合成员"', html)
        self.assertIn('name="member_nature" value="同人"', html)
        self.assertIn('name="member_status" value="仍在使用"', html)


class TestMemberTableRows(unittest.TestCase):
    def test_multiple_rows(self) -> None:
        html = T.member_table({"name": "MK", "member_rows": [
            {"roles": "作曲", "name": "甲", "type": "组合成员",
             "nature": "同人", "status": "活动中"},
            {"roles": "编曲", "name": "乙", "type": "个人",
             "nature": "独立", "status": "退出"},
        ]})
        self.assertEqual(3, html.count("<tr>"))
        self.assertIn(">甲<", html)
        self.assertIn(">乙<", html)
        self.assertIn("is-stopped", html)

    def test_empty_rows_drop_the_table(self) -> None:
        html = T.member_table({"name": "MK", "member_rows": []})
        self.assertEqual("", html)

    def test_blank_row_name_falls_back_to_artist(self) -> None:
        html = T.member_table({"name": "MK", "member_rows": [
            {"roles": "作曲", "name": "", "type": "个人"}]})
        self.assertIn(">MK<", html)


class _Case(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = _tmp.temp_path("m20827-")
        self.db = self.tmp / "dddb.sqlite3"
        users = self.tmp / "users.sqlite3"
        saves = self.tmp / "sessions.sqlite3"
        self.covers = self.tmp / "covers"
        self.covers.mkdir(parents=True, exist_ok=True)
        Store(self.db).close()
        UserStore(users).create_user("ed1", "pw-123456", role="editor")
        self.uid = (UserStore(users).get("ed1") or {})["id"]
        self.site = site_mod.build_site(None, root=self.tmp, db_path=self.db,
                                        users_db=users, sessions_db=saves,
                                        covers_dir=self.covers)
        state = auth.AuthState(session=auth.Session(
            sid="s1", user_id=self.uid, username="ed1", role="editor",
            expires_at=time.time() + 3600))
        self.site.sessions.state = lambda cookies: state
        self.site.same_origin = lambda *a, **k: (True, "")
        self.site.sessions.signer.check = lambda b, g: True

    def tearDown(self) -> None:
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _post(self, path: str, fields):
        from urllib.parse import urlencode
        body = urlencode(fields, doseq=True).encode()
        return self.site.handle("POST", path, headers={
            "content-type": "application/x-www-form-urlencoded",
            "origin": "http://x", "host": "x", "referer": "http://x/"}, body=body)


class TestMemberRowsRoundTrip(_Case):
    def test_create_with_two_rows(self) -> None:
        resp = self._post("/new/artist", [
            ("csrf_token", "tk"), ("name", "甲"),
            ("member_roles", "作曲"), ("member_name", ""),
            ("member_type", "组合成员"), ("member_nature", "同人"),
            ("member_status", "活动中"),
            ("member_roles", "编曲"), ("member_name", "乙"),
            ("member_type", "个人"), ("member_nature", "常用"),
            ("member_status", "休止"),
        ])
        self.assertEqual(303, resp.status)
        rows = (Store(self.db).get_artist("甲") or {}).get("member_rows") or []
        self.assertEqual(2, len(rows))
        self.assertEqual("编曲", rows[1]["roles"])
        self.assertEqual("休止", rows[1]["status"])

    def test_edit_replaces_rows(self) -> None:
        self._post("/new/artist", [("csrf_token", "tk"), ("name", "甲"),
                                   ("member_roles", "作曲")])
        resp = self._post("/artist/%E7%94%B2/edit", [
            ("csrf_token", "tk"), ("name", "甲"),
            ("member_roles", "混音"), ("member_name", "丙"),
            ("member_type", "个人"), ("member_nature", "独立"),
            ("member_status", "退出"),
        ])
        self.assertEqual(303, resp.status)
        rows = (Store(self.db).get_artist("甲") or {}).get("member_rows") or []
        self.assertEqual(1, len(rows))
        self.assertEqual("混音", rows[0]["roles"])
        self.assertEqual("丙", rows[0]["name"])

    def test_deleting_all_rows_stores_empty(self) -> None:
        self._post("/new/artist", [("csrf_token", "tk"), ("name", "甲"),
                                   ("member_roles", "作曲")])
        self._post("/artist/%E7%94%B2/edit",
                   [("csrf_token", "tk"), ("name", "甲")])
        rows = (Store(self.db).get_artist("甲") or {}).get("member_rows")
        self.assertEqual([], rows)

    def test_detail_exposes_rows(self) -> None:
        self._post("/new/artist", [("csrf_token", "tk"), ("name", "甲"),
                                   ("member_roles", "作曲"),
                                   ("member_type", "组合成员")])
        store = Store(self.db)
        try:
            detail = data_mod.PublicData(store, covers_dir=self.covers).artist_detail("甲")
        finally:
            store.close()
        rows = detail.get("member_rows") or []
        self.assertEqual(1, len(rows))
        self.assertEqual("组合成员", rows[0]["type"])


class TestAssets(unittest.TestCase):
    def test_css_has_member_row_grid(self) -> None:
        css = (ROOT / "dddb" / "public" / "static" / "public.css").read_text(encoding="utf-8")
        self.assertIn(".pair-row.member-row", css)

    def test_js_knows_member_rows(self) -> None:
        js = (ROOT / "dddb" / "public" / "static" / "public.js").read_text(encoding="utf-8")
        self.assertIn("member_type", js)
        self.assertIn("dl-member-type", js)
        self.assertIn('"staff", "member"', js)

    def test_versions_bumped(self) -> None:
        tpl = (ROOT / "dddb" / "public" / "templates.py").read_text(encoding="utf-8")
        for name, least in (("public.css", 91), ("public.js", 78)):
            found = re.search(name + r"\?v=(\d+)", tpl)
            self.assertIsNotNone(found, name)
            self.assertGreaterEqual(int(found.group(1)), least, name)
