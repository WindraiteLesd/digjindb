"""m21835: 人际关系改手填 + sticky 卡片让开顶栏."""

import inspect
import re
import unittest
from pathlib import Path

from dddb.public import data as data_mod
from dddb.public import site as site_mod
from dddb.public import templates as T

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "dddb/public/static/public.css").read_text(encoding="utf-8")


def _ctx():
    return T.SiteContext(lang="zh", csrf_token="tk", is_editor=True,
                         is_superuser=True)


def _artist(**extra):
    base = {"name": "MK", "relations": ["illi"], "relations_manual": ["illi"],
            "member_rows": [], "orgs": [], "albums": [], "circles": [],
            "album_count": 0}
    base.update(extra)
    return base


class TestRelationsAreManual(unittest.TestCase):
    def test_edit_page_has_relations_field(self) -> None:
        html = T.edit_profile_page(_ctx(), "artist", "MK",
                                   values={"name": "MK", "relations": "illi"})
        self.assertIn('name="relations"', html)
        self.assertIn("illi", html)
        self.assertIn("edit-card-relations", html)

    def test_new_page_has_relations_field(self) -> None:
        html = T.new_entity_page(_ctx(), "artist", values={}, bind_options={})
        self.assertIn('name="relations"', html)
        self.assertIn("edit-card-relations", html)

    def test_detail_renders_manual_list(self) -> None:
        html = T.artist_detail_page(
            _ctx(), artist=_artist(relations=["illi", "hinayuri"],
                                   relations_manual=["illi", "hinayuri"]))
        self.assertIn('href="/artist/illi"', html)
        self.assertIn('href="/artist/hinayuri"', html)

    def test_empty_manual_means_empty(self) -> None:
        html = T.artist_detail_page(_ctx(), artist=_artist(relations=[],
                                                           relations_manual=[]))
        self.assertNotIn('href="/artist/illi"', html)

    def test_no_24_cap(self) -> None:
        src = inspect.getsource(T.artist_detail_page)
        self.assertNotIn('relations or [])[:24]', src)

    def test_detail_prefers_manual_over_aggregate(self) -> None:
        src = inspect.getsource(data_mod.PublicData.artist_detail)
        self.assertIn('overlay.get("relations")', src)
        self.assertIn('detail["relations_manual"]', src)

    def test_update_writes_relations(self) -> None:
        src = inspect.getsource(site_mod.PublicSite._do_entity_update)
        self.assertIn('"relations" in values', src)
        self.assertIn('text_field(values, "relations")', src)

    def test_new_writes_relations(self) -> None:
        src = inspect.getsource(site_mod.PublicSite._do_new_entity)
        # m22489: 人际关系带前置标签, 存结构化 payload
        self.assertIn("relmod.to_payload(", src)
        self.assertIn('relmod.decode_form(field("relations"))', src)

    def test_form_backfills_relations(self) -> None:
        # m22070: 回填的必须是**详情页显示的那一份**, 而是不手填的原值 ——
        # 否则用户看到的和编辑框里的对不上。
        src = inspect.getsource(site_mod.PublicSite._entity_form_values)
        self.assertIn('detail.get("relations_list")', src)

    def test_no_stale_hint(self) -> None:
        tpl = (ROOT / "dddb/public/templates.py").read_text(encoding="utf-8")
        self.assertNotIn("不用手填", tpl)


class TestStickyCardsClearTopbar(unittest.TestCase):
    def test_topbar_height_var(self) -> None:
        self.assertRegex(CSS, r"--topbar-h:\s*\d+px")

    def _block(self, selector: str) -> str:
        match = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", CSS)
        self.assertIsNotNone(match, selector)
        return match.group(1)

    def test_profile_card_clears_topbar(self) -> None:
        self.assertIn("calc(var(--topbar-h)", self._block(".profile-card"))

    def test_pc_side_clears_topbar(self) -> None:
        self.assertIn("calc(var(--topbar-h)", self._block(".pc-side"))

    def test_sidebar_clears_topbar(self) -> None:
        self.assertIn("calc(var(--topbar-h)", self._block(".sidebar"))

    def test_relations_card_is_full_width(self) -> None:
        self.assertIn(".edit-card-relations", CSS)


class TestVersion(unittest.TestCase):
    def test_css_version(self) -> None:
        tpl = (ROOT / "dddb/public/templates.py").read_text(encoding="utf-8")
        match = re.search(r"public\.css\?v=(\d+)", tpl)
        assert match is not None
        self.assertGreaterEqual(int(match.group(1)), 96)


if __name__ == "__main__":
    unittest.main()
