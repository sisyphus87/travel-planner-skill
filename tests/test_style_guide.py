from pathlib import Path
import sys
import unittest
import tempfile
import json
import base64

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
        self.assertNotIn("data:image/svg+xml;base64,", page)
        self.assertIn("--cover-height:0px", page)
        self.assertEqual(style_guide(page), page)

    def test_per_trip_design_and_reset(self):
        template = (ROOT / "assets/template.html").read_text()
        trip = {"trip_name": "一次骑行", "days": []}
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "trip.design.json"
            art = b'<svg xmlns="http://www.w3.org/2000/svg"><circle r="4"/></svg>'
            (f.parent / "ride.svg").write_bytes(art)
            f.write_text(json.dumps({"art": "ride.svg", "layout": "band", "accent":"#153a5e"}))
            page = inject_trip_data(template, trip, f)
            self.assertIn(base64.b64encode(art).decode(), page)
            self.assertIn("--accent:#153a5e", page)
            self.assertEqual(verify_outputs(trip, page), [])
            self.assertEqual(style_guide(page), page)
            f.write_text("{}")
            self.assertEqual(style_guide(page, f), inject_trip_data(template, trip))

    def test_no_unreadable_or_external_cover(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "design.json"
            for config in ({"ink":"#eeeeee"}, {"accent":"red"}, {"art":"../cookie"},
                           {"art":"https://example.org/foo"}, {"art":"missing.svg"}):
                f.write_text(json.dumps(config))
                with self.assertRaises(ValueError):
                    style_guide("<head></head><body></body>", f)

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
