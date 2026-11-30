"""用户 m22489: 人际关系按输入内容出现备选, 且可写前置文字表示关系.

逐字需求:「人际关系按输入内容出现备选，且可以输入文字用于在前方显示与该艺人的关系」

两件事:
  ① 候选**按已输入内容**过滤 —— 编辑页自带的那点候选(hidden 里)可能不命中,
     前端就带 q 去问 ``/relation-suggest``, 服务端在 artists_all() 里做子串匹配;
  ② 每条关系可带一段自由文字(友人 / 師弟 / 同人社团 …), 显示在艺人名字**前面**,
     存进 payload 时是 ``{"label", "name"}``, 老数据纯名字照样认。
"""
from __future__ import annotations

import inspect
import json
import re
import shutil
import unittest
import urllib.parse
from pathlib import Path

from dddb.public import auth
from dddb.public import data as data_mod
from dddb.public import relations
from dddb.public import site as site_mod
from dddb.public import templates as T

from . import _tmp

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "dddb/public/static/public.js").read_text(encoding="utf-8")
CSS = (ROOT / "dddb/public/static/public.css").read_text(encoding="utf-8")


def _ctx() -> T.SiteContext:
    return T.SiteContext(lang="zh", csrf_token="tk", is_editor=True,
                         is_superuser=True)


def _block(src: str, name: str) -> str:
    """按花括号配平截出 ``function name(...) {...}`` 的函数体."""
    start = src.index("function " + name + "(")
    depth = 0
    seen = False
    for index in range(start, len(src)):
        char = src[index]
        if char == "{":
            depth += 1
            seen = True
        elif char == "}":
            depth -= 1
            if seen and depth == 0:
                return src[start:index + 1]
    return src[start:]


class TestEncoding(unittest.TestCase):
    """``dddb/public/relations.py`` 的编解码."""

    def test_encode_keeps_label_and_name(self) -> None:
        text = relations.encode([{"label": "友人", "name": "illi"}])
        self.assertEqual("友人\tilli", text)

    def test_encode_plain_name_has_no_label(self) -> None:
        self.assertEqual("MK", relations.encode([{"label": "", "name": "MK"}]))

    def test_round_trip(self) -> None:
        rows = [{"label": "友人", "name": "illi"}, {"label": "", "name": "MK"},
                {"label": "師弟", "name": "Composer:No.IX"}]
        text = relations.encode(rows)
        self.assertEqual(rows, relations.decode_form(text))
        self.assertEqual(rows, relations.decode_payload(relations.to_payload(
            relations.decode_form(text))))

    def test_legacy_plain_names(self) -> None:
        self.assertEqual([{"label": "", "name": "illi"},
                          {"label": "", "name": "MK"}],
                         relations.decode_payload(["illi", "MK"]))

    def test_lenient_fullwidth_colon(self) -> None:
        """手敲「友人：illi」也要认; 半角不认(名字里真的有半角冒号)."""
        self.assertEqual([{"label": "友人", "name": "illi"}],
                         relations.decode_payload(["友人：illi"]))
        self.assertEqual([{"label": "", "name": "Composer:No.IX"}],
                         relations.decode_payload(["Composer:No.IX"]))

    def test_dedupes_case_insensitively(self) -> None:
        rows = relations.decode_payload(["illi", "ILLI"])
        self.assertEqual(1, len(rows))

    def test_label_is_clipped(self) -> None:
        long = "あ" * 60
        self.assertEqual(relations.MAX_LABEL,
                         len(relations.clean_label(long)))

    def test_payload_only_keeps_two_keys(self) -> None:
        rows = relations.to_payload([{"label": "友人", "name": "illi",
                                     "extra": "x"}])
        self.assertEqual([{"label": "友人", "name": "illi"}], rows)


