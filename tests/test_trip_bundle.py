"""End-to-end paired delivery from anonymous files only. Never contact a live provider."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_guide import build, render
from check_plan import check_day, check_stays, page_data, public_only
import publish_pages as pages
from rail_sales import sale
from render_checklist import actions
from review_feedback import review
from trip_bundle import other_routes, render_preparation, validate_bundle
from validate import check_v2, check_v13


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def inputs():
    root = ROOT/"examples/paired"
    trip = read(root/"trip.json")
    prep = read(root/"trip.prep.json")
    plan = dict(kind="private_plan", trip_id=trip["trip_id"], pending_decisions=["住宿"],
                review_evidence=["仅工作文件可见的评价"], stay_choices=[])
    return trip, prep, plan


def handoff(prep):
    return dict(format="travel-feedback/1", trip_id=prep["trip_id"], revision=prep["revision"],
                exported="2027-03-11T10:00:00Z", feedback="实际条件另见备注", handled=["rail"],
                records=[dict(id=g["id"], choice="", title=g["title"], selected_title="",
                              active=True, status="pending", note="") for g in prep["groups"]],
                answers=[dict(id=q["id"],title=q["title"],text="") for q in prep["questions"]])


class Bundle(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.path = self.work/"trip.json"
        self.trip, self.prep, self.plan = inputs()

    def save(self):
        for suffix, data in ((".json",self.trip),(".prep.json",self.prep),(".plan.json",self.plan)):
            self.path.with_suffix(suffix).write_text(json.dumps(data), encoding="utf-8")

    def local(self):
        self.save()
        return build(self.path, local_only=True, manual_qa=True, as_of="2026-08-24")

    def test_unanswered_questions_respect_conditions_chosen_route_and_optional_feedback(self):
        self.prep["questions"] += [
            dict(id="train",title="可乘早班吗",detail="影响出发",required=True,when={"route":["A"]}),
            dict(id="bike",title="骑行时长",detail="确认体力",required=True,when={"route":["B"]})]
        payload=handoff(self.prep)
        payload["answers"].pop()
        payload["answers"][1]["text"]="   "
        check=review(self.trip,self.prep,payload)
        self.assertEqual(check["unanswered"],["choice","train"])
        self.assertEqual(check["pending_questions"],["train"])
        payload["answers"][1]["text"]="可以"
        self.assertFalse(review(self.trip,self.prep,payload)["pending_questions"])
        payload["records"][-2].update(choice="B",status="selected",selected_title="分组走山")
        payload["records"][-1]["active"]=False
        payload["answers"][1]=dict(id="bike",title="骑行时长",text="")
        self.assertEqual(review(self.trip,self.prep,payload)["pending_questions"],["bike"])
        self.prep["questions"][1]["required"]="true"
        with self.assertRaises(ValueError):
            validate_bundle(self.trip,self.prep,self.plan)

    def test_new_real_project_does_not_silently_skip_evidence_if_scope_omitted(self):
        self.trip.pop("example")
        for g in self.prep["groups"]:
            for option in g["options"]:
                for key in ("low", "high", "source"):
                    option.pop(key,None)
        self.save()
        page=self.path.with_suffix(".html")
        page.write_text('window.tripData={"trip_id":"another"}')
        with self.assertRaisesRegex(ValueError,"实查摘要"):
            build(self.path,local_only=True,manual_qa=True)
        self.assertIn("another",page.read_text())
        page.write_text("window.tripData="+json.dumps(self.trip))
        self.assertEqual(len(build(self.path,local_only=True,manual_qa=True)),4)
        self.plan["research_scope"]="full"
        self.save()
        with self.assertRaisesRegex(ValueError,"实查摘要"):
            build(self.path,local_only=True,manual_qa=True)

    def test_only_current_required_questions_block_final(self):
        self.trip["edition"]="final"
        question=self.prep["questions"][0]
        question.update(required=True,when={"route":["B"]})
        validate_bundle(self.trip,self.prep,self.plan)
        question["when"]={"route":["A"]}
        with self.assertRaisesRegex(ValueError,"关键问题"):
            validate_bundle(self.trip,self.prep,self.plan)

    def test_full_planning_requires_matching_sources_and_private_evidence(self):
        from validate import check_v0
        checks=dict(amap_points="已核出入口",amap_route="甲到乙步行时长已核",
                    xhs_post="原帖核对范围",xhs_comments="核对评论更新")
        self.plan.update(research_scope="full",core_checks=checks)
        with self.assertRaisesRegex(ValueError,"来源"):
            validate_bundle(self.trip,self.prep,self.plan)
        source=read(ROOT/"examples/chengdu-2026-09-18.json")
        self.trip["source_coverage"]=deepcopy(source["source_coverage"])
        validate_bundle(self.trip,self.prep,self.plan)
        for key in checks:
            with self.assertRaisesRegex(ValueError,key):
                validate_bundle(self.trip,self.prep,dict(self.plan,core_checks=dict(checks,**{key:" "})))
        for row in self.trip["source_coverage"]:
            if row["platform"] not in ("amap","xiaohongshu"):
                continue
            row["status"]="unavailable"
            with self.assertRaisesRegex(ValueError,"来源"):
                validate_bundle(self.trip,self.prep,self.plan)
            row["status"]="used"
        for key in ("limited","rebuild"):
            validate_bundle(self.trip,self.prep,dict(self.plan,research_scope=key,scope_reason="仅改外观"))
            with self.assertRaisesRegex(ValueError,"原因"):
                validate_bundle(self.trip,self.prep,dict(self.plan,research_scope=key))
        next(r for r in source["source_coverage"] if r["platform"]=="amap").update(status="unavailable",note="未核")
        self.assertIn("实查记录冲突",str(check_v0(source)))
        with self.assertRaises(ValueError):
            public_only({"core_checks":checks})

    def test_complete_initial_private_plan_excluded_and_all_variants_visible_offline(self):
        branch = self.trip["days"][1]["variants"][0]
        branch["references"] = [{"title":"旧版日末参考","url":"https://example.org/old-branch"}]
        branch["weather_points"] = [{"label":"查询专用点","center":branch["center"]}]
        self.prep["groups"][0]["title"] = 'window.prepData= {{CITY}} </script> <img onerror="example">'
        self.prep["events"][0]["detail"] = "window.prepData="
        self.assertNotIn("weather_points",page_data(self.trip)["days"][1]["variants"][0])
        with patch.object(pages, "settings", side_effect=AssertionError("local build called publisher")):
            paths = self.local()
        self.assertEqual([p.name for p in paths],
                         ["trip.html","offline_flat.html","prepare.html","prepare_offline.html"])
        page,flat,companion,plain = [p.read_text() for p in paths]
        public = pages.check_pair(page,flat)
        pages.check_preparation(public,page,(companion,plain))
        for text in (page,flat,companion,plain):
            for term in ("仅工作文件可见的评价","查询专用点","<img onerror=","旧版日末参考","https://example.org/old-branch"):
                self.assertNotIn(term,text)
        for text in (flat,plain):
            self.assertNotRegex(text,r"<(?:script|iframe|input|button|details|form)\b|href=.https?://")
        self.assertIn('id="day-2-B"',flat)
        self.assertIn("预约展馆",flat)
        self.assertIn("防风外套和登山杖",flat)
        self.assertNotIn("天气地点",flat)
        self.assertIn("上午列车",plain)
        self.assertIn("提前 14 天",plain)
        self.assertIn("{{CITY}}",page)
        self.assertIn("{{CITY}}",companion)
        self.assertIn('id="book-open"',page)
        self.assertIn("导出给助手的 JSON",companion)
        self.assertEqual(page.count('class="zx-card"'),3)
        self.assertNotIn("步道午餐",page.split('id="zx-inner"')[1].split('</section>')[0])
        self.assertFalse(pages.eligible(self.path,public))

    def test_custom_names_local_links_and_missing_companion(self):
        self.path = self.work/"loop.json"
        paths = self.local()
        self.assertEqual([p.name for p in paths],["loop.html","loop.offline.html","loop.prepare.html","loop.prepare_offline.html"])
        self.assertIn('data-local="loop.prepare.html"',paths[0].read_text())
        self.assertIn('data-guide="loop.html"',paths[2].read_text())
        self.path.with_suffix(".prep.json").rename(self.work/"kept.json")
        with self.assertRaisesRegex(ValueError,"prep.json"):
            build(self.path,local_only=True)
        self.assertFalse((self.work/"_history").exists())

    def test_pending_final_and_bad_input_never_replace_a_good_set(self):
        out = self.local()
        old = [p.read_bytes() for p in out]
        self.trip["edition"] = "final"
        with self.assertRaisesRegex(ValueError,"未确认"):
            self.local()
        self.trip["edition"] = "initial"
        self.prep["revision"] = "old"
        with self.assertRaisesRegex(ValueError,"版本"):
            self.local()
        self.assertEqual(old,[p.read_bytes() for p in out])

    def test_real_final_including_nondefault_day_and_legacy_coordinate_format(self):
        self.trip = read(ROOT/"examples/chengdu-2026-09-18.json")
        self.trip.update(trip_id=self.prep["trip_id"],revision="r1",edition="final")
        self.trip.pop("checklist",None)
        self.plan.update(pending_decisions=[],stay_choices=[{"in":"2026-09-18","out":"2026-09-20",
                       "basis":"booked","name":self.trip["hotel"]["name"]}])
        g = self.prep["groups"][2]
        g["use_date"] = self.trip["days"][0]["date"]
        self.prep.update(as_of="2026-08-24",groups=[g],events=[],questions=[],packing=[])
        d = self.trip["days"][0]
        d.update(choice_id=g["id"], variant_id="A", variant_label="按主线走")
        alt = dict(deepcopy(d),variant_id="B",variant_label="另一时段")
        d["variants"] = [alt]
        self.assertEqual(len(self.local()),4)
        alt["pois"][0].pop("duration_min")
        with self.assertRaisesRegex(ValueError,"备选 route/B"):
            self.local()

    def test_checklist_only_advance_purchases_and_carry(self):
        d = dict(day=1,pois=[{"name":"打卡城门","time":"12:30","service_no":"X111"}],
                 meals={"lunch":{"main":{"name":"餐厅"}}})
        self.assertEqual(actions({},d),[])
        d.update(reservations=["预约展馆"],carry=["手套"])
        self.assertEqual(actions({},d),["预订 · 预约展馆","随身 · 手套"])
        self.assertEqual(actions({"prebook":[{"item":"展馆","day":1,"status":"booked"}]},d),actions({},d))

    def test_inconsistent_schema_rejected(self):
        changes = [
            lambda t,p,w:t.update(trip_id="not-the-plan"),
            lambda t,p,w:t.update(party_size=0),
            lambda t,p,w:t.update(city=""),
            lambda t,p,w:t["days"][1].update(date=t["days"][0]["date"]),
            lambda t,p,w:t["days"][1]["variants"][0].update(variant_id="A"),
            lambda t,p,w:t["days"][1]["variants"][0].update(variants=[]),
            lambda t,p,w:t["days"][1]["variants"][0].update(choice_id="missing"),
            lambda t,p,w:t["days"][0].update(reservations=["到车站集合出发"]),
            lambda t,p,w:t["days"][0].update(reservation_groups=[["route"]]),
            lambda t,p,w:t["days"][0]["pois"][0].update(lng=120,lat=30),
            lambda t,p,w:t["days"][0]["pois"][0].update(waypoints=[{"location":[0,0],"name":"旧站"}]),
            lambda t,p,w:t["days"][0].update(transports=[dict(from_idx=1,to_idx=6)]),
            lambda t,p,w:t["days"][0].update(weather_links=[dict(label="区县",url="https://example.org/test")]),
            lambda t,p,w:p["groups"][2].update(use_date="2027-04-03"),
            lambda t,p,w:p["groups"][2].update(preferred="B"),
            lambda t,p,w:p["groups"][2].update(branch="yes"),
            lambda t,p,w:p["groups"][0].update(when={"route":["A"]}),
            lambda t,p,w:p["groups"][0].update(category="租车"),
            lambda t,p,w:p["groups"][0]["options"][0].update(high=1),
            lambda t,p,w:p["groups"][0]["options"][0].update(low=0.1),
            lambda t,p,w:p["groups"][0]["options"][0].update(url="https://example.org/?access_token=private"),
            lambda t,p,w:p["groups"][0]["options"][0].update(order_id="secret"),
            lambda t,p,w:p["events"][0].update(lead_days=15),
            lambda t,p,w:p["events"][0].update(time="24:15"),
            lambda t,p,w:p["events"][1].update(when={"route":["C"]}),
            lambda t,p,w:p["questions"][0].update(id="constructor"),
            lambda t,p,w:p["packing"][0]["items"][0].update(id="__proto__"),
            lambda t,p,w:p.update(feedback="private"),
            lambda t,p,w:w.update(retired_names=["江畔入口"]),
        ]
        for i,change in enumerate(changes):
            with self.subTest(i=i):
                data=inputs()
                change(*data)
                with self.assertRaises(ValueError):
                    validate_bundle(*data)
        for field in ["ledger","records","answers","stay_groups","feedback","review_evidence"]:
            with self.assertRaises(ValueError):
                public_only({"nested": [{field: []}]})

    def test_comparison_only_transport_is_never_an_executable_variant(self):
        g = self.prep["groups"][2]
        g["category"] = "交通"
        g["options"].append(dict(id="C", title="待填", detail="备选", prep_only=True))
        for o, via in zip(g["options"], ["乙站", "丙站", "丁站"]):
            o["route"] = ["甲站", via, "戊站"]
            o["title"] = "-".join(o["route"])
        d = self.trip["days"][1]
        for opt, row in zip([d, *d["variants"]], g["options"]):
            opt["variant_label"] = row["title"]
        validate_bundle(self.trip, self.prep, self.plan)
        self.assertEqual(len(list(other_routes(self.trip, self.prep))), 1)
        for change in (dict(prep_only="yes"), dict(prep_only=False), dict(route=["丁站"]),
                       dict(title="更快到达")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                prep = deepcopy(self.prep)
                prep["groups"][2]["options"][2].update(change)
                validate_bundle(self.trip, prep, self.plan)
        feedback = handoff(self.prep)
        feedback["records"][2].update(status="booked", choice="C", note="已出票",
                                      selected_title=g["options"][2]["title"])
        feedback["records"][3]["active"] = False
        self.assertIn(g["id"], review(self.trip, self.prep, feedback)["verify"])
        g["preferred"] = "C"
        with self.assertRaisesRegex(ValueError, "默认"):
            validate_bundle(self.trip, self.prep, self.plan)
        g["preferred"] = "A"
        d["variant_label"] = "临时名称"
        with self.assertRaisesRegex(ValueError, "标题"):
            validate_bundle(self.trip, self.prep, self.plan)

    def test_shared_variant_selects_every_related_day(self):
        main = self.trip["days"][1]
        first = deepcopy(main)
        for d in [first,*first["variants"]]:
            d.update(day=1,date="2027-04-03")
        self.trip["days"][0] = first
        self.prep["groups"][2].update(use_date="2027-04-03",end_date="2027-04-04")
        validate_bundle(self.trip,self.prep,self.plan)
        ((group,choice,alt),) = list(other_routes(self.trip))
        self.assertEqual((group,choice),("route","B"))
        self.assertEqual([d["variant_id"] for d in alt["days"]],["B","B"])
        self.assertEqual(first["variant_id"],"A")

    def test_private_custom_booking_is_not_a_new_itinerary_branch(self):
        data = handoff(self.prep)
        data["records"][1].update(status="booked",choice="__other__",selected_title="另有安排",note="改订双卧室")
        checked = review(self.trip,self.prep,data)
        self.assertEqual(checked["verify"],["room"])
        self.assertEqual(checked["records"][1]["note"],"改订双卧室")
        data["records"][2].update(status="selected",choice="__other__",selected_title="另有安排")
        with self.assertRaises(ValueError):
            review(self.trip,self.prep,data)

    def test_station_sale_inclusive_validity_and_ambiguity(self):
        row = dict(station_name="甲东", start_date="20260101", stop_date="20270501",sale_time="0945")
        self.assertEqual(sale([row],"甲东","2027-01-03")["date"],"2026-12-20")
        self.assertEqual(sale([row],"甲东","2027-01-03")["time"],"09:45")
        self.assertEqual(sale([row],"甲东","2027-01-03",1)["date"],"2027-01-03")
        self.assertFalse(sale([row],"甲","2027-01-03")["time"])
        self.assertFalse(sale([row,dict(row,sale_time="1015")],"甲东","2027-01-03")["time"])
        self.assertFalse(sale([row],"甲东","2027-05-03")["time"])
        self.assertFalse(sale([dict(row,sale_time="2500")],"甲东","2027-01-03")["time"])
        with self.assertRaises(ValueError):
            sale([row],"甲东","2027-01-03",0)

    def test_feedback_is_untrusted_local_only_and_old_bookings_are_retained(self):
        data = handoff(self.prep)
        decision = data["records"][2]
        decision.update(status="selected",choice="B",selected_title="分组走山")
        old = data["records"][3]
        old.update(active=False,status="booked",choice="morning",selected_title="早场",note="已订待改")
        self.save()
        original = self.path.read_bytes()
        checked = review(self.trip,self.prep,data)
        self.assertEqual(checked["conflicts"],["entry"])
        self.assertEqual(checked["pending"],["arrival","room"])
        self.assertNotIn("ledger",checked)
        file = self.work/"feedback.json"
        file.write_text(json.dumps(data))
        private = self.work/"new.review.json"
        cmd = [sys.executable,ROOT/"scripts/review_feedback.py",self.path,file,"--out",private]
        proc = subprocess.run(cmd,capture_output=True,text=True)
        self.assertEqual(proc.returncode,0,proc.stderr)
        self.assertEqual(private.stat().st_mode & 0o777,0o600)
        self.assertEqual(checked,read(private))
        self.assertNotIn(old["note"],proc.stdout)
        self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)
        self.assertEqual(self.path.read_bytes(),original)
        for change in [lambda f:f.update(revision="old"),lambda f:f.update(trip_id="other"),
                       lambda f:f.update(ledger=[]),lambda f:f.update(handled=["hall"]),
                       lambda f:f["records"][2].update(status="booked"),
                       lambda f:f["records"][3].update(active=True),
                       lambda f:f["records"][3].update(selected_title="另一个场次"),
                       lambda f:f["records"].pop(),lambda f:f.update(format="travel-book/1")]:
            altered = deepcopy(data)
            change(altered)
            with self.assertRaises(ValueError):
                review(self.trip,self.prep,altered)

    def test_parallel_stays_and_no_synthetic_commute_between_parties(self):
        dates = ["2027-04-03","2027-04-04","2027-04-05"]
        coords = {"甲店":[120.01,30.01],"乙店":[115.01,32.01]}
        hotels = [dict(name=name,location=pt) for name,pt in coords.items()]
        def poi(idx,name,time,group,hotel=False):
            x,y = coords[name]
            return dict(idx=idx,time=time,duration_min=30,name=name if hotel else "景点"+str(idx),
                        cat="hotel" if hotel else "scenery",location=[x if hotel else x+0.001,y],group_ids=[group])
        def leg(i,j):
            return dict(from_idx=i,to_idx=j,mode="walk",duration_min=5,source="amap-rest-api")
        e,l = "east","late"
        a,b = "甲店","乙店"
        days = [
            dict(date=dates[0],day=1,route_mode="separate",hotel_names={e:a,l:b},
                 pois=[poi(1,a,"16:00",e),poi(2,a,"18:00",e,True),poi(3,b,"16:00",l),poi(4,b,"18:00",l,True)],
                 transports=[leg(1,2),leg(3,4)]),
            dict(date=dates[1],day=2,route_mode="separate",hotel_names={l:b},
                 pois=[poi(1,a,"08:00",e,True),poi(2,a,"10:00",e),poi(3,b,"08:00",l,True),poi(4,b,"10:00",l),
                       poi(5,b,"18:00",l,True)],transports=[leg(1,2),leg(3,4),leg(4,5)]),
            dict(date=dates[2],day=3,route_mode="separate",
                 pois=[poi(1,b,"08:00",l,True),poi(2,b,"09:00",l)],transports=[leg(1,2)])]
        trip = dict(trip_id="paired",days=days,hotels=hotels)
        groups = [{"id":g,"in":dates[0],"out":dates[i]} for i,g in enumerate((e,l),1)]
        stays = [{"groups":[g],"basis":"booked","name":name,"in":dates[0],"out":dates[i]}
                 for i,(g,name) in enumerate(((e,a),(l,b)),1)]
        plan = dict(kind="private_plan",trip_id="paired",pending_decisions=[],stay_groups=groups,stay_choices=stays)
        self.assertEqual(check_stays(trip,plan,dates),[])
        self.assertEqual(check_v13(trip,days,plan)["status"],"✅")
        self.assertFalse(check_day(days[1],[]))
        self.assertEqual(check_v2(days[1])["status"],"✅")
        for wrong in (stays[:1],stays+stays[:1],[dict(stays[0],out=dates[2]),stays[1]],
                      [dict(stays[0],groups=["ghost"]),stays[1]]):
            self.assertTrue(check_stays(trip,dict(plan,stay_choices=wrong),dates))
        days[1]["pois"][3]["time"]="08:01"
        self.assertTrue(check_day(days[1],[]))
        days[1]["transports"].pop()
        self.assertEqual(check_v13(trip,days,plan)["status"],"❌")
        days[0]["hotel_names"][l]=a
        self.assertTrue(check_stays(trip,plan,dates))

    @patch.object(pages,"api",return_value={"login":"reviewer","id":5})
    def test_all_four_files_share_a_commit_and_older_routes_remain_intact(self, api):
        origin=self.work/"origin"
        origin.mkdir()
        def git(*args):
            return subprocess.check_output(["git","-c","user.name=test","-c","user.email=test@example.org",*args],
                                          cwd=origin).decode().strip()
        git("init","-q","-b","main")
        (origin/"index.html").write_text("<html><body><footer>保留</footer></body></html>")
        (origin/"README.md").write_text("# Guides\n")
        (origin/"old").mkdir()
        (origin/"old/index.html").write_text("旧行程")
        git("add","--","index.html","README.md","old/index.html")
        git("commit","-qm","first")
        git("checkout","-qb","hold")
        cfg=dict(repository="owner/routes",branch="main",visibility="public",site="https://owner.github.io/routes/")
        _,page,flat = render(self.trip,prep=self.prep,markdown=False)
        pair = render_preparation(self.trip,self.prep)
        def send(bundle, dry=False):
            with TemporaryDirectory() as tmp:
                return pages.sync_tree(tmp,str(origin),cfg,self.trip,page,flat,"20270403-test",dry,prep_pair=bundle)
        start = git("rev-parse","main")
        send(pair,True)
        self.assertEqual(start,git("rev-parse","main"))
        sha, slug, files = send(pair)
        self.assertNotEqual(sha,start)
        self.assertEqual(git("diff","--name-only",start,sha).splitlines(),sorted(files))
        self.assertEqual(len(files),6)
        self.assertIn(slug+"/prepare.html",files["index.html"])
        self.assertNotIn("offline",files["index.html"])
        self.assertIn("prepare_offline.html",files["README.md"])
        self.assertEqual(git("show","main:old/index.html"),"旧行程")
        self.assertEqual(send(pair)[0],sha)
        for broken in (None,(pair[0],pair[1].replace("江畔一晚","另一个行程")),
                       (pair[0].replace('"revision":"r1"','"revision":"bad"'),pair[1]),
                       (pair[0],pair[1].replace("</body>","<script></script></body>"))):
            with self.assertRaises(pages.PublicationError):
                send(broken)
        self.assertEqual(git("rev-parse","main"),sha)
