"""Synthetic trails only. No logged-in session, network requests, or private tracks."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_guide import build, render
from hiking import check_hike, hike_html, route_maps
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
            self.assertIn("路线图待核",html)
            self.assertNotIn("<svg",html)
            self.assertNotIn("两步路",html)
            self.assertNotIn("北向上",html)
            self.assertEqual(html.count("<li>"),12)
        self.h.update(mode="环线",track=self.line+[self.line[0]],marks=[0,2,4],stops=["甲","乙","丙"])
        self.assertIn("沿环线",hike_html(self.poi,online=False))

    def sketch(self):
        return dict(source="演示 & 测试", mode=self.h["mode"], basis=self.h["basis"],
                    stops=self.h["stops"], pins=[[0,90],[42,55],[63,0]],
                    lines=[["walk",[[0,90],[18,62],[42,55],[35,20],[63,0]]]],
                    labels={"1":"起点"}, offsets={"2":[12,-9]})

    def test_private_sketch_build_online_offline_and_no_script(self):
        sketch = self.sketch()
        sketch["lines"] += [["compare",[[0,90],[9,89],[42,55]]],["spur",[[42,55],[99,82]]]]
        sketch.update(legend="橙色原路返回，虚线仅对照", ret="到溪桥折返")
        self.plan.update(hike_evidence={"terrain":{"maps":{"林间步道":sketch}}, "raw":"PRIVATE-MAP"})
        with TemporaryDirectory() as folder:
            path = Path(folder)/"trip.json"
            for suffix, data in ((".json",self.trip),(".prep.json",self.prep),(".plan.json",self.plan)):
                path.with_suffix(suffix).write_text(json.dumps(data),encoding="utf-8")
            with patch("build_guide.browser_check"):
                outputs = build(path, local_only=True)
            page, flat = [f.read_text(encoding="utf-8") for f in outputs[:2]]
            check_pair(page,flat)
            # Live card, saved snapshot template and no-script fallback.
            for markup, copies in ((page,3),(flat,1)):
                self.assertEqual(markup.count('data-leg="walk"'),copies)
                for item in ("实走图概绘","演示 &amp; 测试",sketch["legend"],sketch["ret"],
                             'data-leg="spur"', 'stroke-dasharray="4 5"'):
                    self.assertIn(item,markup)
                for item in ("PRIVATE-MAP","hike_evidence","路线图待核",'"pins":'):
                    self.assertNotIn(item,markup)
        self.assertIn("路线图待核",hike_html(self.poi,online=False))

    def test_map_points_do_not_form_a_route_and_track_takes_priority(self):
        sketch = self.sketch()
        sketch["lines"][0][0] = "plan"
        with route_maps({self.h["title"]:sketch}):
            self.assertIn("步行规划",hike_html(self.poi,online=True))
            sketch["lines"] = []
            html = hike_html(self.poi,online=False)
            self.assertIn("景点方位",html)
            self.assertNotIn("data-leg",html)
            self.assertEqual(html.count("<g "),3)
            self.h.update(track=self.line,marks=[0,1,4])
            self.assertIn("轨迹简图",hike_html(self.poi,online=True))

    def test_mismatch_unsafe_sketch_or_unverified_connectors_block_build(self):
        m = self.sketch()
        for changes in (dict(mode="环线"),dict(stops=self.h["stops"][::-1]),dict(basis="别的路线"),
                        dict(source="<script>"),dict(labels={"1":"<svg>"}),dict(ret="cookie=private"),
                        dict(key="错误"),dict(offsets={"0":[2,3]}),dict(lines=[["plan",m["pins"]]]),
                        dict(pins=m["pins"][:-1]),dict(pins=[[0,90],[42,55],[float("nan"),0]]),
                        dict(lines=[["compare",m["pins"]]]),dict(raw="private"),
                        dict(lines=m["lines"]+[["spur",[[0,90],[4,5]]]])):
            with self.subTest(changes=changes), route_maps({"林间步道":dict(m,**changes)}):
                with self.assertRaises(ValueError):
                    hike_html(self.poi,online=True)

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

    def test_activity_specific_references_and_offline_content(self):
        six = "https://www.foooooot.com/trip.html?id=Demo_0123456789-"
        for cycling, url, name in [(False, six, "六只脚"), (False,self.url,"两步路"),
                                   (True, "https://www.imxingzhe.com/routes/123456", "行者"),
                                   (True, six, "六只脚")]:
            with self.subTest(cycling=cycling, name=name):
                if cycling and "ride" not in self.poi:
                    self.poi.update(type="outdoor_ride",ride=self.poi.pop("hike"))
                self.h["reference"] = dict(self.ref,url=url)
                self.prep["groups"][-2]["options"][1]["url"] = url
                validate_bundle(self.trip, self.prep, self.plan)
                md, page, flat = render(self.trip, prep=self.prep)
                check_pair(page,flat)
                for html in (md,page,flat):
                    self.assertIn(name + " · ",html)
                    self.assertIn("骑行路线" if cycling else "徒步路线",html)
                    self.assertIn(self.ref["reason"],html)
                self.assertIn('href="'+url+'"',page)
                self.assertIn(url,md)
                self.assertNotIn(url,flat)
                self.assertNotIn("<script",flat)

    def test_wrong_platform_ambiguous_and_unsafe_links(self):
        from trip_bundle import https
        xz = "https://www.imxingzhe.com/routes/123456"
        six = "https://www.foooooot.com/trip.html?id=Demo_0123456789-"
        for url in (six+"&token=hidden",six+"#foot",six+"?id=x",six.replace("id=","key="),
                    six.replace("trip.","foot."),six.replace("Demo","%2FD"),six.replace("www.","user@www."),
                    six.replace("Demo","\nDemo"),six.replace("com/","com:443/"),
                    xz+"?share=private",xz+"/../search",xz.replace("123456","nearby"),xz+"#x",
                    self.url+"?access=private","https://foooooot.com/", "https://www.2bulu.com/user"):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    https(url)
                with self.assertRaises(ValueError):
                    check_hike(dict(self.poi,hike=dict(self.h,reference=dict(self.ref,url=url))))
        for item in [dict(self.poi,ride=self.h),dict(type="outdoor_ride"),dict(type="outdoor_ride",ride=self.h,hike=self.h),
                     dict(type="outdoor_ride",ride=dict(self.h,bulu=self.ref)),
                     dict(type="outdoor_ride",ride=dict(self.h,reference=self.ref)),
                     dict(type="hike",hike=dict(self.h,reference=dict(self.ref,url=xz))),
                     dict(type="hike",hike=dict(self.h,reference=self.ref,bulu=self.ref))]:
            with self.assertRaises(ValueError):
                check_hike(item)

    def test_cycling_sketch_and_real_track_stay_distinct(self):
        self.poi.update(type="outdoor_ride",ride=self.poi.pop("hike"))
        sketch=self.sketch()
        with route_maps({self.h["title"]:sketch}):
            for kind in ("walk","plan"):
                sketch["lines"][0][0]=kind
                with self.assertRaises(ValueError):
                    hike_html(self.poi,online=True)
            for kind,label in [("ride","实骑图概绘"),("cycle_plan","骑行规划")]:
                sketch["lines"][0][0]=kind
                for online in [True,False]:
                    self.assertIn(label,hike_html(self.poi,online=online))
            sketch["lines"]=[]
            self.assertIn("骑行路段待核",hike_html(self.poi,online=True))
            self.h.update(track=self.line,marks=[0,1,4])
            self.assertIn("实骑轨迹简图",hike_html(self.poi,online=False))
        self.trip["rechecks"]=[dict(item=kind,category=kind,status="verified",checked_at="2027-01-01",
                                     recheck_at="2027-04-01",source="official",source_ref="https://example.org/")
                               for kind in ("transport","opening","price")]
        self.assertIn("weather",str(check_v12(self.trip)["errors"]))

    def test_local_commute_is_not_a_route_card(self):
        self.assertEqual(hike_html(dict(type="biking"),online=True),"")
