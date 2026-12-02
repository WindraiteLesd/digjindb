"""m24959: 本轮 bug 修复的回归锁（界面/动效那批改动未上线，不在此文件）。

这里只锁「修好了就别再退回去」的行为，不锁具体措辞 —— 文案以后可以改，
但 `form` 不能嵌套、`<a>` 不能套 `<a>`、日期不能按原样写进库。
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from dddb.public import templates as T

ROOT = Path(__file__).resolve().parent.parent


def _ctx(csrf: str = "tok") -> object:
    return T.SiteContext(csrf_token=csrf)


class TestNoNestedForm(unittest.TestCase):
    """HTML 不允许 `<form>` 嵌套：浏览器会丢弃内层表单，
    里面的提交按钮于是变成外层表单的提交键（改密码/注销曾完全不可用）。"""

    def _security(self) -> str:
        return T._security_section(
            _ctx(), {"id": 1},
            {"email": "a@b.c", "verified": True}, True)

    def test_弹窗内部没有第二张表单(self) -> None:
        html = self._security()
        for dialog in ("dlg-password", "dlg-delete"):
            start = html.index('id="%s"' % dialog)
            end = html.index("</dialog>", start)
            segment = html[start:end]
            self.assertEqual(
                len(re.findall(r"<form\b", segment)), 1,
                f"{dialog} 里出现了嵌套表单")
            self.assertNotIn("security-code", segment,
                             f"{dialog} 里又塞了发码表单")

    def test_发码按钮用_form_属性关联外部表单(self) -> None:
        html = self._security()
        for purpose in ("password_change", "account_delete"):
            self.assertIn(f'form="code-form-{purpose}"', html)
            self.assertIn(f'id="code-form-{purpose}"', html)

    def test_整页_form_开闭平衡(self) -> None:
        html = T.account_page(
            _ctx(), user={"id": 1, "username": "bob", "role": "viewer"},
            profile={}, tab="security", session_confirmed=True)
        self.assertEqual(len(re.findall(r"<form\b", html)), html.count("</form>"))


class TestNoNestedAnchor(unittest.TestCase):
    """`<a>` 里再放 `<a>` 会让浏览器提前闭合外层，整张卡片只剩封面可点。

    本轮只修了 bug（把内层排成标题链接放在卡片顶部），CSS 版的整卡
    `::after` 覆盖层属于界面改动，尚未上线 —— 所以这里只锁「还能点」。
    """

    def test_卡片链接指向专辑且_count_与卡片数一致(self) -> None:
        items = [{"key": f"k{i}", "title": f"Album {i}", "circle": "C",
                  "tags": ["t1", "t2"], "track_count": 3}
                 for i in range(3)]
        html = T.albums_page(
            _ctx(), items=items,
            pager={"page": 1, "pages": 1, "total": 3},
            filters={}, url_for=lambda name, **kw: "/albums",
            filter_html="")
        self.assertEqual(html.count('class="album-card"'), 3)
        self.assertEqual(html.count('class="card-link"'), 3)
        # 卡片内的社团名与标签也是 <a>，外层绝不能再包一个
        self.assertEqual(len(re.findall(r"<a\b", html)), html.count("</a>"))


class TestDateNormalization(unittest.TestCase):
    def test_不补零的日期被归一(self) -> None:
        from dddb.models import Album, _clean_date

        self.assertEqual(_clean_date("2026-8-3"), "2026-08-03")
        self.assertEqual(_clean_date("2026/8/3"), "2026-08-03")
        self.assertEqual(_clean_date("2026-08"), "2026-08")
        self.assertEqual(_clean_date("2026"), "2026")
        self.assertEqual(_clean_date(""), "")
        # 认不出的原样保留，不丢用户填的东西
        self.assertEqual(_clean_date("某年某月"), "某年某月")
        album = Album.from_dict({"key": "k", "title": "t", "release_date": "2026-8-3"})
        self.assertEqual(album.release_date, "2026-08-03")

    def test_日期有索引(self) -> None:
        src = (ROOT / "dddb" / "db.py").read_bytes().decode("utf-8")
        self.assertIn("idx_albums_date", src)
        self.assertIn("idx_albums_year", src)

    def test_历史数据有幂等迁移(self) -> None:
        src = (ROOT / "dddb" / "db.py").read_bytes().decode("utf-8")
        self.assertIn("_migrate_release_dates", src)


class TestTolerantIntegers(unittest.TestCase):
    def test_脏曲号不抛异常(self) -> None:
        from dddb.models import Track

        self.assertEqual(Track.from_dict({"title": "a", "index": "1a"}).index, 1)
        self.assertEqual(Track.from_dict({"title": "a", "index": "2.5"}).index, 2)
        self.assertEqual(Track.from_dict({"title": "a"}).index, 1)
        self.assertEqual(Track.from_dict({"title": "a", "disc": "3"}).disc, 3)


class TestCoverColumnGuard(unittest.TestCase):
    """184 行 `cover_url` 只在列上，payload 里没有 —— UPSERT 用空值覆盖会丢封面。"""

    def test_upsert_不抹封面且清空另有出路(self) -> None:
        src = (ROOT / "dddb" / "db.py").read_bytes().decode("utf-8")
        self.assertIn("COALESCE(NULLIF(excluded.cover_url", src)
        self.assertIn("COALESCE(NULLIF(excluded.cover_local", src)
        # 因为上面那条保护，「清空封面」必须显式 UPDATE，否则永远删不掉
        self.assertIn("UPDATE albums SET cover_url = '', cover_local = ''", src)
        self.assertIn("UPDATE albums SET cover_local = '' WHERE key = ?", src)

    def test_读取时列值兜底(self) -> None:
        src = (ROOT / "dddb" / "db.py").read_bytes().decode("utf-8")
        self.assertIn("_fill_from_columns", src)


class TestSeriesNotUnbound(unittest.TestCase):
    """REPLACE INTO 会先 DELETE，触发 `events.series` 的 ON DELETE SET NULL。"""

    def test_save_series_用_upsert(self) -> None:
        src = (ROOT / "dddb" / "db.py").read_bytes().decode("utf-8")
        start = src.index("def save_series(")
        block = src[start:start + 1800]
        self.assertNotIn("REPLACE INTO event_series", block)
        self.assertIn("ON CONFLICT(name) DO UPDATE", block)


class TestMigrationIsResumable(unittest.TestCase):
    def test_失败残留表会被清掉(self) -> None:
        src = (ROOT / "dddb" / "db.py").read_bytes().decode("utf-8")
        self.assertIn('DROP TABLE IF EXISTS events_fk_new', src)


class TestSafeRedirect(unittest.TestCase):
    def test_挡掉跳站与头注入(self) -> None:
        from dddb.public.site import _safe_next

        self.assertEqual(_safe_next("/albums"), "/albums")
        self.assertEqual(_safe_next("//evil.com"), "")
        self.assertEqual(_safe_next("/\\evil.com"), "")
        self.assertEqual(_safe_next("/x\r\nSet-Cookie: a=1"), "")
        self.assertEqual(_safe_next("https://evil.com"), "")


class TestMultipartTail(unittest.TestCase):
    def test_只剥一个换行不吞连字符(self) -> None:
        from dddb.public.site import _strip_part_tail

        self.assertEqual(_strip_part_tail(b"ABC-123"), b"ABC-123")
        self.assertEqual(_strip_part_tail(b"XYZ-\r\n"), b"XYZ-")
        self.assertEqual(_strip_part_tail(b"XYZ-\n"), b"XYZ-")


class TestImageStems(unittest.TestCase):
    def test_会次图文件名不再塌缩(self) -> None:
        from dddb.public.site import _image_stem

        a, b = _image_stem("M3-2026春"), _image_stem("M3-2026秋")
        self.assertNotEqual(a, b, "同后缀的展会名撞成同一个文件名")
        self.assertEqual(len(a), 16)
        self.assertEqual(len(_image_stem("")), len("image"))


class TestSearchTolerance(unittest.TestCase):
    def test_按艺人名能搜到(self) -> None:
        """`json_valid('坂上なち')` 是 FALSE，加了它按艺人名一条都搜不到。"""
        for path in ("dddb/public/data.py", "dddb/db.py"):
            src = (ROOT / path).read_bytes().decode("utf-8")
            segment = src[src.index("json_each(a.payload, '$.artists')"):
                          src.index("json_each(a.payload, '$.artists')") + 320]
            self.assertNotIn("json_valid(ja.value)", segment,
                             f"{path}: artists 分支不该要求 json_valid")

    def test_曲目标量不炸整页(self) -> None:
        src = (ROOT / "dddb/public/data.py").read_bytes().decode("utf-8")
        idx = src.index("json_each(a.payload, '$.tracks')")
        segment = src[idx:idx + 560]
        self.assertIn("json_valid(jt.value)", segment)
        self.assertIn("NOT json_valid(jt.value)", segment)


class TestWriteUpdatesTimestamp(unittest.TestCase):
    """直接 `UPDATE albums SET payload=?` 不更新 updated_at 时，
    云端增量同步永远拉不到这些改动。"""

    def test_直接改_payload_的地方都带_updated_at(self) -> None:
        src = (ROOT / "dddb" / "public" / "site.py").read_bytes().decode("utf-8")
        for match in re.finditer(r"UPDATE albums SET payload = \?", src):
            self.assertEqual(match.group(0), "UPDATE albums SET payload = ?",
                             "这条 UPDATE 没带 updated_at")
            segment = src[match.start():match.start() + 200]
            self.assertIn("updated_at", segment)


class TestVersion(unittest.TestCase):
    def test_版本号没被误降(self) -> None:
        src = (ROOT / "dddb" / "public" / "templates.py").read_bytes().decode("utf-8")
        m = re.search(r"public\.css\?v=(\d+)", src)
        self.assertIsNotNone(m)
        self.assertGreaterEqual(int(m.group(1)), 98)


if __name__ == "__main__":
    unittest.main()
