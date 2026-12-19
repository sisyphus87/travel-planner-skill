"""Check food discovery independently of real accounts and live shop listings."""
import copy
import json
from pathlib import Path
import sys
import unittest
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_guide import render
from check_plan import check
from food_guide import food_index, destination
from render_checklist import checklist, trip_key
from style_guide import style_guide
from validate import check_v0


class LocalFood(unittest.TestCase):
    def setUp(self):
        self.trip = json.loads((ROOT / "examples/chengdu-2026-09-18.json").read_text(encoding="utf-8"))

    def test_shared_source_and_no_budget_or_checklist_change(self):
        original = copy.deepcopy(self.trip)
        base = copy.deepcopy(self.trip)
        del base["food_guide"]
        doc, page, static = render(self.trip)
        self.assertEqual(self.trip, original)
        self.assertEqual(list(checklist(base)), list(checklist(self.trip)))
        self.assertEqual(trip_key(base), trip_key(self.trip))
        before = render(base)
        self.assertEqual(before[0].split("## 预算")[-1], doc.split("## 预算")[-1])
        self.assertEqual(before[2].split("全程预算")[-1], static.split("全程预算")[-1])
        self.assertEqual(before[1].split("function userBudgetKey")[1].splitlines()[1],
                         page.split("function userBudgetKey")[1].splitlines()[1])
        for output in (doc, page, static):
            for text in ("鹤鸣茶社", "三大炮", "川味火锅", "D1 晚餐", "甜水面"):
                self.assertIn(text, output)
        self.assertEqual(style_guide(page), page)
        self.assertNotIn("<script", static)
        self.assertNotIn("<details", static)
        self.assertEqual(static.count('class="fd-row"'), page.split('<noscript>')[0].count('class="fd-row"'))
        self.assertNotIn('uri.amap.com', static)
        self.assertEqual(page.count('id="food-panel"'), 1)

    def test_legacy_and_empty(self):
        self.trip.pop("food_guide")
        self.assertIn('id="food-trigger"', render(self.trip)[1])
        for day in self.trip["days"]:
            day.pop("meals", None)
        self.trip["days"][0]["meals"] = {"breakfast": {"main": {"name": "酒店早餐"}}}
        self.assertEqual(food_index(self.trip), {})
        doc, page, flat = render(self.trip)
        self.assertNotIn('id="food-trigger"', page)
        self.assertNotIn("看全城美食", page)
        self.assertNotIn("## 本地美食", doc)
        self.assertNotIn("fd-offline", flat)

    def test_area_and_breakfast_coordinates_are_not_restaurants(self):
        day = dict(day=1, city="海城", meals={
            "lunch": {"main":dict(name="老街",area_only=True,lng=110,lat=20)},
            "breakfast": {"main":dict(name="酒店早餐",lng=110,lat=20)}})
        self.assertFalse(food_index(dict(days=[day])))
        with self.assertRaises(ValueError):
            food_index(dict(food_guide=[dict(city="海城",dish="包子",category="早餐",name="自理")]))

    def test_multi_city_dedup_and_reschedule(self):
        for i, (day, city) in enumerate(zip(self.trip["days"], ["甲城","乙城","甲城"])):
            day.update(city=city, meals={"lunch": {"main": dict(name="老街店", lng=113+i%2, lat=32)}})
        self.trip["food_guide"] = [dict(city=c, name="老街店", category="正餐", dish="家常菜", hours="午市")
                                   for c in ("甲城", "乙城")]
        groups = food_index(self.trip)
        self.assertEqual(set(groups), {"甲城", "乙城"})
        self.assertEqual(len(groups["甲城"]["stores"]), 1)
        row = groups["甲城"]["stores"][0]
        self.assertEqual(row["slots"], ["D1 午餐", "D3 午餐"])
        self.assertNotEqual(row["coords"], groups["乙城"]["stores"][0]["coords"])
        self.trip["days"][0]["meals"]["lunch"]["main"]["name"] = "新分店"
        updated = food_index(self.trip)["甲城"]["stores"]
        self.assertEqual([s["name"] for s in updated], ["老街店"])
        self.assertEqual(updated[0]["slots"], ["D3 午餐"])

    def test_city_collection_is_not_filtered_or_populated_by_meal_route(self):
        self.trip["days"][0]["city"] = "另一座城"
        self.trip["food_guide"] = [dict(city="海城", dish="椰子", category="鲜果", intro="椰水清甜", tip="冷藏后开壳")]
        self.assertEqual(list(food_index(self.trip)), ["海城"])
        doc, page, flat = render(self.trip)
        for output in (doc,page,flat):
            for value in ["椰子","椰水清甜","冷藏后开壳"]:
                self.assertIn(value,output)
            self.assertNotIn("uri.amap.com/search", output)
        panel = page.split('id="food-panel"', 1)[1].split('</section>',1)[0]
        self.assertNotIn("<a ",panel)
        self.assertNotIn("fd-day",page)
        self.assertNotIn("另一座城",panel)

    def test_multi_store_group_and_navigation_only_for_exact_branch(self):
        name = '举例 & 分店（南门）" <img onerror=oops>'
        base = dict(city="成都", category="小吃", dish="豆花 & 面")
        self.trip["food_guide"] = [dict(base, intro="咸香"), dict(base, name=name, lng=104.1, lat=30.7),
                                   dict(base, name="示例北店", why="咸甜双拼")]
        group = food_index(self.trip)["成都"]
        self.assertEqual(len(group["dishes"]),1)
        card = group["dishes"][base["dish"]]
        self.assertEqual(len(card["stores"]),2)
        action, url = destination(card["stores"][0])
        self.assertEqual(action, "导航")
        self.assertEqual(parse_qs(urlsplit(url).query)["to"], ["104.1,30.7," + name])
        self.assertIsNone(destination(card))
        self.assertIsNone(destination(card["stores"][1]))
        doc, page, flat = render(self.trip)
        for output in (doc, page, flat):
            self.assertNotIn("<img onerror", output)
            self.assertNotIn("uri.amap.com/search", output)
            self.assertIn("咸甜双拼",output)
        self.assertEqual(page.count('class="fd-link"'),1)
        self.assertEqual(flat.count('class="fd-row"'),1)
        self.assertNotIn("uri.amap.com",flat)

    def test_reviewed_city_note_and_source_checks(self):
        r = dict(note_id="a"*24, label="老城早点", title="早市 & 小吃", date="2026-08-20", reason="早点的点单方法")
        note = dict(city="成都", reading=r)
        self.trip["food_readings"] = [note]
        doc, page, flat = render(self.trip)
        self.assertIn('id="note-reader"',page)
        self.assertIn('href="xhsdiscover://item/'+r["note_id"]+'"',page)
        self.assertNotIn("xhsdiscover:",flat)
        for output in (doc,flat):
            self.assertIn("早市 &amp; 小吃",output)
            self.assertIn(r["reason"],output)
        for invalid in ([note,note], [dict(note,city="外城")], [dict(note,url="invalid")],
                        [dict(note,reading=dict(r,note_id="b"*23+"?"))],
                        [dict(note,reading=dict(r,reason="xsec_token=fixture"))]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                render(dict(self.trip,food_readings=invalid))
        self.trip["source_coverage"] = [dict(platform="xiaohongshu",status="unavailable")]
        from validate import check_core_research
        with self.assertRaisesRegex(ValueError,"来源记录"):
            check_core_research(self.trip,{})

    def test_invalid_flavor_and_store_fields(self):
        base = dict(city="甲城", dish="鲜果", category="水果", tip="挑软的")
        for extra in [dict(why="无店"),dict(lng=103,lat=25),dict(intro="https://test.invalid"),
                      dict(tip="挑硬的"),dict(category="早点")]:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                food_index(dict(food_guide=[base,dict(base,**extra)]))

    def test_bad_days_duplicate_or_conflicting_branch_and_unknown_fields_fail(self):
        item = self.trip["food_guide"][0]
        for change in (dict(days=[4]),dict(days=[1,1]),dict(days=[True]),dict(lng=113),
                       dict(lng=0,lat=0),dict(lng=113,lat=33),dict(name=" "),dict(url="https://example.org")):
            with self.subTest(change=change):
                trip = dict(self.trip, food_guide=[dict(item, **change)])
                self.assertEqual(check_v0(trip)["status"], "❌")
                with self.assertRaises(ValueError):
                    render(trip)
        with self.assertRaises(ValueError):
            food_index(dict(self.trip, food_guide=[item, item]))

    def test_retired_store_cannot_survive_in_food_guide(self):
        self.trip["food_guide"].append(dict(dish="凉粉", category="小吃", city="成都", name="已撤销的分店"))
        plan = dict(kind="private_plan", pending_decisions=[], retired_names=["已撤销的分店"],
                    stay_choices=[{"in":"2026-09-18", "out":"2026-09-20", "basis":"selected",
                                   "name":self.trip["hotel"]["name"]}])
        self.assertTrue(any("已取消" in message for message in check(self.trip, plan)))
