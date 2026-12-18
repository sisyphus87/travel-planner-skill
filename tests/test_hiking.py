"""Synthetic trails only. No logged-in session, network requests, or private tracks."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_guide import render
from hiking import check_hike, hike_html
from publish_pages import check_pair
from trip_bundle import validate_bundle
from validate import check_v0, check_v12


class Hiking(unittest.TestCase):
    def setUp(self):
        self.trip, self.prep = [json.loads((ROOT/"examples/paired"/name).read_text(encoding="utf-8"))
                                for name in ("trip.json", "trip.prep.json")]
        self.poi = self.trip["days"][1]["variants"][0]["pois"][0]
        self.h = self.poi["hike"]
        self.plan = dict(kind="private_plan", trip_id=self.trip["trip_id"])
        self.url = "https://www.2bulu.com/track/t-Test%252Babc%252Fdef%253D.htm"
        self.ref = dict(title="虚构路线 & 标注", url=self.url, reason="只参考去程，出口不同。")
        self.line = [[120,30],[120.001,30.001],[120.02,30.02],[120.03,30.01],[120.04,30.015]]

    def test_variant_with_track_reference_and_no_network_offline(self):
        self.h.update(track=self.line, marks=[0,1,4], bulu=self.ref)
        validate_bundle(self.trip, self.prep, self.plan)
        md, page, flat = render(self.trip, prep=self.prep)
        check_pair(page,flat)
        self.assertIn('id="hike-d2-p1-B"',page)
        self.assertNotIn('id="hike-d2-p1-A"',page)
        self.assertIn('href="'+self.url+'"',page)
        self.assertIn(self.url,md)
        self.assertIn("步道口 → 溪桥 → 观景台",md)
        self.assertNotIn("2bulu.com",flat)
        self.assertNotIn("<script",flat)
        self.assertEqual(flat.count('<figure class="hike">'),1)
        for html in (flat,page):
            for fragment in ("轨迹简图","虚构路线 &amp; 标注",self.ref["reason"],"原路回起点"):
                self.assertIn(fragment,html)

    def test_no_track_or_no_reference_needed(self):
        for mode in ("环线", "穿越", "往返"):
            self.h.update(mode=mode,stops=[str(i) for i in range(12)])
            html = hike_html(self.poi, online=True)
            self.assertIn("节点示意",html)
            self.assertNotIn("两步路",html)
            self.assertNotIn("北向上",html)
            self.assertEqual(html.count("<li>"),12)
        self.h.update(mode="环线",track=self.line+[self.line[0]],marks=[0,2,4],stops=["甲","乙","丙"])
        self.assertIn("沿环线",hike_html(self.poi,online=False))

    def test_missing_or_unsafe_variant_does_not_ship(self):
        self.poi.pop("hike")
        self.assertIn("徒步",str(check_v0(self.trip)["errors"]))
        with self.assertRaisesRegex(ValueError, "徒步"):
            validate_bundle(self.trip,self.prep,self.plan)
        for url in (self.url+"?token=secret",self.url+"#comment", "javascript:bad",
                    self.url.replace("com/","com.evil/"),self.url.replace("www.","user@"),
                    self.url.replace("Test","%0A"), "https://www.2bulu.com/track/search.htm"):
            self.poi["hike"] = dict(self.h,bulu=dict(self.ref,url=url))
            with self.subTest(url=url), self.assertRaisesRegex(ValueError,"两步路"):
                validate_bundle(self.trip,self.prep,self.plan)

    def test_weather_review_includes_hiking_alternative(self):
        self.trip["rechecks"] = [
            dict(item=kind,category=kind,status="verified",checked_at="2027-01-01",
                 recheck_at="2027-04-01",source="official",source_ref="https://example.org/")
            for kind in ("transport","opening","price")
        ]
        self.assertIn("weather",str(check_v12(self.trip)["errors"]))
        self.trip["days"][1].pop("variants")
        self.assertNotIn("weather",str(check_v12(self.trip).get("errors")))

    def test_no_untrusted_markup_malformed_track_or_private_extra_fields(self):
        for changes in (dict(basis="<script>"),dict(gpx="/private/raw.gpx"),dict(bulu=dict(self.ref,cookie="x")),
                        dict(marks=[0,2,4]),dict(track=self.line),dict(stops=["A","A"]),
                        dict(track=self.line,marks=[0,1,3]),dict(track=self.line,marks=[0,True,4]),
                        dict(track=self.line,marks=[0,0,4]),dict(track=self.line,marks=[0,3,4],mode="环线"),
                        dict(track=self.line+[self.line[-1]],marks=[0,2,5]),
                        dict(track=self.line+[[120,30,99]],marks=[0,1,5]),
                        dict(track=[[30,120]]*6,marks=[0,1,5])):
            with self.subTest(fields=changes.keys()), self.assertRaises(ValueError):
                check_hike(dict(self.poi,hike=dict(deepcopy(self.h),**changes)))
