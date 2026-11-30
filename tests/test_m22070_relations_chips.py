"""m22070: 人际关系改「类制作人员」的行内 chip 编辑 + 彻底去掉自动关联."""

from __future__ import annotations

import inspect
import re
import shutil
import time
import unittest
import urllib.parse
from pathlib import Path

from dddb import models
from dddb.db import Store
from dddb.public import auth
from dddb.public import data as data_mod
from dddb.public import site as site_mod
from dddb.public import templates as T
from dddb.public.users import UserStore
from tests import _tmp

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "dddb/public/static/public.css").read_text(encoding="utf-8")
JS = (ROOT / "dddb/public/static/public.js").read_text(encoding="utf-8")


def _ctx():
    return T.SiteContext(lang="zh", csrf_token="tk", is_editor=True,
                         is_superuser=True)


def _block(src: str, name: str) -> str:
    """截出 ``function name(`` 到下一个顶层 ``}`` 的函数体."""
    start = src.find("function " + name + "(")
    if start < 0:
        return ""
    depth = 0
    for i in range(start, len(src)):
        if src[i] == "{":
            depth += 1
        elif src[i] == "}":
            depth -= 1
            if depth == 0:
                return src[start:i + 1]
    return src[start:]


class TestEditorIsChipBased(unittest.TestCase):
    """编辑页/新建页都是 chip 编辑器, 不再是 textarea."""

    def _edit(self, **extra):
        values = {"name": "MK", "relations": "illi\nhinayuri"}
        values.update(extra)
        return T.edit_profile_page(
            _ctx(), "artist", "MK", values=values,
            relation_choices=["ARForest", "illi"])

    def test_edit_page_has_chip_editor(self) -> None:
        html = self._edit()
        self.assertIn('data-rel-editor="1"', html)
        self.assertIn("credit-people-box", html)
        self.assertIn("credit-person-chip", html)
        self.assertIn("rel-person-input", html)

    def test_edit_page_has_no_relations_textarea(self) -> None:
        html = self._edit()
        self.assertNotIn('<textarea name="relations"', html)

    def test_edit_page_chips_carry_names(self) -> None:
        html = self._edit()
        self.assertIn('data-name="illi"', html)
        self.assertIn('data-name="hinayuri"', html)
        self.assertIn('data-rel-person-del="1"', html)

    def test_hidden_field_uses_newlines(self) -> None:
        """提交值用换行拼 —— 名字里可能有「、」。"""
        html = self._edit()
        m = re.search(r'name="relations" value="([^"]*)"', html)
        self.assertIsNotNone(m)
        self.assertEqual(["illi", "hinayuri"], m.group(1).split("\n"))

    def test_edit_page_carries_candidates(self) -> None:
        html = self._edit()
        self.assertIn('class="person-suggest"', html)
        self.assertIn('data-name="ARForest"', html)

    def test_new_page_has_chip_editor(self) -> None:
        html = T.new_entity_page(_ctx(), "artist", values={},
                                 bind_options={"artist": [
                                     {"name": "illi", "id": 3}]})
        self.assertIn('data-rel-editor="1"', html)
        self.assertIn('rel-person-input', html)
        self.assertIn('data-name="illi"', html)
        self.assertNotIn('<textarea name="relations"', html)

    def test_helper_is_exported(self) -> None:
        self.assertTrue(callable(getattr(T, "relation_chips_editor", None)))

    def test_chip_editor_escapes_names(self) -> None:
        html = T.relation_chips_editor(['<script>alert(1)</script>'])
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_chip_editor_dedupes(self) -> None:
        html = T.relation_chips_editor(["甲", "甲", "乙"])
        # m22489: chip 多了 rel-chip 类, 只数基础类名
        self.assertEqual(2, html.count("credit-person-chip"))


class TestNoAutoRelations(unittest.TestCase):
    """详情页只显示手填的那份; 聚合结果只当候选."""

    def test_detail_only_shows_manual(self) -> None:
        html = T.artist_detail_page(
            _ctx(), artist={"name": "MK", "relations": [],
                            "relations_manual": [], "member_rows": [],
                            "orgs": [], "albums": [], "circles": [],
                            "album_count": 0,
                            "relations_suggested": ["illi"]})
        self.assertNotIn('href="/artist/illi"', html)

    def test_detail_shows_manual_people(self) -> None:
        html = T.artist_detail_page(
            _ctx(), artist={"name": "MK", "relations": ["illi"],
                            "relations_manual": ["illi"], "member_rows": [],
                            "orgs": [], "albums": [], "circles": [],
                            "album_count": 0})
        self.assertIn('href="/artist/illi"', html)

    def test_detail_ignores_suggested(self) -> None:
        """就算视图里带了聚合候选, 详情页也不能把它渲出来."""
        src = inspect.getsource(T.artist_detail_page)
        self.assertNotIn("relations_suggested", src)

    def test_data_layer_reads_overlay_only(self) -> None:
        src = inspect.getsource(data_mod.PublicData.artist_detail)
        self.assertIn('overlay.get("relations")', src)
        self.assertIn('detail["relations_suggested"]', src)
        # 没有手填时 relations 必须是空, 不能再退回聚合
        # m22489: relations 是带标签的 dict 列表, 名字那份单独留 relations_manual
        self.assertIn('detail["relations_manual"] = [one["name"]',
                      src)
        self.assertIn('detail["relations"] = [dict(one)', src)

    def test_artists_all_exposes_co_artists(self) -> None:
        src = inspect.getsource(data_mod.PublicData.artists_all)
        self.assertIn('"co_artists": sorted(e["co"])', src)


