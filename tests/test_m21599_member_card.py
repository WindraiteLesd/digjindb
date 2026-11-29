"""用户 m21599: 「职责与名义」是长卡片, 详情页要完整展示; 示例数据要真写进库."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import unittest

from dddb.db import Store
from tests import _tmp
from dddb.public import data as data_mod
from dddb.public import templates as T


def _ctx(lang: str = "zh") -> T.SiteContext:
    return T.SiteContext(lang=lang, csrf_token="tk")


def _artist(**extra):
    view = {
        "name": "MK",
        "album_count": 3,
        "albums": [],
        "circles": ["Fenmie Music", "Wavforme"],
        "orgs": [
            {"name": "Fenmie Music", "href": "/circle/Fenmie%20Music", "owner": True},
            {"name": "Wavforme", "href": "/circle/Wavforme", "owner": False},
        ],
        "occupations": ["作曲", "编曲"],
        "aliases": ["EMU"],
        "alias_links": {"EMU": "/artist/emu"},
        "member_rows": [
            {"roles": "作曲/编曲/混音/母带", "name": "MK (JPN)", "type": "个人",
             "nature": "同人/常用/独立",
             "orgs": "Fenmie Music (*拥有者) / Wavforme / Alpha RESI5TANCE",
             "status": "仍在使用"},
            {"roles": "作曲/编曲", "name": "DJ KIYOSHI VS REIKO", "type": "组合成员",
             "nature": "商业", "orgs": "EXIT TRANCE", "status": "不再使用"},
        ],
    }
    view.update(extra)
    return view


class TestDetailCardIsWide(unittest.TestCase):
    def test_card_sits_below_the_two_columns(self):
        html = T.artist_detail_page(_ctx(), artist=_artist())
        self.assertIn('class="profile-wide"', html)
        self.assertGreater(html.index('class="profile-wide"'),
                           html.index('class="profile-layout"'),
                           "「职责与名义」整张卡要排在两栏布局下方")
        self.assertEqual(1, html.count("职责与名义"))

    def test_card_is_not_in_the_right_column(self):
        html = T.artist_detail_page(_ctx(), artist=_artist())
        main = html[html.index('class="profile-main"'):html.index('class="profile-wide"')]
        self.assertNotIn("职责与名义", main, "六列表不该再塞在窄右栏里")
        self.assertEqual(1, html.count("member-table"))

    def test_all_rows_render(self):
        html = T.artist_detail_page(_ctx(), artist=_artist())
        self.assertEqual(2, html.count('class="member-roles"'))
        self.assertIn("DJ KIYOSHI VS REIKO", html)
        self.assertIn("组合成员", html)

    def test_aliases_are_visible_on_the_page(self):
        html = T.artist_detail_page(_ctx(), artist=_artist())
        self.assertIn('class="alias-link"', html)
        self.assertIn("/artist/emu", html)


class TestWideCardCss(unittest.TestCase):
    def setUp(self) -> None:
        self.css = (ROOT / "dddb/public/static/public.css").read_text(encoding="utf-8")

    def _rule(self, selector: str) -> str:
        found = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", self.css, re.S)
        self.assertIsNotNone(found, selector)
        return found.group(1)

    def test_member_card_spans_full_row(self):
        # 选择器组里还会加进别的卡(用户 m21835 加了 .edit-card-relations),
        # 所以只认这条规则自己的结尾选择器, 不锁死整段文本。
        found = re.search(r"\.edit-card-member\s*\{([^}]*)\}", self.css, re.S)
        self.assertIsNotNone(found, ".edit-card-member 规则不存在")
        assert found is not None
        self.assertIn("grid-column: 1 / -1", found.group(1))

    def test_profile_wide_exists(self):
        body = self._rule(".profile-wide")
        self.assertIn("margin-top", body)


class TestOwnerMarkerFromText(unittest.TestCase):
    def test_owner_suffix_becomes_badge(self):
        html = T._member_orgs_html("Fenmie Music (*拥有者) / Wavforme", {})
        self.assertIn('class="org-owner"', html)
        self.assertIn("Fenmie Music", html)
        self.assertIn("Wavforme", html)
        self.assertNotIn("(*拥有者)", html, "标记不该原样留在名字里")

    def test_leading_star_also_counts(self):
        html = T._member_orgs_html("*Fenmie Music / Wavforme", {})
        self.assertIn('class="org-owner"', html)
        self.assertNotIn("*Fenmie", html)

    def test_known_circle_becomes_link(self):
        index = {"fenmie music": "/circle/Fenmie%20Music"}
        html = T._member_orgs_html("Fenmie Music (*拥有者) / 某公司", index)
        self.assertIn('class="org-link"', html)
        self.assertIn('class="org-text"', html)
        self.assertIn("/circle/Fenmie%20Music", html)

    def test_plain_name_without_marker(self):
        html = T._member_orgs_html("Wavforme", {})
        self.assertNotIn("org-owner", html)
        self.assertIn("Wavforme", html)


class TestStoreRoundTrip(unittest.TestCase):
    def setUp(self) -> None:
        # 沙箱里 tempfile.mkdtemp() 落的目录不可写, 统一走 tests._tmp。
        self.tmp = _tmp.temp_path("m21599_")
        self.store = Store(str(self.tmp / "x.sqlite3"))

    def tearDown(self) -> None:
        self.store.close()
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_member_rows_survive_a_save(self):
        rows = [{"roles": "作曲", "name": "A", "type": "个人",
                 "nature": "同人", "orgs": "0G (*拥有者)", "status": "活动中"}]
        self.store.upsert_artist("illi", {"name": "illi", "member_rows": rows})
        saved = self.store.get_artist("illi") or {}
        self.assertEqual(rows, saved.get("member_rows"))
        view = data_mod.PublicData(self.store).artist_detail("illi")
        self.assertIsNotNone(view)
        self.assertEqual(1, len(view.get("member_rows") or []))
        html = T.artist_detail_page(_ctx(), artist=view)
        self.assertIn('class="org-owner"', html)


class TestSeedFile(unittest.TestCase):
    """两份示例数据要能落库(用户 m21599: 要作为真实数据)."""

    def test_seed_rows_cover_both_artists(self):
        path = ROOT / ".tmp/member_examples.json"
        if not path.exists():
            self.skipTest("示例数据文件不在")
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual({"MK", "illi"}, set(data))
        self.assertEqual(15, len(data["MK"]))
        self.assertEqual(2, len(data["illi"]))
        for rows in data.values():
            for row in rows:
                self.assertEqual(6, len(row))
        types = {row[2] for row in data["MK"]}
        self.assertEqual({"个人", "组合成员"}, types)


if __name__ == "__main__":
    unittest.main()