class TestEditorRendersLabels(unittest.TestCase):
    def test_editor_has_label_input(self) -> None:
        html = T.relation_chips_editor([{"label": "友人", "name": "illi"}])
        self.assertIn("rel-label-input", html)
        self.assertIn('data-label="友人"', html)
        self.assertIn('<span class="rel-label">友人</span>', html)

    def test_editor_hidden_field_carries_label(self) -> None:
        html = T.relation_chips_editor([{"label": "友人", "name": "illi"},
                                        {"label": "", "name": "MK"}])
        found = re.search(r'name="relations" value="([^"]*)"', html)
        self.assertIsNotNone(found)
        self.assertEqual("友人\tilli\nMK", found.group(1))

    def test_editor_accepts_encoded_string(self) -> None:
        """编辑页拿到的是隐藏域文本, 不能再被拆成单字(踩过这个坑)."""
        html = T.relation_chips_editor("友人\tilli\nMK")
        found = re.search(r'name="relations" value="([^"]*)"', html)
        self.assertEqual("友人\tilli\nMK", found.group(1))
        self.assertEqual(2, html.count("credit-person-chip"))

    def test_edit_page_renders_label(self) -> None:
        html = T.edit_profile_page(
            _ctx(), "artist", "MK",
            values={"name": "MK", "relations": "友人\tilli"},
            relation_choices=["ARForest"])
        self.assertIn('data-label="友人"', html)
        self.assertIn("rel-label-input", html)

    def test_new_page_renders_label_input(self) -> None:
        html = T.new_entity_page(_ctx(), "artist", values={},
                                 bind_options={"artist": [{"name": "illi"}]})
        self.assertIn("rel-label-input", html)

    def test_label_is_escaped(self) -> None:
        html = T.relation_chips_editor([{"label": "<b>x</b>", "name": "illi"}])
        self.assertNotIn("<b>x</b>", html)
        self.assertIn("&lt;b&gt;", html)


class TestDetailShowsLabel(unittest.TestCase):
    def _detail(self, rel_rows) -> str:
        rows = relations.decode_payload(rel_rows)
        return T.artist_detail_page(
            _ctx(), artist={"name": "MK", "relations": rows,
                            "relations_manual": [one["name"] for one in rows],
                            "member_rows": [], "albums": [], "circles": [],
                            "orgs": [], "album_count": 0})

    def test_label_renders_before_name(self) -> None:
        html = self._detail([{"label": "友人", "name": "illi"}])
        self.assertIn("rel-tag", html)
        self.assertIn('<span class="rel-label">友人</span>', html)
        # 标签必须出现在名字**前面**(在同一个 .rel-tag 里比)
        tag = html[html.index('class="tag rel-tag"'):]
        tag = tag[:tag.index("</a>")]
        body = tag[tag.index(">") + 1:]          # 跳过 href 里的名字
        self.assertLess(body.index('<span class="rel-label">友人</span>'),
                        body.index("illi"))

    def test_plain_relation_has_no_label_span(self) -> None:
        html = self._detail([{"label": "", "name": "illi"}])
        self.assertIn("rel-tag", html)
        self.assertNotIn("rel-label", html)

    def test_legacy_string_list_still_renders(self) -> None:
        """老库里的 ``["illi"]`` 不能 500."""
        html = self._detail(["illi"])
        self.assertIn('href="/artist/illi"', html)


class TestSuggestEndpoint(unittest.TestCase):
    def test_route_registered(self) -> None:
        self.assertEqual("relation_suggest", site_mod._ROUTE_MAP["relation-suggest"])

    def test_not_in_visit_log(self) -> None:
        """每次输入都发一条, 记进看板会把真正的访问淹掉."""
        src = inspect.getsource(site_mod)
        self.assertIn('"relation_suggest",', src)
        start = src.index("_NO_VISIT_ROUTES")
        self.assertIn("relation_suggest", src[start:start + 700])

    def test_filters_by_input(self) -> None:
        class _Data:
            def artists_all(self):
                return [{"name": "illi"}, {"name": "ARForest"}, {"name": "Illusion"}]

        class _Site:
            data = _Data()

        payload = json.loads(
            site_mod.PublicSite.relation_suggest_json(_Site(), "ill"))
        self.assertTrue(payload["ok"])
        self.assertEqual(["illi", "Illusion"], payload["names"])

    def test_empty_query_returns_nothing(self) -> None:
        class _Data:
            def artists_all(self):
                return [{"name": "illi"}]

        class _Site:
            data = _Data()

        payload = json.loads(
            site_mod.PublicSite.relation_suggest_json(_Site(), "  "))
        self.assertFalse(payload["ok"])
        self.assertEqual([], payload["names"])

    def test_caps_at_twenty(self) -> None:
        class _Data:
            def artists_all(self):
                return [{"name": "a%03d" % index} for index in range(100)]

        class _Site:
            data = _Data()

        payload = json.loads(
            site_mod.PublicSite.relation_suggest_json(_Site(), "a"))
        self.assertEqual(20, len(payload["names"]))


