from pathlib import Path
import sys
import unittest
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from render_html import inject_trip_data
from style_guide import style_guide
from check_plan import verify_outputs


class GuideStyleTests(unittest.TestCase):
    def test_single_file_and_data(self):
        template = (ROOT / "assets/template.html").read_text(encoding="utf-8")
        trip = {"trip_name": "山水（甲地·乙地·丙地）", "days": [], "city": "甲地·乙地·丙地·丁地"}
        page = inject_trip_data(template, trip)
        self.assertEqual(verify_outputs(trip, page), [])
        self.assertIn('class="guide-subtitle"', page)
        self.assertIn('class="guide-area"', page)
        self.assertNotIn('href="guide.css"', page)
        self.assertNotIn('url("landscape.svg")', page)
        self.assertEqual(page.count("data:image/svg+xml;base64,"), 1)
        ElementTree.parse(ROOT / "assets/landscape.svg")
        self.assertEqual(style_guide(page), page)

    def test_legacy_and_project_components(self):
        widgets = '<input type="checkbox"><details><summary>攻略</summary></details>'
        page = ('<head><style id="zx-force-light">legacy</style>'
                '<style id="zx-light">legacy</style><style>.custom{color:red}</style>'
                '</head><body>' + widgets + '<script>run();</script></body>')
        out = style_guide(page)
        self.assertIn(widgets + '<script>run();</script>', out)
        self.assertIn('<style>.custom{color:red}</style>', out)
        self.assertNotIn('legacy</style>', out)
        self.assertEqual(style_guide(out), out)

    def test_static_stays_static(self):
        link = '<a href="https://uri.amap.com/navigation?to=1,2">导航</a>'
        page = '<head></head><body><main><h1>出游</h1><div class="meta">一日</div>' + link + '</main></body>'
        out = style_guide(page)
        self.assertEqual(style_guide(out), out)
        self.assertIn(link, out)
        self.assertNotIn("<script", out)
        self.assertNotIn("<details", out)
        self.assertEqual(out.count('<header class="hero">'), 1)
