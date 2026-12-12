import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from check_plan import check, verify_outputs
from render_html import inject_trip_data
from render_markdown import render_trip_markdown


class PlanChecks(unittest.TestCase):
    def setUp(self):
        self.trip = json.loads((ROOT/"examples/chengdu-2026-09-18.json").read_text())
        self.work = {"kind": "private_plan", "pending_decisions": [], "stay_choices": [
            {"name": self.trip["hotel"]["name"], "in": "2026-09-18", "out": "2026-09-20", "basis": "selected"}
        ], "review_evidence": ["仅内部可见的点评证据"]}
        self.template = (ROOT/"assets/template.html").read_text()

    def test_pending_blocks_both_cli_outputs_then_user_selects(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"trip.json"
            path.write_text(json.dumps(self.trip))
            for pending in (["未选分店"], []):
                self.work["pending_decisions"] = pending
                path.with_suffix(".plan.json").write_text(json.dumps(self.work))
                for ext, script, args in (("html", "render_html", [ROOT/"assets/template.html"]),
                                           ("md", "render_markdown", [])):
                    out = path.with_suffix("."+ext)
                    proc = subprocess.run([sys.executable, ROOT/"scripts"/(script+".py"), *args,
                                           path, "-o", out], capture_output=True)
                    self.assertEqual(proc.returncode == 0, not pending)
                    self.assertEqual(out.exists(), not pending)
                    if out.exists():
                        self.assertNotIn(self.work["review_evidence"][0],out.read_text())

    def test_private_nested_data_never_rendered(self):
        self.trip["hotel"]["negative_reviews"] = ["private"]
        with self.assertRaises(ValueError):
            inject_trip_data(self.template, self.trip)
        with self.assertRaises(ValueError):
            render_trip_markdown(self.trip)

    def test_changing_hotels_and_missing_nights(self):
        stays = self.work["stay_choices"]
        stays[0]["out"] = "2026-09-19"
        self.assertTrue(check(self.trip,self.work))
        stays.append({"in":"2026-09-19", "out":"2026-09-20", "name":"乙店", "basis":"booked"})
        self.trip["hotels"] = [self.trip.pop("hotel"), {"name":"乙店"}]
        for day, stay in zip(self.trip["days"],stays):
            day["hotel_name"] = stay["name"]
        self.assertFalse(check(self.trip,self.work))
        self.trip["days"][1]["hotel_name"] = stays[0]["name"]
        self.assertTrue(check(self.trip,self.work))

    def test_ticket_moves_meal_changes_and_route_becomes_impossible(self):
        ticket = self.trip["prebook"][0]
        ticket.update(visit_date="2026-09-20", poi_idx=1, poi_name=self.trip["days"][2]["pois"][0]["name"])
        meal = self.trip["days"][0]["meals"]["dinner"]["main"]
        meal["poi_idx"] = 3
        self.assertFalse(check(self.trip,self.work))
        ticket["visit_date"] = "2026-09-19"
        meal["name"] = "同名另一分店"
        self.trip["days"][1]["transports"][1]["duration_min"] = 60
        self.assertEqual(len(check(self.trip,self.work)),3)

    def test_return_overlap_and_cancelled_stop(self):
        self.trip["prebook"][-1]["depart_time"] = "13:45"
        self.work["retired_names"] = ["宽窄巷子"]
        self.assertEqual(len(check(self.trip,self.work)),2)

    def test_train_reference(self):
        station = self.trip["days"][0]["pois"][1]
        station.update(service_no="G1", cat="transport")
        self.trip["prebook"].append(dict(day=1,poi_idx=2,service_no="G1",depart_time=station["time"]))
        self.assertFalse(check(self.trip,self.work))
        self.trip["prebook"][-1]["depart_time"]="17:30"
        self.assertTrue(check(self.trip,self.work))

    def test_stale_html_and_chat_after_change(self):
        html = inject_trip_data(self.template,self.trip)
        md = render_trip_markdown(self.trip)
        self.assertFalse(verify_outputs(self.trip,html,md))
        self.trip["trip_name"] += "更新"
        self.assertEqual(len(verify_outputs(self.trip,html,md)),2)

    def test_no_hotel_needed(self):
        self.work["stay_choices"] = []
        trip = {"days":[dict(day=1,date="2026-09-18")]}
        self.assertFalse(check(trip,self.work))
        trip["days"].append(dict(day=2,date="2026-09-19"))
        self.work["stay_choices"] = [{"basis":"no_hotel","reason":"夜车","in":"2026-09-18","out":"2026-09-19"}]
        self.assertFalse(check(trip,self.work))


if __name__ == "__main__":
    unittest.main()
