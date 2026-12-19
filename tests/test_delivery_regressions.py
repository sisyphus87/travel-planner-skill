"""Anonymous examples of the delivery audit failures. No live accounts or publishing."""
from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
import add_hotel_legs as legs
import build_guide as guide
import compare_guides as compare
import guide_preview
import publish_pages as pages
from render_checklist import actions
from trip_bundle import other_routes, validate_bundle
from validate import check_v10


def sample():
    trip,prep = [json.loads((ROOT/"examples/paired"/name).read_text()) for name in ("trip.json","trip.prep.json")]
    return trip,prep,dict(kind="private_plan",trip_id=trip["trip_id"],pending_decisions=[])


class Pricing(unittest.TestCase):
    def test_amap_no_invented_fare(self):
        for mode in ("transit","driving","biking"):
            self.assertEqual(legs.fare_fields({"mode":mode},4),{"fare_pending":True})
            self.assertIn("待核", legs.leg_description("evening",mode,15,"东门","酒店",{"mode":mode}))
        self.assertEqual(legs.build_fare("walking",2,{})["unit"],"free")
        self.assertEqual(legs.build_fare("transit",4,{"fare_per_person":3})["total_max"],12)
        self.assertEqual(legs.build_fare("driving",4,{"fare_fixed":18})["total_max"],18)
        t={"party_size":4,"days":[{"day":1,"transports":[dict(fare_pending=True,description="车费待核")]}]}
        self.assertEqual(check_v10(t)["status"],"✅")
        t["days"][0]["transports"][0]["fare"]={"min":30}
        self.assertEqual(check_v10(t)["status"],"❌")

    def test_all_categories_once_and_both_bounds(self):
        fee=dict(source="official-site",unit="fixed",min=100,max=100,cost_id="entry")
        ticket=dict(fee,cost_id="rail",min=500,max=550)
        t=dict(party_size=1,days=[dict(day=1,pois=[dict(idx=1,price=fee)])],
               prebook=[dict(item="去程动车",price=ticket),dict(item="入场",price=fee)],
               budget_summary=dict(total_min=600,total_max=650))
        self.assertEqual(check_v10(t)["status"],"✅")
        t["prebook"][0]["item"]="改名不影响费用"
        self.assertEqual(check_v10(t)["status"],"✅")
        t["budget_summary"]["total_max"]=99999
        self.assertIn("total_max",check_v10(t)["note"])
        t["prebook"][1]["price"]=dict(fee,min=200,max=200)
        self.assertIn("同一消费",check_v10(t)["note"])

    def test_forbidden_prices(self):
        for field in ("hotel","prebook"):
            item={"price":{"source":"demo-estimate","unit":"fixed","min":50}}
            t={"party_size":1,field:item if field=="hotel" else [item]}
            self.assertEqual(check_v10(t)["status"],"❌")

    def test_identified_slot_is_counted_once(self):
        price=dict(source="official-site",unit="fixed",min=100,cost_id="entry")
        poi=dict(idx=1,price=price,slot_costs=[dict(label="入场",price=price),
            dict(label="讲解",price=dict(price,cost_id="tour",min=50))])
        t=dict(party_size=1,days=[dict(day=1,pois=[poi])],budget_summary=dict(total_min=150,total_max=150))
        self.assertEqual(check_v10(t)["status"],"✅")


