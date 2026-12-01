"""测试: 顿号二义性 —— 人名里本身带「、」时, 编辑一次不能劈成两条.

线上 5893 条词条里有 6 条人名本身含顿号, 全是完整名字(不是「多人用顿号
连接」)::

    ししおー、uhei、chill          (kirakira|2026, artist)
    むすんで、ひらいて              (circle)
    おいでませ、マンダーランド       (3 张专辑, circle)
    放課後、第二音楽室で。          (circle)

以前「、」既是**多人分隔符**(隐藏域拼接用)又是**名字字符**, 于是编辑一次
就把 ``むすんで、ひらいて`` 劈成 ``むすんで`` + ``ひらいて`` 两条词条。

修法: 换行成为唯一权威分隔符, 顿号只在「整串对不上任何已知名字」时才退回
当分隔符(兼容旧表单 ``A、B``)。

这组测试钉住:
* ``split_people`` 的 known 优先语义;
* 编辑页渲染 / 隐藏域都用换行;
* 前端 join/split 都不再用顿号;
* 真实 HTTP: 带顿号的真名原样保存一次 + 连续两次都不变。
"""

from __future__ import annotations

import re
import shutil
import sqlite3
import unittest
import urllib.parse
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

#: 线上真实存在的、本身带顿号的人名
DUNHAO_NAMES = (
    "ししおー、uhei、chill",
    "むすんで、ひらいて",
    "おいでませ、マンダーランド",
    "放課後、第二音楽室で。",
)


def _site_src() -> str:
    return (ROOT / "dddb/public/site.py").read_text(encoding="utf-8")


def _tpl_src() -> str:
    return (ROOT / "dddb/public/templates.py").read_text(encoding="utf-8")


def _js() -> str:
    return (ROOT / "dddb/public/static/public.js").read_text(encoding="utf-8")


def _block(source: str, name: str) -> str:
    """抠出一个 ``function name(...) { ... }`` 的函数体(花括号配平)."""
    start = source.index("function " + name + "(")
    i = source.index("{", start)
    depth = 0
    for pos in range(i, len(source)):
        ch = source[pos]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return source[start:pos + 1]
    raise AssertionError("函数没有闭合: " + name)


class TestSplitPeopleKnownFirst(unittest.TestCase):
    """``split_people(..., known=...)``: 整串命中已知名字就不拆."""

    def setUp(self) -> None:
        from dddb.public.site import split_people

        self.split = split_people

    def test_known_whole_name_kept(self) -> None:
        for name in DUNHAO_NAMES:
            with self.subTest(name=name):
                got = self.split(name, known={name})
                self.assertEqual(got, [name], "带顿号的完整人名不能被拆开")

    def test_unknown_still_splits_on_dunhao(self) -> None:
        """旧表单 ``A、B`` 仍然要能拆(兼容)."""
        self.assertEqual(self.split("A、B"), ["A", "B"])

    def test_known_list_still_splits_others(self) -> None:
        """串里不是已知名字时, 顿号仍是分隔符."""
        self.assertEqual(self.split("新生、另一个"), ["新生", "另一个"])

    def test_newline_wins_over_dunhao(self) -> None:
        """多行时每行一个名字, 行内的顿号是名字的一部分."""
        text = "むすんで、ひらいて\n別の人"
        self.assertEqual(self.split(text, known=set()),
                         ["むすんで、ひらいて", "別の人"])

    def test_newline_no_known(self) -> None:
        self.assertEqual(self.split("A\nB"), ["A", "B"])

    def test_blank_and_dupes(self) -> None:
        self.assertEqual(self.split("  \n\n A \n A "), ["A"])
        self.assertEqual(self.split(""), [])

    def test_known_none_still_works(self) -> None:
        self.assertEqual(self.split("X、Y", known=None), ["X", "Y"])

    def test_known_unhashable_is_ignored(self) -> None:
        """``known`` 传了不可哈希的容器也不能炸."""
        self.assertEqual(self.split("A、B", known=[["A"]]), ["A", "B"])

    def test_signature_has_known_not_newline_only(self) -> None:
        src = _site_src()
        self.assertIn("def split_people(value: str, *, known:", src)
        self.assertNotIn("newline_only", src,
                         "newline_only 已废弃, 不要留着半死不活的参数")

    def test_parse_album_form_builds_known_names(self) -> None:
        src = _site_src()
        self.assertIn("_known_names", src)
        # 两种 credits 形状都要认: 原始 payload 的 name, 与 group_credits
        # 合并后的 names 列表
        self.assertIn('_cred.get("name")', src)
        self.assertIn('_cred.get("names")', src)