class TestFormBackfillAndSave(unittest.TestCase):
    def test_form_backfills_relations(self) -> None:
        src = inspect.getsource(site_mod.PublicSite._entity_form_values)
        # m22489: 回填的是带标签的那一份 (relations_list), 编码成隐藏域文本
        self.assertIn('detail.get("relations_list")', src)
        self.assertIn("relmod.encode(", src)

    def test_edit_page_passes_relation_choices(self) -> None:
        src = inspect.getsource(site_mod.PublicSite._do_entity_edit_page) \
            if hasattr(site_mod.PublicSite, "_do_entity_edit_page") else ""
        whole = inspect.getsource(site_mod.PublicSite)
        self.assertIn("relation_choices=", whole)

    def test_update_still_writes_relations(self) -> None:
        src = inspect.getsource(site_mod.PublicSite._do_entity_update)
        self.assertIn('"relations" in values', src)

    def test_split_names_prefers_newline(self) -> None:
        names = site_mod.PublicSite._split_names("甲\n乙、丙")
        self.assertEqual(["甲", "乙、丙"], names)


class _SiteCase(unittest.TestCase):
    """临时库: 甲/乙/丙 三人, 甲乙同专辑共同署名."""

    def setUp(self) -> None:
        self.tmp = _tmp.temp_path("m22070-")
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.db_path = self.tmp / "dddb.sqlite3"
        covers = self.tmp / "covers"
        covers.mkdir(parents=True, exist_ok=True)
        users_path = self.tmp / "users.sqlite3"

        store = Store(self.db_path)
        try:
            for name in ("甲", "乙", "丙"):
                store.upsert_artist(name, {"name": name})
            store.upsert_album(models.Album.from_dict({
                "key": "k1", "title": "测试专辑", "artists": ["甲"],
                "credits": [{"role": "artist", "name": "甲"},
                            {"role": "artist", "name": "乙"}],
                "tracks": [{"disc": "1", "index": "1", "title": "曲一",
                            "artists": ["丙"]}],
            }))
        finally:
            store.close()

        users = UserStore(users_path)
        ok, message = users.create_user("ed1", "pw-123456", role="editor")
        self.assertTrue(ok, message)
        uid = int((users.get("ed1") or {}).get("id") or 1)

        self.site = site_mod.build_site(
            None, root=self.tmp, db_path=self.db_path, users_db=users_path,
            sessions_db=self.tmp / "sessions.sqlite3", covers_dir=covers)
        self.addCleanup(self.site.close)
        sess = auth.Session(sid="s1", user_id=uid, username="ed1",
                            role="editor", expires_at=time.time() + 3600)
        state = auth.AuthState(session=sess)
        self.site.sessions.state = lambda cookies: state
        self.site.same_origin = lambda *a, **k: (True, "")
        self.site.sessions.signer.check = lambda b, g: True

    def get(self, path: str) -> tuple[int, str]:
        resp = self.site.handle("GET", path, headers={}, body=b"")
        return resp.status, resp.body.decode("utf-8", "replace")

    def post(self, path: str, fields):
        body = "&".join(
            "%s=%s" % (k, urllib.parse.quote(str(v)))
            for k, v in [("csrf_token", "tk"), *fields.items()]).encode()
        return self.site.handle(
            "POST", path, body=body,
            headers={"content-type": "application/x-www-form-urlencoded",
                     "origin": "http://x", "host": "x",
                     "referer": "http://x/"})

    def artist_path(self, suffix: str = "") -> str:
        return "/artist/" + urllib.parse.quote("甲", safe="") + suffix


