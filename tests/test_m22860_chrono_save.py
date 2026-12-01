"""测试: Chronostasis 保存事故 —— 词条/艺人/外链必须原样往返.

线上事故: 编辑一张 11 条词条的专辑, 保存后 artists 从 10 个变 12 个
(多出两个假艺人), credits 从 11 条变 20 条且大量重复。根因有四处:

1. 模板用 ``[、,，/]`` 切词条里的人名 —— ``BlackY's BEATFLOOR Luminaria``
   这种名字本身带 ``/``, 一切就成假艺人；
2. 模板把**词条里的人**并进 ``artists`` 隐藏域；
3. 前端 ``rebuildSummary()`` 把「汇总全量」写回 ``artists`` 隐藏域；
4. 编辑页拿到的是 ``make_view()`` 的 ``credits``, 已被 ``group_credits()``
   按职责合并, 11 条只剩 2 行。

这一组测试钉住这四条的全部边界。
"""

from __future__ import annotations

import json
import re
import shutil
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _site_src() -> str:
    return (ROOT / "dddb/public/site.py").read_text(encoding="utf-8")


def _js() -> str:
    return (ROOT / "dddb/public/static/public.js").read_text(encoding="utf-8")


def _templates() -> str:
    return (ROOT / "dddb/public/templates.py").read_text(encoding="utf-8")


class TestSplitPeople(unittest.TestCase):
    """``split_people`` 只认换行与顿号 —— 名字里的 `/` `,` 要留着."""

    @classmethod
    def setUpClass(cls) -> None:
        from dddb.public.site import split_people

        cls.split = staticmethod(split_people)

    def test_keeps_slash_in_name(self) -> None:
        self.assertEqual(self.split("BlackY's BEATFLOOR Luminaria"),
                         ["BlackY's BEATFLOOR Luminaria"])

    def test_keeps_comma_in_name(self) -> None:
        self.assertEqual(self.split("Riku, Clion"), ["Riku, Clion"])

    def test_splits_on_ideographic_comma(self) -> None:
        self.assertEqual(self.split("甲、乙"), ["甲", "乙"])

    def test_splits_on_newline(self) -> None:
        self.assertEqual(self.split("甲\n乙"), ["甲", "乙"])

    def test_multiline_keeps_ideographic_comma(self) -> None:
        """多行时每行就是一个完整名字, 不再拿「、」切.

        编辑页的 artists 隐藏域是换行拼的; 某个名字本身可能带「、」,
        有换行就说明已经分好组了。
        """
        self.assertEqual(self.split("甲、乙\n丙"), ["甲、乙", "丙"])

    def test_single_line_falls_back_to_ideographic_comma(self) -> None:
        """没有换行时退回「、」拆 —— 兼容旧数据里 ``A、B`` 的单行写法."""
        self.assertEqual(self.split("坂上なち、Guest Artist"),
                         ["坂上なち", "Guest Artist"])

    def test_dedupes_and_strips(self) -> None:
        self.assertEqual(self.split(" 甲 \n甲\n乙 "), ["甲", "乙"])

    def test_empty(self) -> None:
        self.assertEqual(self.split(""), [])
        self.assertEqual(self.split("\n\n"), [])

    def test_does_not_split_on_semicolon(self) -> None:
        self.assertEqual(self.split("A; B"), ["A; B"])