class SharedData(unittest.TestCase):
    def test_unrecognized_nested_fields_rejected_before_render(self):
        for location in ("trip","poi","alternate","label"):
            t,p,w=sample()
            dest={"trip":t,"poi":t["days"][0]["pois"][0],"alternate":t["days"][1]["variants"][0],
                  "label":t["days"][1]}[location]
            if location=="label":
                dest["carry"]=[{"personalMemo":"local-only"}]
            else:
                dest["personalMemo"]="local-only"
            with self.assertRaises(ValueError):
                validate_bundle(t,p,w)
            with self.assertRaises(ValueError):
                guide.render(t,prep=p,markdown=False)

    def test_no_unrelated_booking_and_no_double_task(self):
        t,p,w=sample()
        b=dict(day=1,item="去程车票",deadline="提前一天",status="not_booked",group="arrival",choice="train")
        t["prebook"]=[b]
        self.assertEqual(actions(t,t["days"][0]),["预订 · 提前买去程车票"])
        b["status"]="booked"
        proof=dict(group="room",choice="inn",use_date="2027-04-03",evidence="已核对")
        w["bookings"]=[proof]
        with self.assertRaisesRegex(ValueError,"预订依据"):
            validate_bundle(t,p,w)
        proof.update(group="arrival",choice="train")
        self.assertEqual(actions(t,t["days"][0]),[])
        validate_bundle(t,p,w)
        b["legs"]=[dict(day=1,service_no="G100")]
        with self.assertRaisesRegex(ValueError,"班次"):
            validate_bundle(t,p,w)
        proof["service_nos"]=["G100"]
        validate_bundle(t,p,w)
        t["prebook"].append(deepcopy(b))
        with self.assertRaises(ValueError):
            validate_bundle(t,p,w)

    def test_calendar_and_price_scope(self):
        t,p,w=sample()
        p["events"][0].update(use_date="2027-04-04",lead_days=15)
        with self.assertRaisesRegex(ValueError,"使用日"):
            validate_bundle(t,p,w)
        t,p,w=sample()
        p["groups"][0]["options"][0]["source"]="demo-estimate"
        with self.assertRaisesRegex(ValueError,"真实来源"):
            validate_bundle(t,p,w)
        t,p,w=sample()
        t.pop("example")
        with self.assertRaisesRegex(ValueError,"真实来源"):
            validate_bundle(t,p,w)

    def test_booking_only_completes_the_selected_branch(self):
        t=dict(edition="initial",prebook=[dict(group="rail",choice="A",status="booked")])
        day=dict(day=1,choice_id="rail",variant_id="A",reservations=["买车票"],reservation_groups=[["rail"]])
        self.assertEqual(actions(t,day),[])
        self.assertEqual(actions(t,dict(day,variant_id="B")),["预订 · 买车票"])

    def test_cross_midnight_and_conditional_sales(self):
        t,p,w=sample()
        g=p["groups"][0]
        g.update(end_date="2027-04-04")
        g["options"].append(dict(id="later",title="晚一天走",detail="备选"))
        t["prebook"]=[dict(group="arrival",choice="train",day=1,legs=[
            dict(day=1,arrival_day=2,service_no="D100"),dict(day=2,service_no="G200")]),
            dict(group="arrival",choice="later",day=2,service_no="G300")]
        ev=p["events"][0]
        with self.assertRaisesRegex(ValueError,"实际分段"):
            validate_bundle(t,p,w)
        ev.update(when={"arrival":["train"]},leg_index=1)
        validate_bundle(t,p,w)
        ev["leg_index"]=2
        with self.assertRaisesRegex(ValueError,"段号"):
            validate_bundle(t,p,w)
        ev.update(use_date="2027-04-04",lead_days=15)
        validate_bundle(t,p,w)
        t["prebook"][0]["legs"][1]["day"]=1
        with self.assertRaisesRegex(ValueError,"顺序"):
            validate_bundle(t,p,w)
        t,p,w=sample()
        p["events"][1]["when"]={"route":["B"]}
        with self.assertRaisesRegex(ValueError,"适用方案"):
            validate_bundle(t,p,w)

    def test_reuse_guard(self):
        _,p,_=sample()
        new=deepcopy(p)
        new["intro"]="只修改说明"
        with self.assertRaisesRegex(pages.PublicationError,"revision"):
            pages.check_upgrade(p,new)
        new["revision"]="r2"
        pages.check_upgrade(p,new)
        for edit in [lambda x:x["groups"][0].update(use_date="2027-04-04"),
                     lambda x:x["groups"][0]["options"][0].update(service_no="D203"),
                     lambda x:x["groups"][1]["options"][0].update(title="异地新酒店"),
                     lambda x:x["packing"][0]["items"][0].update(text="新装备"),
                     lambda x:x["events"][0].update(time="10:30")]:
            copy=deepcopy(new)
            edit(copy)
            with self.assertRaises(pages.PublicationError):
                pages.check_upgrade(p,copy)
        new["groups"][0]["options"][0].update(id="different",service_no="D203")
        pages.check_upgrade(p,new)

    def test_adjacent_and_conditional_pairs_only(self):
        def d(i):
            base=dict(day=i,choice_id="g"+str(i),variant_id="A")
            return dict(base,variants=[dict(base,variant_id="B")])
        t={"days":[d(1),d(2),{"day":3},d(4)]}
        self.assertEqual(len(list(other_routes(t))),4)
        p={"groups":[dict(id=g) for g in ("g1","g2","g4")],
           "events":[dict(id="rain",when={"g1":["B"],"g4":["B"]})]}
        routes={k:route for k,_,route in other_routes(t,p)}
        self.assertIn("g1+g4",routes)
        self.assertNotIn("g2+g4",routes)
        self.assertEqual([d.get("variant_id") for d in routes["g1+g4"]["days"]],["B","A",None,"B"])


