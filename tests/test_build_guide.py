"""Render real outputs offline. All inputs and destinations stay under a temporary project."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from build_guide import build, render
from check_plan import check, verify_outputs
from render_checklist import checklist, trip_key
from render_offline import nav
from validate import check_v13, check_v8
import add_hotel_legs


class BuiltInGuideTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"trip.json"
        self.plan = self.path.with_suffix(".plan.json")
        self.trip = json.loads((ROOT/"examples/chengdu-2026-09-18.json").read_text())
        self.trip.update(trip_id="test-a", checklist=["验票前核对入园日期"], deleted=[{"item":"撤销旧行程"}])
        self.trip["days"][0].update(checklist=["柜台取行李"],carry=["保温杯"],guide={
            "tips":["今天的独立提示"],"links":[{"title":"公开原帖","url":"https://www.xiaohongshu.com/explore/0123456789abcdef01234567"}]})
        self.work = dict(trip_id="test-a",kind="private_plan",pending_decisions=[],review_evidence=["私有选店材料"],
                         stay_choices=[{"in":"2026-09-18","out":"2026-09-20","basis":"selected",
                                        "name":self.trip["hotel"]["name"]}])
        self.save()

    def save(self):
        self.path.write_text(json.dumps(self.trip))
        self.plan.write_text(json.dumps(self.work))

    def run_build(self):
        return build(self.path,as_of="2026-08-24",manual_qa=True)

    def test_two_outputs_and_rebuild(self):
        paths = self.run_build()
        self.assertEqual([p.name for p in paths],["trip.html","offline_flat.html"])
        self.assertFalse(self.path.with_suffix(".md").exists())
        page, flat = [p.read_text() for p in paths]
        exported = build(self.path,as_of="2026-08-24",manual_qa=True,markdown=True)
        self.assertEqual(exported[-1].name, "trip.md")
        md = exported[-1].read_text()
        for out in (md,page,flat):
            for value in ("今天的独立提示","公开原帖"):
                self.assertIn(value,out)
            self.assertNotIn("私有选店材料",out)
            self.assertNotIn("撤销旧行程",out)
        self.assertEqual(verify_outputs(self.trip,page,md),[])
        self.assertIn("柜台取行李",page)
        self.assertEqual(page.count('class="zx-card"'),2)
        self.assertEqual(flat.count('class="tl"'),11)
        self.assertNotIn("柜台取行李",flat)
        self.assertIn("随身 · 保温杯",flat)
        self.assertNotIn("https://www.xiaohongshu.com",flat)
        for output in (page,md):
            self.assertIn("https://www.xiaohongshu.com/explore/0123456789abcdef01234567",output)
        for bad in ("<script","<details","<input","预订与办理","tripData"):
            self.assertNotIn(bad,flat)
        del self.trip["days"][0]["guide"]
        self.save()
        for p in self.run_build():
            self.assertNotIn("今天的独立提示",p.read_text())
        self.assertEqual(self.path.with_suffix(".md").read_text(), md)
        self.assertEqual(next(self.path.parent.glob("_history/*/trip.html")).read_text(),page)

    def test_pending_and_bad_data_never_replace_outputs(self):
        self.path.with_suffix(".html").write_text("原版")
        self.work["pending_decisions"]=["酒店待选"]
        self.save()
        with self.assertRaises(ValueError):
            self.run_build()
        self.work["pending_decisions"]=[]
        self.trip["days"][0]["pois"][0].pop("lng")
        self.save()
        with self.assertRaises(ValueError):
            self.run_build()
        self.assertEqual(self.path.with_suffix(".html").read_text(),"原版")
        self.assertFalse((self.path.parent/"offline_flat.html").exists())

    def test_isolated_trip_state_and_design(self):
        other = copy.deepcopy(self.trip)
        other["city"] = "另一座城"
        self.assertNotEqual(trip_key(self.trip),trip_key(other))
        other["trip_id"]="test-b"
        self.assertIn("trip_id",str(check(other,self.work)))
        self.path.with_suffix(".design.json").write_text('{"trip_id":"test-b","paper":"#fffafa"}')
        with self.assertRaisesRegex(ValueError,"trip_id"):
            self.run_build()
        self.path.with_suffix(".design.json").write_text('{"trip_id":"test-a","paper":"#fffafa"}')
        for html in self.run_build():
            self.assertIn("--cover-paper:#fffafa",html.read_text())

    def test_new_trip_has_no_old_fallbacks(self):
        trip = {"trip_name":"临时骑行","city":"甲地","date_range":"2027-05-01","days":[
            dict(day=1,date="2027-05-01",pois=[dict(idx=1,time="11:00",name="起点",lng=112,lat=31)])]}
        for out in render(trip):
            for text in ("河南","成都","春熙路","郑州","今天的独立提示","116.397","xiamenferry","zxv3-master"):
                self.assertNotIn(text,out)
        self.assertNotIn('<details class="zx-xhs"',render(trip)[1])
        self.assertEqual(check_v13(trip,trip["days"])["status"],"✅")
        self.assertEqual(check_v8(trip["days"],trip)["status"],"✅")

    def test_branches_and_missing_coordinates(self):
        a = nav(dict(name="同名店（甲店）",lng=113,lat=30))
        b = nav(dict(name="同名店（乙店）",lng=114,lat=31))
        self.assertIn("113.0,30.0",a)
        self.assertIn("114.0,31.0",b)
        self.assertEqual(nav(dict(name="同名店")),"")
        with self.assertRaises(ValueError):
            nav(dict(name="甲站"),required=True)

    def test_no_signature_or_untrusted_link(self):
        link = self.trip["days"][0]["guide"]["links"][0]
        for url in ["javascript:alert(1)","https://xiaohongshu.com.other.invalid/explore/a",
                    "https://xiaohongshu.com/explore/a?xsec_token=private"]:
            link["url"]=url
            with self.assertRaises(ValueError):
                render(self.trip)

    def test_markup_and_tokens_stay_data(self):
        self.trip["days"][0]["carry"]=["<script>throw 3</script> {{CITY}}"]
        self.trip["days"][0]["guide"]["tips"]=["</template><img onerror=alert(1)>"]
        md, page, flat = render(self.trip)
        self.assertFalse(verify_outputs(self.trip,page,md))
        self.assertIn("&lt;script&gt;throw 3&lt;/script&gt; {{CITY}}",page)
        for out in (page,flat):
            self.assertNotIn("<img onerror",out)

    def test_daily_action_excludes_departure(self):
        p = self.trip["days"][0]["pois"][0]
        p.update(service_no="G888",depart_time="16:05",next_mode="train")
        self.assertNotIn("G888",str(list(checklist(self.trip))))
        p["depart_time"]="16:30"
        items=str(list(checklist(self.trip)))
        self.assertNotIn("G888",items)
        self.assertIn("保温杯",items)
        self.assertNotIn("16:05",items)

    def test_demo_prices_never_reach_final(self):
        from seed_prices import seed_trip
        from validate import check_v10
        demo = seed_trip({"days":[{"day":1,"pois":[]}],"prebook":[{"item":"接驳","note":"15:35 到达"}]},1)
        self.assertNotIn("hotel",demo)
        self.assertNotIn("price",demo["prebook"][0])
        self.assertEqual(check_v10(demo)["status"],"❌")

    def test_no_default_passenger_count_or_stale_previous_day(self):
        trip = dict(hotel={"lng":110,"lat":30},days=[
            dict(day=1,pois=[dict(idx=1,lng=111,lat=30)]),
            dict(day=2,pois=[],transports=[dict(from_idx=0,to_idx=1)])])
        with self.assertRaises(ValueError):
            add_hotel_legs.add_legs(trip,"")
        trip["party_size"]=1
        with patch.object(add_hotel_legs,"amap_direction") as mock:
            self.assertEqual(add_hotel_legs.repair_hotel_legs(trip,""),0)
            mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()