class TestTemplatesDoNotLeakCreditsIntoArtists(unittest.TestCase):
    """模板层: 词条里的人不能再被并进 artists 隐藏域."""

    def setUp(self) -> None:
        from dddb.public import templates as T

        self.T = T
        self.src = _templates()

    def test_credit_split_regex_has_no_slash(self) -> None:
        m = re.search(r"_credit_split\s*=\s*re\.compile\(r\"([^\"]+)\"\)",
                      self.src)
        self.assertIsNotNone(m, "找不到 _credit_split 定义")
        pattern = m.group(1)
        self.assertNotIn("/", pattern, "不能再拿 / 切人名")
        self.assertNotIn(",", pattern, "不能再拿半角逗号切人名")
        # 顿号也**不能**再当分隔符: 线上 5893 条词条里有 6 条人名本身带
        # 「、」(`むすんで、ひらいて`、`ししおー、uhei、chill`、
        # `放課後、第二音楽室で。` 等), 按顿号切会把一个名字劈成两条词条。
        # 现在只有真正的换行才是分隔符。
        self.assertNotIn("、", pattern, "顿号是人名的一部分, 不能当分隔符")
        self.assertIn("\\n", pattern, "换行是唯一的分隔符")

    def test_artists_hidden_has_only_album_artists(self) -> None:
        album = {
            "key": "d", "title": "T", "title_original": "T", "title_alt": "",
            "romaji": "", "circle": "", "artists": ["Riku"],
            "credits": [{"role": "artist",
                         "name": "川合機械、Ryo Mishima"}],
            "urls": {}, "tags": [], "genres": [], "tracks": [], "date": "",
            "event": "", "catalog_no": "", "price": "", "company": "",
            "hall": "", "booth": "", "description": "", "missing": [],
            "track_count": 0,
        }
        ctx = self.T.SiteContext(csrf_token="t", is_editor=True, lang="zh",
                                 user={"id": 1, "username": "ed",
                                       "role": "editor"})
        html = self.T.edit_album_page(
            ctx, album=album, values=self.T.edit_values_from_album(album),
            bind_options={"artist": []})
        m = re.search(r'<input type="hidden" name="artists" value="([^"]*)"',
                      html)
        self.assertIsNotNone(m)
        self.assertEqual(m.group(1), "Riku",
                         "词条里的人不能进 artists 隐藏域")

    def test_credit_rows_render_one_per_payload_entry(self) -> None:
        """11 条词条就渲染 11 行 —— 不能被 group_credits 合并."""
        from dddb.public.site import PublicSite

        album = {
            "key": "d", "title": "T", "title_original": "T", "title_alt": "",
            "romaji": "", "circle": "", "artists": [],
            "credits": [{"role": "artist", "name": f"人{i}"}
                        for i in range(11)],
            "urls": {}, "tags": [], "genres": [], "tracks": [], "date": "",
            "event": "", "catalog_no": "", "price": "", "company": "",
            "hall": "", "booth": "", "description": "", "missing": [],
            "track_count": 0,
        }
        ctx = self.T.SiteContext(csrf_token="t", is_editor=True, lang="zh",
                                 user={"id": 1, "username": "ed",
                                       "role": "editor"})
        html = self.T.edit_album_page(
            ctx, album=album, values=self.T.edit_values_from_album(album),
            bind_options={"artist": []})
        self.assertEqual(html.count('name="credit_role"'), 11)
        for i in range(11):
            self.assertIn(f"人{i}", html)


class TestEditorReadsRawCredits(unittest.TestCase):
    """``_album_for_edit`` 必须把 credits 换回 payload 原文的逐条列表."""

    def setUp(self) -> None:
        self.src = _site_src()

    def test_method_exists(self) -> None:
        self.assertIn("def _album_for_edit(self, key: str)", self.src)

    def test_uses_raw_payload_credits(self) -> None:
        i = self.src.index("def _album_for_edit(")
        block = self.src[i:i + 2600]
        self.assertIn("_raw_payload", block)
        self.assertIn('"credits"', block)

    def test_edit_route_uses_it(self) -> None:
        self.assertIn("self._album_for_edit(key) or album", self.src)

    def test_reads_payload_column(self) -> None:
        self.assertIn("SELECT payload FROM albums WHERE key = ?", self.src)


class TestRebuildSummaryWritesOnlyBase(unittest.TestCase):
    """前端 ``rebuildSummary()`` 不能把汇总全量写回 artists."""

    def setUp(self) -> None:
        src = _js()
        i = src.index("function rebuildSummary(")
        depth = 0
        started = False
        end = i
        for pos in range(i, len(src)):
            ch = src[pos]
            if ch == "{":
                depth += 1
                started = True
            elif ch == "}":
                depth -= 1
                if started and depth == 0:
                    end = pos + 1
                    break
        self.body = src[i:end]

    def test_writes_base_not_order(self) -> None:
        self.assertIn("artistsHidden.value = base.join", self.body)
        self.assertNotIn("artistsHidden.value = order.join", self.body)

    def test_summary_still_lists_credit_people(self) -> None:
        """只读汇总仍然要带上词条里的人(那才是用户看得到的)."""
        self.assertIn("valuesOf(row)", self.body)


class TestStaleDraftGuard(unittest.TestCase):
    """旧草稿里 artists / credit_* 是脏的, 恢复时必须跳过."""

    def setUp(self) -> None:
        src = _js()
        i = src.index("function applyDraft(")
        depth = 0
        started = False
        end = i
        for pos in range(i, len(src)):
            ch = src[pos]
            if ch == "{":
                depth += 1
                started = True
            elif ch == "}":
                depth -= 1
                if started and depth == 0:
                    end = pos + 1
                    break
        self.body = src[i:end]
        self.src = src

    def test_version_constant(self) -> None:
        self.assertIn("var DRAFT_VERSION = 2;", self.src)

    def test_skip_set_covers_artists_and_credits(self) -> None:
        m = re.search(r"var STALE_SKIP = \{([^}]*)\}", self.src)
        self.assertIsNotNone(m)
        body = m.group(1)
        for field in ("artists", "credit_role", "credit_name"):
            self.assertIn(field, body, f"{field} 没有进跳过名单")

    def test_apply_draft_detects_stale(self) -> None:
        self.assertIn("saved.version !== DRAFT_VERSION", self.body)

    def test_apply_draft_skips_stale_fields(self) -> None:
        self.assertIn("staleDraft && STALE_SKIP[name]", self.body)

    def test_stale_draft_does_not_rebuild_credit_rows(self) -> None:
        self.assertIn("if (!staleDraft) {", self.body)
        self.assertIn('fitPairRows("credit"', self.body)

    def test_save_records_version(self) -> None:
        self.assertIn("version: DRAFT_VERSION", self.src)