class LocalDelivery(unittest.TestCase):
    def setUp(self):
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name).resolve()
        self.path=self.fixture("a")
        self.addCleanup(guide_preview.discard,self.path)

    def fixture(self, name):
        src=self.root/name
        src.mkdir()
        t,p,w=sample()
        t.pop("example")
        w.update(research_scope="rebuild",scope_reason="隔离测试已有成品的预览与重建")
        for g in p["groups"]:
            for o in g["options"]:
                for field in ("low","high","source"):
                    o.pop(field,None)
        for o in (t,p,w):
            o["trip_id"]="route-"+name
        t["days"][0]["pois"][0]["note"]="江畔"
        for filename,obj in zip(("trip.json","trip.prep.json","trip.plan.json"),(t,p,w)):
            (src/filename).write_text(json.dumps(obj))
        return src/"trip.json"

    @patch.object(pages,"settings",return_value={"branch":"main"})
    @patch.object(pages,"publish")
    @patch.object(guide,"browser_check")
    def test_preview_reuse_and_invalidations(self,qa,send,settings):
        dst=self.path.with_suffix(".html")
        dst.write_text("old")
        self.assertEqual(guide.build(self.path,dry_run=True),[])
        self.assertEqual(dst.read_text(),"old")
        self.assertFalse((dst.parent/"_history").exists())
        self.assertEqual(qa.call_count,1)
        with patch.object(guide,"render",side_effect=AssertionError("duplicate render")):
            guide.build(self.path)
        self.assertEqual(qa.call_count,1)
        self.assertEqual(send.call_args_list[0].args[1:3],send.call_args_list[1].args[1:3])
        guide.build(self.path,dry_run=True)
        self.path.write_text(self.path.read_text()+" ")
        guide.build(self.path)
        self.assertEqual(qa.call_count,3)
        guide.build(self.path,dry_run=True)
        guide_preview.location(self.path).write_text("corrupt")
        guide.build(self.path)
        self.assertEqual(qa.call_count,5)

    @patch.object(pages,"settings",return_value={"branch":"main"})
    @patch.object(pages,"publish")
    @patch.object(guide,"browser_check")
    def test_reviewed_needs_all_four_identical_files(self,qa,send,settings):
        outputs=guide.build(self.path,manual_qa=True)
        send.assert_not_called()
        guide.build(self.path,reviewed=True)
        self.assertEqual(len(send.call_args.kwargs["prep_pair"]),2)
        for path in outputs:
            original=path.read_bytes()
            path.write_bytes(original+b"changed")
            with self.assertRaisesRegex(ValueError,"手验文件"):
                guide.build(self.path,reviewed=True)
            path.write_bytes(original)
        qa.assert_not_called()
        send.assert_called_once()

    def test_paired_archive_and_wrong_revision(self):
        second=self.fixture("b")
        for src in (self.path,second):
            guide.build(src,manual_qa=True)
        spec=self.root/"manifest.json"
        spec.write_text(json.dumps(dict(comparison_id="group",title="出行选择",
                                        routes=[dict(trip=name+"/trip.json") for name in ("a","b")])))
        out=self.root/"index.html"
        archive=self.root/"bundle.zip"
        def load():
            return compare.load_manifest(spec,out,include_offline=True)
        comp=load()
        compare.install_outputs(out,comp,compare.render(comp),archive)
        with ZipFile(archive) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(len(z.namelist()),4)
            self.assertEqual(sum("行前准备" in n for n in z.namelist()),2)
        bad=self.path.parent/"prepare_offline.html"
        bad.write_text(bad.read_text().replace("江畔一晚","过期"))
        with self.assertRaises(ValueError):
            load()
        t=json.loads(second.read_text())
        with self.assertRaises(ValueError):
            compare.compare_identity(t,dict(t,revision="r99"))
