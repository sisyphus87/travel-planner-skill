from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class TemplateStaticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.html = (ROOT / "assets" / "template.html").read_text(encoding="utf-8")
        cls.map_js = (ROOT / "assets" / "map.js").read_text(encoding="utf-8")

    def test_map_key_is_not_read_from_url(self) -> None:
        self.assertNotIn("URLSearchParams(location.search).get('k')", self.html + self.map_js)
        self.assertNotIn('URLSearchParams(location.search).get("k")', self.html + self.map_js)
        self.assertIn("localStorage.getItem('amap_web_key')", self.html + self.map_js)

    def test_no_hardcoded_flight_route_fallback(self) -> None:
        self.assertNotIn("xmn-sha", self.html.lower())
        self.assertNotIn("sha-xmn", self.html.lower())

    def test_ctrip_cn_is_not_treated_as_foreign(self) -> None:
        self.assertIn("host === 'ctrip.com'", self.html)
        self.assertIn("host.endsWith('.ctrip.com')", self.html)

    def test_trip_data_markers_exist(self) -> None:
        self.assertEqual(self.html.count("// TRIP_DATA_START"), 1)
        self.assertEqual(self.html.count("// TRIP_DATA_END"), 1)

    def test_dynamic_html_escapes_identifiers_and_numbers(self) -> None:
        for fragment in (
            "Day ${esc(d.day)}",
            '${esc(slotNum)}.',
            '${esc(c.duration_min)}',
            '${esc(slotId)}',
        ):
            self.assertIn(fragment, self.html)

    def test_operational_sections_are_rendered(self) -> None:
        for fragment in (
            'id="safety-section"',
            'id="recheck-section"',
            'id="source-coverage-section"',
            "const rawPlanB",
            "renderOperationalLists()",
            "coverageStatusMap",
            "priorityMap",
            "statusMap",
        ):
            self.assertIn(fragment, self.html)

    def test_footer_does_not_claim_fixed_source_tools(self) -> None:
        self.assertNotIn("数据来源：高德 MCP / 小红书 MCP", self.html)
        self.assertNotIn("行程以当天开放、票面时间和实际路况为准", self.html)
        self.assertNotIn("按现场指引", (ROOT / "assets" / "reading.js").read_text(encoding="utf-8"))

    def test_template_comments_do_not_describe_obsolete_pipeline(self) -> None:
        for fragment in ("AI 在 Step 7", "嵌入完整 7 条规则结果", "AI 作弊也挡不住"):
            self.assertNotIn(fragment, self.html)


if __name__ == "__main__":
    unittest.main()