class TestFrontend(unittest.TestCase):
    def test_label_input_wired(self) -> None:
        body = _block(JS, "setupRelationChips")
        self.assertIn("rel-label-input", body)

    def test_enter_in_label_moves_to_name(self) -> None:
        body = _block(JS, "setupRelationChips")
        self.assertIn('classList.contains("rel-label-input")', body)
        self.assertIn("input.focus()", body)

    def test_tab_separator_matches_python(self) -> None:
        body = _block(JS, "setupRelationChips")
        self.assertIn('SEP = "\\t"', body)

    def test_remote_suggest_wired(self) -> None:
        body = _block(JS, "setupRelationChips")
        self.assertIn("/relation-suggest?q=", body)
        self.assertIn("localHits(", body)
        self.assertIn("remoteHits(", body)

    def test_change_rebuilds_labels(self) -> None:
        body = _block(JS, "setupRelationChips")
        self.assertIn("indexOf(SEP)", body)

    def test_css_styles_label(self) -> None:
        self.assertIn(".rel-chip .rel-label", CSS)
        self.assertIn(".tag.rel-tag", CSS)


class _SiteCase(unittest.TestCase):
    """临时库: 甲/乙同专辑共同署名, 丙另有专辑."""

    def setUp(self) -> None:
        self.tmp = _tmp.temp_path("m22489-")
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.db_path = self.tmp / "dddb.sqlite3"
        covers = self.tmp / "covers"
        covers.mkdir(parents=True, exist_ok=True)
        from dddb.db import Store
        from dddb.models import Album

        store = Store(self.db_path)
        try:
            store.upsert_album(Album.from_dict({
                "key": "a1", "title": "A1", "circle": "C", "release_date": "2024-01-01",
                "tracks": [], "credits": [
                    {"role": "artist", "name": "甲"},
                    {"role": "artist", "name": "乙"}],
            }))
            store.upsert_artist("甲", {"name_en": ""})
            store.upsert_artist("乙", {"name_en": ""})
        finally:
            store.close()
        self.site = site_mod.build_site(
            None, root=self.tmp, db_path=self.db_path,
            users_db=self.tmp / "users.sqlite3",
            sessions_db=self.tmp / "sessions.sqlite3",
            covers_dir=covers)
        self.site.sessions.state = lambda *a, **k: auth.AuthState(
            session=auth.Session(sid="s1", user_id=1, role="editor",
                                 username="ed"))
        self.site.same_origin = lambda *a, **k: True
        self.site.sessions.signer.check = lambda *a, **k: True

    def get(self, path: str):
        # handle() 的查询参数走第 3 个位置参数, 不在 path 里
        bare, _, query = path.partition("?")
        params = urllib.parse.parse_qs(query) if query else {}
        resp = self.site.handle("GET", bare, params, headers={"host": "x"})
        return resp.status, resp.body.decode("utf-8")

    def post(self, path: str, fields: dict[str, str]):
        body = urllib.parse.urlencode(
            [("csrf_token", "tk"), *fields.items()]).encode()
        return self.site.handle(
            "POST", path, body=body,
            headers={"content-type": "application/x-www-form-urlencoded",
                     "origin": "http://x", "host": "x", "referer": "http://x/"})

    def artist_path(self, suffix: str = "") -> str:
        return "/artist/" + urllib.parse.quote("甲", safe="") + suffix

    def test_suggest_endpoint_live(self) -> None:
        status, body = self.get("/relation-suggest?q=" + urllib.parse.quote("乙"))
        self.assertEqual(200, status)
        payload = json.loads(body)
        self.assertIn("乙", payload["names"])

    def test_saving_label_shows_it(self) -> None:
        resp = self.post(self.artist_path("/edit"),
                         {"name": "甲", "relations": "友人\t乙"})
        self.assertIn(resp.status, (200, 303))
        self.site.data.invalidate()
        detail = self.site.data.artist_detail("甲")
        self.assertEqual([{"label": "友人", "name": "乙"}],
                         detail.get("relations"))
        status, page = self.get(self.artist_path())
        self.assertEqual(200, status)
        self.assertIn("rel-tag", page)
        self.assertIn('<span class="rel-label">友人</span>', page)

    def test_edit_page_backfills_label(self) -> None:
        self.post(self.artist_path("/edit"),
                  {"name": "甲", "relations": "友人\t乙"})
        self.site.data.invalidate()
        status, html = self.get(self.artist_path("/edit"))
        self.assertEqual(200, status)
        found = re.search(r'name="relations" value="([^"]*)"', html)
        self.assertEqual("友人\t乙", found.group(1))


class TestVersion(unittest.TestCase):
    def test_assets_bumped(self) -> None:
        src = (ROOT / "dddb/public/templates.py").read_text(encoding="utf-8")
        css = int(re.search(r"public\.css\?v=(\d+)", src).group(1))
        js = int(re.search(r"public\.js\?v=(\d+)", src).group(1))
        self.assertGreaterEqual(css, 98)
        self.assertGreaterEqual(js, 81)


if __name__ == "__main__":          # pragma: no cover
    unittest.main()