class TestLiveFlow(_SiteCase):
    def test_no_auto_relations_before_manual(self) -> None:
        detail = self.site.data.artist_detail("甲")
        self.assertEqual([], detail.get("relations"))
        self.assertIn("乙", detail.get("relations_suggested") or [])

    def test_detail_page_hides_auto_relations(self) -> None:
        status, page = self.get(self.artist_path())
        self.assertEqual(200, status)
        self.assertNotIn(
            'href="/artist/%s"' % urllib.parse.quote("乙"), page)

    def test_edit_page_lists_candidates(self) -> None:
        status, html = self.get(self.artist_path("/edit"))
        self.assertEqual(200, status)
        self.assertIn('data-rel-editor="1"', html)
        self.assertIn('data-name="乙"', html)

    def test_saving_manual_relations_shows_them(self) -> None:
        resp = self.post(self.artist_path("/edit"),
                         {"name": "甲", "relations": "丙"})
        self.assertIn(resp.status, (200, 303))
        self.site.data.invalidate()
        detail = self.site.data.artist_detail("甲")
        self.assertEqual(["丙"],
                         [one["name"] for one in detail.get("relations") or []])
        status, page = self.get(self.artist_path())
        self.assertIn('href="/artist/%s"' % urllib.parse.quote("丙"), page)
        self.assertNotIn(
            'href="/artist/%s"' % urllib.parse.quote("乙"), page)

    def test_edit_page_backfills_manual(self) -> None:
        self.post(self.artist_path("/edit"), {"name": "甲", "relations": "丙"})
        self.site.data.invalidate()
        status, html = self.get(self.artist_path("/edit"))
        self.assertEqual(200, status)
        m = re.search(r'name="relations" value="([^"]*)"', html)
        self.assertIsNotNone(m)
        self.assertEqual("丙", m.group(1))

    def test_clearing_manual_removes_everyone(self) -> None:
        self.post(self.artist_path("/edit"), {"name": "甲", "relations": "丙"})
        self.post(self.artist_path("/edit"), {"name": "甲", "relations": ""})
        self.site.data.invalidate()
        detail = self.site.data.artist_detail("甲")
        self.assertEqual([], detail.get("relations"))


class TestFrontend(unittest.TestCase):
    def test_setup_defined(self) -> None:
        self.assertIn("function setupRelationChips(", JS)

    def test_setup_called_in_boot(self) -> None:
        self.assertIn("setupRelationChips();", _block(JS, "boot")
                      or JS)

    def test_enter_adds_person(self) -> None:
        body = _block(JS, "setupRelationChips")
        self.assertTrue(body)
        self.assertIn("rel-person-input", body)
        self.assertIn('e.preventDefault()', body)

    def test_delete_button_removes_chip(self) -> None:
        body = _block(JS, "setupRelationChips")
        self.assertIn("data-rel-person-del", body)

    def test_hidden_field_rewritten_on_change(self) -> None:
        body = _block(JS, "setupRelationChips")
        self.assertIn('name !== "relations"', body)
        self.assertIn("write()", body)

    def test_css_has_relations_card(self) -> None:
        self.assertIn(".edit-card-relations", CSS)


class TestCandidatePoolIsBounded(unittest.TestCase):
    """候选池必须截断 —— 线上艺人近 4000 个, 全渲成按钮会让页面爆到 428KB."""

    def test_constant_exists(self) -> None:
        self.assertTrue(hasattr(T, "MAX_RELATION_CHOICES"))
        self.assertLessEqual(T.MAX_RELATION_CHOICES, 600)

    def test_editor_truncates(self) -> None:
        html = T.relation_chips_editor([], ["艺人%04d" % i for i in range(3000)])
        self.assertEqual(T.MAX_RELATION_CHOICES,
                         html.count('class="person-suggest"'))

    def test_edit_page_stays_small(self) -> None:
        html = T.edit_profile_page(
            _ctx(), "artist", "MK", values={"name": "MK", "relations": ""},
            relation_choices=["艺人%04d" % i for i in range(3000)])
        # 40 万字节那种回退必须被这条挡住
        self.assertLess(len(html), 120000)
        self.assertEqual(T.MAX_RELATION_CHOICES,
                         html.count('class="person-suggest"'))

    def test_site_caps_alias_loop(self) -> None:
        src = inspect.getsource(site_mod.PublicSite._render_entity_edit)
        self.assertIn("MAX_RELATION_CHOICES", src)


class TestVersion(unittest.TestCase):
    def test_asset_versions_bumped(self) -> None:
        tpl = (ROOT / "dddb/public/templates.py").read_text(encoding="utf-8")
        css = re.search(r"public\.css\?v=(\d+)", tpl)
        js = re.search(r"public\.js\?v=(\d+)", tpl)
        self.assertIsNotNone(css)
        self.assertIsNotNone(js)
        self.assertGreaterEqual(int(css.group(1)), 97)
        self.assertGreaterEqual(int(js.group(1)), 80)


if __name__ == "__main__":
    unittest.main()
