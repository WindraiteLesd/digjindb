"""用户 m21537: 活动类型复选框样式优化(药丸式开关)."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from dddb.public import templates as T

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "dddb/public/static/public.css").read_text(encoding="utf-8")


def _rule(selector: str) -> str:
    """取 CSS 里第一条匹配该选择器的规则体."""
    match = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", CSS)
    return match.group(1) if match else ""


class TestActivityCheckboxStyle(unittest.TestCase):
    def test_pill_shape(self) -> None:
        body = _rule(".activity-field .check-opt")
        self.assertIn("border-radius: 999px", body)
        self.assertIn("white-space: nowrap", body)
        self.assertIn("padding:", body)

    def test_custom_checkbox_not_native(self) -> None:
        body = _rule('.activity-field .check-opt input[type="checkbox"]')
        self.assertIn("appearance: none", body)
        self.assertIn("width: 15px", body)
        # 勾上之后自己画对勾
        self.assertIn(":checked::after", CSS)
        self.assertIn("rotate(45deg)", CSS)

    def test_checked_state_highlights(self) -> None:
        self.assertIn(':has(input[type="checkbox"]:checked)', CSS)
        self.assertIn("var(--accent-soft)", CSS)

    def test_mobile_tighter(self) -> None:
        # 文件里有多段 820px 查询, 逐段找含活动类型的那一块
        blocks = CSS.split("@media (max-width: 820px) {")[1:]
        self.assertTrue(
            any(".activity-field .check-opt" in block for block in blocks),
            "窄屏应有一条收紧活动类型药丸的规则")

    def test_picker_still_renders_four_boxes(self) -> None:
        html = T.activity_picker("touhou")
        self.assertEqual(4, html.count('type="checkbox"'))
        self.assertIn('value="touhou" checked', html)
        self.assertIn('name="activity_other"', html)
        self.assertIn('class="check-opt is-other"', html)


class TestVersionBumped(unittest.TestCase):
    def test_css_version(self) -> None:
        tpl = (ROOT / "dddb/public/templates.py").read_text(encoding="utf-8")
        css = int(re.search(r"public\.css\?v=(\d+)", tpl).group(1))
        self.assertGreaterEqual(css, 94)


if __name__ == "__main__":
    unittest.main()
