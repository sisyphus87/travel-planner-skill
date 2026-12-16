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
        self.assertNotIn("换个口味", page)
        self.assertNotIn("## 本地美食", doc)
        self.assertNotIn("fd-offline", flat)

    def test_multi_city_dedup_and_reschedule(self):
        cities = ["甲城", "乙城", "甲城"]
        for i, (day, city) in enumerate(zip(self.trip["days"], cities)):
            day.update(city=city, meals={"lunch": {"main": dict(name="老街店", lng=113+i%2, lat=32)}})
        self.trip["food_guide"] = [dict(city="甲城", name="老街店", category="正餐", dish="家常菜", hours="午市")]
        groups = food_index(self.trip)
        self.assertEqual(set(groups), {"甲城", "乙城"})
        self.assertEqual(len(groups["甲城"]["stores"]), 1)
        row = groups["甲城"]["stores"][0]
        self.assertEqual(row["slots"], ["D1 午餐", "D3 午餐"])
        self.assertEqual(row["days"], {1, 3})
        self.assertNotEqual(row["coords"], groups["乙城"]["stores"][0]["coords"])
        self.trip["days"][0]["meals"]["lunch"]["main"]["name"] = "新分店"
        updated = food_index(self.trip)["甲城"]["stores"][0]
        self.assertEqual(updated["slots"], ["D3 午餐"])
        self.assertEqual(updated["days"], {3})

    def test_alternate_can_be_off_route_and_uncovered_city_stays_selectable(self):
        self.trip["days"][0]["city"] = "成都"
        self.trip["days"][1]["city"] = "另一座城"
        self.trip["days"][1].pop("meals")
        rows = food_index(self.trip)["成都"]["stores"]
        by_name = {row["name"]: row for row in rows}
        self.assertFalse(by_name["蓉锦小馆（望江店）"]["days"])
        self.assertEqual(by_name["蜀大侠火锅（春熙店）"]["days"], {1})
        self.assertFalse(by_name["蜀大侠火锅（春熙店）"]["slots"])
        self.assertIn('<option value="另一座城">', render(self.trip)[1])

    def test_search_and_navigation_are_distinct_and_safe(self):
        name = '举例 & 分店（南门）" <img onerror=oops>'
        new = dict(city="成都", name=name, category="小吃", dish="蛋烘糕", days=[1], lng=104.1, lat=30.7)
        self.trip["food_guide"] = [new, dict(city="成都", category="小吃", dish="豆花 & 面")]
        group = food_index(self.trip)["成都"]
        action, url = destination(group["stores"][0])
        self.assertEqual(action, "导航")
        self.assertEqual(parse_qs(urlsplit(url).query)["to"], ["104.1,30.7," + name])
        for row in (group["searches"][0], next(r for r in group["stores"] if not r["coords"])):
            action, url = destination(row)
            self.assertEqual(action, "搜店")
            self.assertEqual(urlsplit(url).path, "/search")
            query = parse_qs(urlsplit(url).query)
            self.assertEqual(query["city"], ["成都"])
            self.assertEqual(query["keyword"], [row.get("name") or row["dish"]])
        for output in render(self.trip):
            self.assertNotIn("<img onerror", output)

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
