"""Public reading cards, legacy migration, script-free pages and lodging scope."""
from copy import deepcopy
from datetime import date
import importlib.util
import json
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_guide import render
from check_plan import public_only
from compare_guides import OfflineDocument
from publish_pages import check_pair, reading_codes
from render_guides import guide_slots
from validate import check_v13


class ReadingTests(unittest.TestCase):
    def setUp(self):
        self.trip = json.loads((ROOT/"examples/chengdu-2026-09-18.json").read_text(encoding="utf-8"))
        self.day = self.trip["days"][1]
        self.note = dict(note_id="abcdef0123456789abcdef01", date="2026-05-11",
                         title="散步 & 喝茶 <湖畔>", label="选座位置", reason="进门后往湖边走。")
        self.poi = self.day["pois"][2]
        self.poi.update(visit_tip="先选好位置，再去点茶。", reading=self.note)
        self.trip["comparison_url"] = "../20260918-compare/index.html"

    def test_public_versions_are_in_sync(self):
        self.day["weather"] = "不应内嵌到离线日卡"
        self.day["weather_decision"] = "预报需要另查"
        self.day["carry"] = ["防风外套"]
        copy = deepcopy(self.trip)
        md, page, flat = render(self.trip)
        self.assertEqual(self.trip, copy)
        self.assertIn('id="guide-d2-p3"', page)
        self.assertEqual(page.count('id="note-reader"'), 1)
        self.assertIn('class="comparison-back"', page)
        self.assertNotIn("offline_flat.html", page)
        self.assertIn("选好位置", md)
        self.assertIn("散步 &amp; 喝茶 &lt;湖畔&gt;", flat)
        self.assertIn("随身 · 防风外套", flat)
        self.assertIn(self.note["reason"], flat)
        self.assertIn(self.note["reason"], page.split("<noscript>")[1])
        for bad in ("<script", "<details", "xhsdiscover:", "uri.amap.com", "comparison-back\" href",
                    "不应内嵌到离线日卡", "预报需要另查", "X-QW-Api-Key"):
            self.assertNotIn(bad, flat)
        self.assertEqual(len(re.findall(r'id="day-[0-9]+"',flat)),len(self.trip["days"]))
        OfflineDocument().feed(flat)
        check_pair(page, flat)
        self.poi.pop("reading")
        self.assertNotIn('id="note-reader"', render(self.trip)[1])

    def test_reading_requires_specific_article_and_verified_count_pair(self):
        for fields in ({"note_id":"search"}, {"title":" "}, {"label":None}, {"url":"https://invalid.example"},
                       {"reason":"xsec_token=example"}, {"date":"2026-02-30"}, {"likes":20}, {"likes":True,"asof":"2026-05-12"},
                       {"likes":"1万+", "asof":"2026-05-12"}, {"asof":"2026-06-01"}, {"likes":2,"asof":"2026-05-01"}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                public_only({"pois":[dict(idx=1, reading=dict(self.note,**fields))]})
        self.note.update(likes="56",asof="2026-05-12")
        public_only(self.trip)
        self.day["pois"][0]["reading"] = self.note
        with self.assertRaises(ValueError):
            render(self.trip)

    def test_only_relative_comparison_links(self):
        for url in ("../index.html","../example/","./compare/index.html","compare/"):
            public_only(dict(comparison_url=url))
        for url in ("https://example.org/", "//example.org", "javascript:alert(1)", "../../outside/",
                    "../a?b", "../a/#b","..\\outside/", "%2e%2e/index.html","../a/../index.html"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                public_only(dict(comparison_url=url))

    def test_legacy_article_is_matched_only_when_unambiguous(self):
        article = dict(title="旧稿", url="https://www.xiaohongshu.com/explore/0123456789abcdef01234567", poi_idx=1)
        self.day["guide"] = dict(links=[article],tips=["当天通用提醒",self.poi["name"]+" 先看入口"])
        slots = guide_slots(self.day)
        self.assertEqual(slots[1], [("旧稿",article["url"])])
        self.assertEqual(slots[None], [("当天通用提醒",None)])
        self.assertIn("先看入口",slots[3][-1][0])
        for url in ("https://www.xiaohongshu.com/search_result?keyword=x", "https://xhslink.com/abc?token=a",
                    article["url"]+"?xsec_token=x",article["url"]+"#cookie=y","https://other.example/explore/123"):
            article["url"] = url
            with self.assertRaises(ValueError):
                guide_slots(self.day)

    def test_legacy_day_references_omitted_without_losing_stop_reading_or_meal_anchor(self):
        self.day["references"] = [
            dict(title="开放时间", url="https://example.org/hours"),
            dict(title="无效链接", url="javascript:alert(1)"),
            dict(title="搜索", url="https://www.xiaohongshu.com/search_result?keyword=legacy-day-only")]
        self.day["meals"]["lunch"]["main"]["anchor_idx"] = 3
        original = deepcopy(self.trip)
        md, page, flat = render(self.trip)
        self.assertEqual(self.trip, original)
        for doc in (md, page, flat):
            for entry in self.day["references"]:
                self.assertNotIn(entry["url"], doc)
        for marker in ('id="sources-', 'day-references', '当日参考资料'):
            self.assertNotIn(marker, page)
        self.assertIn(self.note["note_id"], page)
        self.assertIn('id="guide-d2-p3"', page)
        check_pair(page, flat)
        self.assertIn(self.day["meals"]["lunch"]["main"]["name"],
                      flat.split('id="day-2"')[1].split('class="tl"')[3])
        self.poi["xhs_query"] = "旅游攻略"
        with self.assertRaises(ValueError):
            render(self.trip)

    def test_optional_qr_dependency(self):
        _, page, flat = render(self.trip)
        with patch.dict(sys.modules, qrcode=None), patch("sys.stderr"):
            self.assertEqual(reading_codes(page,self.trip,"https://example.org/abc/"),page)
        if importlib.util.find_spec("qrcode"):
            hosted = reading_codes(page,self.trip,"https://example.org/abc/")
            self.assertIn('<template id="qr-d2-p3"><svg',hosted)
            self.assertNotIn("<!-- READING_CODES -->",hosted)
            check_pair(hosted,flat)


class ConfirmedScope(unittest.TestCase):
    def test_multi_day_hotel_exemption_needs_complete_local_evidence(self):
        days = [dict(day=i, date=date(2027,4,i).isoformat(), pois=[dict(cat="sight")]) for i in (1,2,3)]
        trip = dict(days=days, trip_id="journey")
        stay = {"in":"2027-04-01","out":"2027-04-03","basis":"no_hotel","reason":"本轮明确略过酒店"}
        work = dict(trip_id="journey", kind="private_plan",pending_decisions=[],stay_choices=[stay])
        self.assertEqual(check_v13(trip,days,work)["status"],"✅")
        for plan in (None,dict(work,trip_id="different"),dict(work,pending_decisions=["住宿"]),
                     dict(work,stay_choices=[dict(stay,reason=" ")]),dict(work,stay_choices=[stay,stay]),
                     dict(work,stay_choices=[dict(stay,out="2027-04-02")])):
            self.assertEqual(check_v13(trip,days,plan)["status"],"⚠️")
        for change in (dict(pois=[dict(cat="hotel")]),dict(hotel_name="某酒店"),
                       dict(transports=[dict(from_idx=0,to_idx=1)])):
            updated=deepcopy(trip)
            updated["days"][-1].update(change)
            self.assertEqual(check_v13(updated,updated["days"],work)["status"],"⚠️")