class TestTemplateUsesNewline(unittest.TestCase):
    """编辑页渲染侧的三个分隔点全部改成换行."""

    def setUp(self) -> None:
        self.src = _tpl_src()

    def test_credit_split_has_only_newlines(self) -> None:
        m = re.search(r"_credit_split\s*=\s*re\.compile\(r\"([^\"]+)\"\)",
                      self.src)
        self.assertIsNotNone(m, "找不到 _credit_split")
        pattern = m.group(1)
        self.assertNotIn("、", pattern, "顿号是人名的一部分")
        self.assertNotIn("/", pattern)
        self.assertNotIn(",", pattern)
        self.assertIn("\\n", pattern)

    def test_credit_row_label_joins_newline(self) -> None:
        self.assertIn('_label = "\\n".join(_names)', self.src)
        self.assertNotIn('_label = "、".join(_names)', self.src)

    def test_edit_values_credits_join_newline(self) -> None:
        self.assertNotIn('name_text = "、".join(', self.src,
                         "credits 的 name_text 必须换行拼")

    def test_edit_values_artists_join_newline(self) -> None:
        # 专辑级 artists 值也换行拼, 否则名字带顿号时被拆回两个人。
        # 注意不能全局断言「不存在 `"artists": "、".join(`」—— 曲目行的
        # 「艺人」输入框(track_artists)确实是顿号拼的, 服务端对它走
        # split_list, 那是有意保留的另一种形状。
        self.assertIn('"artists": "\\n".join(str(a) for a in (_attr(album, "artists"',
                      self.src)


class TestFrontendNoDunhaoSeparator(unittest.TestCase):
    """前端 join / split 都不再拿顿号当分隔符."""

    def setUp(self) -> None:
        self.src = _js()

    def test_write_values_joins_newline(self) -> None:
        self.assertIn('hidden.value = list.join("\\n")', self.src)
        self.assertNotIn('hidden.value = list.join("、")', self.src)

    def test_no_dunhao_split_left(self) -> None:
        self.assertEqual(self.src.count(".split(/[\\n、]+/)"), 0,
                         "所有 split(/[\\n、]+/) 都该换成 splitPeopleText()")

    def test_helper_exists_and_handles_dunhao(self) -> None:
        body = _block(self.src, "splitPeopleText")
        self.assertIn('indexOf("\\n")', body)
        self.assertIn('indexOf("、")', body)
        # 只有单行才退回按顿号切
        self.assertIn("lines.length === 1", body)

    def test_helper_used_by_five_sites(self) -> None:
        self.assertGreaterEqual(self.src.count("splitPeopleText("), 6,
                                "定义 1 处 + 至少 5 个调用点")


# --------------------------------------------------------------------------
# 真实 HTTP: 带顿号的真名原样保存
# --------------------------------------------------------------------------

