"""Offline map fixtures and travel guide integration, no live credentials."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_guide
import check_plan
import ota
import rental
import validate


def fixture():
    trip = json.loads((ROOT / "examples/chengdu-2026-09-18.json").read_text(encoding="utf-8"))
    choice = dict(id="R1", pickup="2026-09-18 15:00", dropoff="2026-09-18 17:00", basis="selected",
                  pickup_store="甲店", return_store="乙店",
                  pickup_location="104.081,30.658", return_location="104.0805,30.655")
    plan = dict(kind="private_plan", pending_decisions=[], rental_choices=[choice],
                stay_choices=[{"in":"2026-09-18", "out":"2026-09-20", "basis":"selected", "name":"春熙路亚朵酒店"}])
    day = trip["days"][0]
    start, end = day["pois"][:2]
    for poi in (start, end):
        poi.pop("price")
        poi.update(rental_id="R1", cat="transport", slot_costs=[])
    start.update(rental_event="pickup", name="甲店取车", note="从东门步行到店，拍照验车", why="行程起点")
    end.update(rental_event="return", name="乙店还车", note="现场确认交车", why="靠近下一站")
    leg = day["transports"][0]
    leg.update(mode="driving", rental_id="R1", description="自驾 5 分钟")
    leg.pop("fare")
    trip["budget_summary"]["disclaimer"] = "预算不含租车及自驾费用"
    return trip, plan


def build_sample(folder, manual=True):
    trip, plan = fixture()
    path = Path(folder) / "trip.json"
    path.write_text(json.dumps(trip), encoding="utf-8")
    path.with_suffix(".plan.json").write_text(json.dumps(plan), encoding="utf-8")
    return build_guide.build(path, as_of="2026-08-24", local_only=True, manual_qa=manual, markdown=True)


class MapSearch(unittest.TestCase):
    def test_three_brands_only_map_and_no_secrets(self):
        calls = []
        def fake(url, timeout):
            parts = urlsplit(url)
            self.assertEqual((parts.hostname, parts.path), ("restapi.amap.com", "/v3/place/around"))
            brand = parse_qs(parts.query)["keywords"][0]
            calls.append(brand)
            return dict(status="1", infocode="10000", pois=[
                dict(name=brand+"(甲公司 & 乙店)", location="104.081,30.658", address="地下一层", tel="hidden")])
        with patch.object(ota, "request", fake):
            result = rental.nearby("test-key", "104.08,30.658")
        self.assertEqual(calls, ["神州租车","一嗨租车","哈啰租车"])
        self.assertNotIn("rental", ota.PROVIDERS)
        self.assertNotIn("test-key", json.dumps(result))
        self.assertNotIn("hidden", json.dumps(result))
        row = result["results"][2]["rows"][0]
        self.assertEqual(row["name"], "哈啰租车(甲公司 & 乙店)")
        self.assertTrue(90 < row["straight_line_m"] < 100)
        self.assertEqual(parse_qs(urlsplit(row["navigation"]).query)["to"][0].split(",")[-1], row["name"])

    def test_filter_dedupe_sort(self):
        def store(name, coord="104.001,30", pid=None):
            return dict(name=name, location=coord, id=pid)
        rows = rental.candidates([store("一嗨租车乙店","104.002,30","2"), store("哈啰租车"),
                                  store("一嗨租车甲店"),store("一嗨租车甲店"),store("一嗨租车旧名",pid="2"),
                                  store("一嗨租车歇业"),store("一嗨租车远店","105,30"),
                                  store("一嗨租车坏点","30,104"),None], "一嗨租车","104,30",500)
        self.assertEqual([r["name"] for r in rows],["一嗨租车甲店","一嗨租车乙店"])

    def test_empty_does_not_stop_other_brands_but_quota_does(self):
        with patch.object(ota, "request", side_effect=[dict(status="1",infocode="10000",pois=[]),
                                                      dict(status="0",infocode="10003")]) as req:
            report = rental.nearby("test-key", "104,30")
            self.assertEqual(req.call_count,2)
            self.assertEqual([r["status"] for r in report["results"]],["empty","quota","skipped"])

    def test_http_denial_or_quota_stops_other_brands_without_echo(self):
        from urllib.error import HTTPError
        for code, expected in ((401,"authorization"),(403,"authorization"),(429,"quota")):
            with patch.object(ota, "request", side_effect=HTTPError("https://example.org?key=private",code,"",{},None)) as req:
                report = rental.nearby("private", "104,30")
                self.assertEqual([r["status"] for r in report["results"]],[expected,"skipped","skipped"])
                self.assertNotIn("private",json.dumps(report))
                req.assert_called_once()

    def test_scoped_and_missing(self):
        with patch.object(ota, "request", side_effect=OSError("private")) as req:
            for args in [("", "104,30"),("test-key","30,104"),("test-key","104,30",0)]:
                with self.assertRaises(ValueError):
                    rental.nearby(*args)
            req.assert_not_called()
            report = rental.nearby("test-key", "104,30", brands=["哈啰租车"]*2)
            self.assertEqual(req.call_count, 1)
            self.assertNotIn("private", json.dumps(report))


class RentalGuide(unittest.TestCase):
    def test_confirmation_and_changes(self):
        trip, plan = fixture()
        self.assertEqual(check_plan.check(trip, plan), [])
        self.assertTrue(rental.check_rentals(trip, {}))
        for change in (dict(basis="pending"),dict(pickup_store="新店"),dict(return_location="104,30"),
                       dict(dropoff="2026-09-18 18:00"),dict(id=[])):
            updated = {**plan["rental_choices"][0], **change}
            self.assertTrue(rental.check_rentals(trip, dict(plan, rental_choices=[updated])))

    def test_mixed_brands(self):
        trip, plan = fixture()
        plan["rental_choices"][0].update(pickup_store="神州租车甲店",return_store="一嗨租车乙店")
        trip["days"][0]["pois"][0]["name"] = "神州租车甲店取车"
        trip["days"][0]["pois"][1]["name"] = "一嗨租车乙店还车"
        self.assertIn("品牌不一致", rental.check_rentals(trip,plan)[0])

    def test_time_and_leg(self):
        for change in (dict(duration_min=90), dict(mode="walking"), dict(rental_id="R2"), dict(fare={"min":10})):
            trip, plan = fixture()
            trip["days"][0]["transports"][0].update(change)
            self.assertTrue(rental.check_rentals(trip, plan))

    def test_budget_exclusion_and_taxi(self):
        trip, plan = fixture()
        extra = dict(label="出租车接驳", price={"min":20})
        trip["days"][0]["pois"][0]["slot_costs"].append(extra)
        self.assertEqual(rental.check_rentals(trip,plan), [])
        extra["label"] = "租车"
        self.assertTrue(rental.check_rentals(trip,plan))
        trip, plan = fixture()
        trip["budget_summary"]["by_category"]["rental"] = {"min":0}
        self.assertTrue(rental.check_rentals(trip,plan))
        trip, plan = fixture()
        trip["budget_summary"].pop("disclaimer")
        self.assertTrue(rental.check_rentals(trip,plan))

    def test_price_exception_is_scoped(self):
        trip, plan = fixture()
        self.assertEqual(validate.check_v10(trip)["status"],"✅")
        trip["days"][0]["pois"][0]["price"] = {"unit":"free","source":"computed"}
        self.assertTrue(rental.check_rentals(trip,plan))
        self.assertEqual(validate.check_v10(trip)["status"],"❌")
        trip, _ = fixture()
        trip["days"][0]["transports"][0].pop("rental_id")
        self.assertEqual(validate.check_v10(trip)["status"],"❌")

    def test_privacy_and_legacy(self):
        self.assertEqual(rental.check_rentals({"days":[]},{}), [])
        for key in ("rental_choices","rental_candidates","memberNo","sign_key"):
            with self.assertRaises(ValueError):
                check_plan.public_only({"details":{key:"private"}})

    def test_dual_guide(self):
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(StringIO()):
            for path in build_sample(folder):
                text = path.read_text(encoding="utf-8")
                for label in ("甲店取车","乙店还车","预算不含租车及自驾费用"):
                    self.assertIn(label, text)
                self.assertNotIn("rental_choices",text)