class TestIdempotentSave(unittest.TestCase):
    """真实 HTTP: 原样保存三次, 库里数据不能变."""

    KEY = "chronostasis-blacky-risa-yuzuki"

    @classmethod
    def setUpClass(cls) -> None:
        db = ROOT / "data" / "dddb.sqlite3"
        if not db.exists():
            raise unittest.SkipTest("没有本地库, 跳过幂等回归")
        import sys

        sys.path.insert(0, str(ROOT))
        from tests._tmp import temp_path

        cls.tmp = Path(temp_path("chrono_"))
        cls.db = cls.tmp / "dddb.sqlite3"
        shutil.copy2(db, cls.db)

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(getattr(cls, "tmp", ""), ignore_errors=True)

    def _build(self):
        from dddb.public import auth
        from dddb.public.site import build_site
        from dddb.public.users import UserStore

        users = self.tmp / "public_users.sqlite3"
        UserStore(users).create_user("ed1", "pw-123456", role="superuser")
        site = build_site(None, root=self.tmp, db_path=self.db,
                          users_db=users,
                          sessions_db=self.tmp / "sessions.sqlite3",
                          covers_dir=self.tmp / "covers")
        site.sessions.state = lambda *a, **k: auth.AuthState(
            session=auth.Session(sid="t", user_id=31, role="superuser",
                                 username="ed1"),
            csrf_token="tok", csrf_binding="")
        site.same_origin = lambda *a, **k: True
        site.sessions.signer.check = lambda *a, **k: True
        return site

    def test_save_twice_keeps_everything(self) -> None:
        from html.parser import HTMLParser

        import urllib.parse

        from dddb.db import Store

        class Form(HTMLParser):
            def __init__(self) -> None:
                super().__init__()
                self.pairs: list[tuple[str, str]] = []
                self.in_ta: str | None = None
                self.buf: list[str] = []

            def handle_starttag(self, tag, attrs):
                a = dict(attrs)
                name = a.get("name")
                if tag == "input" and name:
                    self.pairs.append((name, a.get("value") or ""))
                elif tag == "textarea" and name:
                    self.in_ta = name
                    self.buf = []

            def handle_endtag(self, tag):
                if tag == "textarea" and self.in_ta:
                    self.pairs.append((self.in_ta, "".join(self.buf)))
                    self.in_ta = None

            def handle_data(self, data):
                if self.in_ta:
                    self.buf.append(data)

        site = self._build()
        store = Store(self.db)
        snaps = []
        for _ in range(2):
            site.data.invalidate()
            resp = site.handle(
                "GET",
                f"/album/{urllib.parse.quote(self.KEY, safe='')}/edit")
            self.assertEqual(resp.status, 200)
            form = Form()
            form.feed(resp.body.decode("utf-8", "replace"))
            values: dict[str, list[str]] = {}
            for k, v in form.pairs:
                values.setdefault(k, []).append(v)
            body = urllib.parse.urlencode(
                [(k, v) for k, vs in values.items() for v in vs]).encode()
            site.data.invalidate()
            saved = site.handle(
                "POST",
                f"/album/{urllib.parse.quote(self.KEY, safe='')}/edit",
                {}, body=body,
                headers={"Content-Type":
                         "application/x-www-form-urlencoded"})
            self.assertEqual(saved.status, 303)
            site.data.invalidate()
            view = Store(self.db).get_album(self.KEY).to_dict()
            snaps.append({
                "artists": [str(x) for x in (view.get("artists") or [])],
                "credits": [(str((c or {}).get("role") or ""),
                             str((c or {}).get("name") or ""))
                            for c in (view.get("credits") or [])],
            })
        self.assertEqual(snaps[0], snaps[1], "第二次保存改变了数据")
        self.assertEqual(len(snaps[0]["credits"]), 11,
                         "词条条数被改变了")
        self.assertEqual(len(snaps[0]["artists"]), 10,
                         "艺人数量被改变了")

    def test_no_fake_artists_from_slash_name(self) -> None:
        from dddb.db import Store

        view = Store(self.db).get_album(self.KEY).to_dict()
        artists = [str(x) for x in (view.get("artists") or [])]
        for fake in ("BlackY's BEATFLOOR", "Luminaria"):
            self.assertNotIn(fake, artists,
                             f"{fake} 是词条名被切开后的假艺人")


if __name__ == "__main__":
    unittest.main()