class _FormParser(HTMLParser):
    """把编辑页里第一个 form 的字段按出现顺序抠出来."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.fields: list[tuple[str, str]] = []
        self._in_form = False
        self._textarea: str | None = None

    def handle_starttag(self, tag, attrs) -> None:  # noqa: D102
        attr = dict(attrs)
        if tag == "form":
            self._in_form = True
            return
        if not self._in_form:
            return
        name = attr.get("name")
        if tag == "input" and name:
            self.fields.append((name, attr.get("value") or ""))
        elif tag == "textarea" and name:
            self._textarea = name
            self.fields.append((name, ""))

    def handle_data(self, data) -> None:  # noqa: D102
        if self._textarea is not None:
            for index in range(len(self.fields) - 1, -1, -1):
                if self.fields[index][0] == self._textarea:
                    self.fields[index] = (self._textarea, data)
                    break

    def handle_endtag(self, tag) -> None:  # noqa: D102
        if tag == "form":
            self._in_form = False
        elif tag == "textarea":
            self._textarea = None


class TestRoundTripThroughHttp(unittest.TestCase):
    """真实表单往返: 带顿号的真名不能变.

    **夹具是自建的**, 不抄线上库 —— 上游仓库不含 ``data/dddb.sqlite3``
    (它被 .gitignore 掉), 抄库的测试在上游跑不起来, 同步脚本会把整个文件
    删掉, 这条回归测试就永远进不了上游。
    """

    #: (key, 词条角色, 带顿号的完整人名) —— 与线上那 6 条同形
    CASES = (
        ("むすんで、ひらいて", "circle", "むすんで、ひらいて"),
        ("ししおー、uhei、chill", "artist", "ししおー、uhei、chill"),
        ("放課後、第二音楽室で。", "circle", "放課後、第二音楽室で。"),
        ("おいでませ、マンダーランド", "circle", "おいでませ、マンダーランド"),
    )

    @classmethod
    def setUpClass(cls) -> None:
        import dddb.db as db
        import dddb.public.auth as auth
        from dddb.public.site import build_site
        from dddb.public.users import UserStore
        from tests._tmp import temp_path

        from dddb.models import Album, Credit

        cls.tmp = temp_path("dunhao_")
        cls.db_path = str(Path(cls.tmp) / "dddb.sqlite3")
        cls.store = db.Store(cls.db_path)
        # 自建夹具: 每张专辑一条「名字本身带顿号」的词条
        cls.keys = []
        for title, role, name in cls.CASES:
            album = Album(
                title=title,
                title_original=title,
                circle=name if role == "circle" else "",
                artists=[name] if role == "artist" else [],
                release_date="2026-04-26",
                event="M3-2026春",
                credits=[Credit(name=name, role=role)],
            )
            album.key = album.compute_key()
            cls.store.upsert_album(album)
            cls.keys.append(album.key)
        users = str(Path(cls.tmp) / "public_users.sqlite3")
        UserStore(users)
        cls.site = build_site(
            None, root=cls.tmp, db_path=cls.db_path, users_db=users,
            sessions_db=str(Path(cls.tmp) / "public_sessions.sqlite3"),
            covers_dir=str(Path(cls.tmp) / "covers"))
        # 三个短路: 会话 / 同源 / CSRF —— 只测保存链路本身
        cls.site.sessions.state = lambda *a, **k: auth.AuthState(
            session=auth.Session(sid="t", user_id=31, role="superuser",
                                 username="ed1"),
            csrf_token="tok", csrf_binding="")
        cls.site.same_origin = lambda *a, **k: True
        cls.site.sessions.signer.check = lambda *a, **k: True

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _credits(self, key: str) -> list[tuple[str, str]]:
        payload = self.store.get_album(key).to_dict()
        return [(str(c.get("role") or ""), str(c.get("name") or ""))
                for c in (payload.get("credits") or [])
                if isinstance(c, dict)]

    def _artists(self, key: str) -> list[str]:
        payload = self.store.get_album(key).to_dict()
        return [str(one) for one in (payload.get("artists") or [])]

    def _post_edit(self, key: str) -> int:
        path = "/album/" + urllib.parse.quote(key, safe="") + "/edit"
        page = self.site.handle("GET", path)
        self.assertEqual(page.status, 200, path)
        parser = _FormParser()
        parser.feed(page.body.decode("utf-8", "replace"))
        body = urllib.parse.urlencode(parser.fields,
                                      encoding="utf-8").encode("utf-8")
        response = self.site.handle(
            "POST", path, body=body,
            headers={"Content-Type": "application/x-www-form-urlencoded",
                     "Origin": "https://x", "Host": "x"},
            client_ip="127.0.0.1")
        return response.status

    def test_dunhao_names_survive_round_trip(self) -> None:
        for key in self.keys:
            with self.subTest(key=key):
                before_c = self._credits(key)
                before_a = self._artists(key)
                status = self._post_edit(key)
                self.assertEqual(status, 303, "保存应当重定向")
                self.assertEqual(sorted(self._credits(key)), sorted(before_c),
                                 "词条不能因为顿号被劈开")
                self.assertEqual(self._artists(key), before_a,
                                 "艺人也必须原样")

    def test_idempotent_twice(self) -> None:
        key = self.keys[0]
        before = self._credits(key)
        self._post_edit(key)
        first = self._credits(key)
        self._post_edit(key)
        second = self._credits(key)
        self.assertEqual(first, before)
        self.assertEqual(second, before)

    def test_no_fragments_created(self) -> None:
        """保存后不能凭空多出「むすんで」「ひらいて」这种碎片."""
        key = self.keys[0]
        self._post_edit(key)
        role_names = self._credits(key)
        names = [name for _role, name in role_names]
        self.assertIn("むすんで、ひらいて", names)
        self.assertNotIn("むすんで", names)
        self.assertNotIn("ひらいて", names)
        self.assertEqual(len(role_names), 1, "一条词条不能变两条")


class TestVersion(unittest.TestCase):
    def test_public_js_bumped(self) -> None:
        text = (ROOT / "dddb/public/templates.py").read_text(encoding="utf-8")
        match = re.search(r"public\.js\?v=(\d+)", text)
        self.assertIsNotNone(match)
        self.assertGreaterEqual(int(match.group(1)), 83)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
