"""Regression cases for booked through tickets, on-site changes and return margins."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from check_plan import check, check_journeys, guard
from render_markdown import render_trip_markdown
from validate import check_v0, check_v4, check_v5


class JourneyTests(unittest.TestCase):
    def setUp(self):
        self.points = [
            dict(idx=1, name="甲站", cat="transport", time="08:00", duration_min=35,
                 next_mode="train", service_no="G101", depart_time="08:35"),
            dict(idx=2, name="乙站", cat="transport", time="09:50", duration_min=25,
                 next_mode="train", service_no="G202", depart_time="10:15"),
            dict(idx=3, name="丙站", cat="transport", time="12:00", duration_min=15)]
        self.legs = [
            dict(day=1, poi_idx=1, poi_name="甲站", service_no="G101", depart_time="08:35",
                 arrival_idx=2, arrival_name="乙站", arrival_time="09:50", buffer_min=30),
            dict(day=1, poi_idx=2, poi_name="乙站", service_no="G202", depart_time="10:15",
                 arrival_idx=3, arrival_name="丙站", arrival_time="12:00", buffer_min=20)]
        self.ticket = dict(day=1, item="去程高铁", status="booked", legs=self.legs)
        self.day = dict(day=1, date="2026-10-01", pois=self.points)
        self.trip = dict(days=[self.day], prebook=[self.ticket])
        self.plan = dict(kind="private_plan", pending_decisions=[], stay_choices=[])

    def test_first_day_outbound_and_change(self):
        self.assertEqual(check(self.trip, self.plan), [])
        self.assertIn("G202 · 10:15 发车", render_trip_markdown(self.trip))
        self.assertEqual(check_v4(self.day,[self.ticket,dict(day=1,item="景点")])["count"],1)
        for i in range(3):
            trip = copy.deepcopy(self.trip)
            del trip["days"][0]["pois"][i]
            self.assertTrue(check(trip,self.plan))
        self.legs.pop()
        self.assertIn("漏了换乘", str(check(self.trip,self.plan)))

    def test_unbound_service_blocked_even_without_sidecar(self):
        self.trip["prebook"] = [dict(item="高铁", day=1, service_no="G101", depart_time="08:35")]
        with self.assertRaisesRegex(ValueError, "出发站"):
            guard(ROOT/"examples/unbound.json", self.trip)
        trip = json.loads((ROOT/"examples/chengdu-2026-09-18.json").read_text())
        trip["prebook"][-1].update(day=1, status="booked", item="去程机票")
        self.assertIn("出发站", str(check_v0(trip)))

    def test_legacy_and_unconfirmed(self):
        self.ticket.pop("legs")
        self.assertFalse(check_journeys(self.trip))
        legacy = copy.deepcopy(self.trip)
        legacy["prebook"][0]["item"] = "去程高铁 G101 转 G202"
        legacy["days"][0]["pois"].pop(0)
        self.assertIn("票面车次", str(check_journeys(legacy)))
        self.assertIn("票面", str(check_journeys(self.trip,final=True)))
        self.trip["days"][0]["pois"] = []
        self.ticket.update(status="not_booked")
        self.assertFalse(check_journeys(self.trip,final=True))
        self.ticket.update(item="高铁站接驳车", status="booked")
        self.assertFalse(check_journeys(self.trip,final=True))

    def test_stale_station_departure_or_transfer(self):
        for field, value in (("arrival_name","乙东站"), ("arrival_time","09:51"),
                             ("depart_time","08:00"), ("service_no","G999"),
                             ("day",2), ("arrival_idx",3), ("buffer_min",40)):
            with self.subTest(field=field):
                trip = copy.deepcopy(self.trip)
                trip["prebook"][0]["legs"][0][field] = value
                self.assertTrue(check(trip,self.plan))
        self.legs[1]["buffer_min"] = 26
        self.assertIn("换乘余量不足",str(check(self.trip,self.plan)))

    def test_overnight_flight(self):
        self.legs.pop()
        self.points.pop()
        dest = self.points.pop()
        dest.update(idx=1, time="01:10", next_mode="taxi")
        dest.pop("service_no")
        dest.pop("depart_time")
        self.trip["days"].append(dict(day=2,date="2026-10-02",pois=[dest]))
        self.points[0].update(next_mode="flight",time="21:00",depart_time="23:00",service_no="CA1234")
        self.legs[0].update(service_no="CA1234",depart_time="23:00",arrival_day=2,
                            arrival_time="01:10",arrival_idx=1,buffer_min=120)
        self.assertFalse(check_journeys(self.trip,final=True))
        self.legs[0].pop("arrival_day")
        self.assertTrue(check_journeys(self.trip,final=True))

    def test_return_first_departure_not_home_arrival(self):
        self.assertNotIn("buffer_hours",check_v5(self.day,self.trip))
        self.ticket["item"] = "返程高铁"
        self.assertEqual(check_v5(self.day,self.trip)["buffer_hours"],35/60)
        self.points.insert(0,dict(idx=4,name="取行李",time="07:20",duration_min=20))
        self.day["transports"] = [dict(from_idx=4,to_idx=1,duration_min=30)]
        self.assertEqual(check_v5(self.day,self.trip)["status"],"❌")
        self.assertIn("赶不上",str(check(self.trip,self.plan)))

    def test_cancelled_item_in_backup(self):
        self.plan["retired_names"] = ["旧码头"]
        self.day["plan_b"] = dict(trigger="下雨", alternative="前往旧码头",route_note="步行往南")
        self.assertIn("已取消",str(check(self.trip,self.plan)))
        self.assertIn("步行往南",render_trip_markdown(self.trip))


if __name__ == "__main__":
    unittest.main()
