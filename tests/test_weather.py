import copy
from datetime import datetime
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from validate import check_v6, check_v12
from check_plan import page_data, public_only
from render_html import inject_trip_data


class WeatherTests(unittest.TestCase):
    def test_no_weather_secrets_in_page(self):
        public_only({"weather_endpoint": "https://weather.example.org/weather"})
        for endpoint in ("https://weather.example.org/weather?key=oops", "https://user:pw@host/weather", "http://example.org/weather"):
            with self.assertRaises(ValueError):
                public_only({"weather_endpoint": endpoint})
        with self.assertRaises(ValueError):
            public_only({"days": [{"weather_points": [{"private_key": "secret"}]}]})
        public_only({"source_ref": "https://example.org/forecast?city=demo"})
        for url in ("https://example.org/?key=fixture", "https://example.org/?%74oken=fixture",
                    "https://example.org/#access_token=fixture", "https://user:fixture@example.org/",
                    "https://example.org/?qweatherKey=fixture", "https://example.org/#X-QW-Api-Key=fixture",
                    "https://example.org/?QWeather%5FAPI%5FKey=fixture",
                    "https://[bad.example.org/?signature=fixture"):
            with self.subTest(url=url), self.assertRaises(ValueError) as caught:
                public_only({"source_ref": "来源 " + url})
            self.assertNotIn("fixture", str(caught.exception))

    def test_hosted_qweather_transport_and_no_public_credentials(self):
        with self.assertRaises(ValueError):
            public_only({"note": "X-QW-Api-Key: sample"})
        for name in ("QWEATHER_API_KEY", "qweatherWebKey", "X-QW-Api-Key", "weatherApiKey", "qweather_host"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                public_only({"days": [{name: "fixture"}]})
        trip = json.loads((ROOT / "examples/chengdu-2026-09-18.json").read_text(encoding="utf-8"))
        template = (ROOT / "assets/template.html").read_text(encoding="utf-8")
        web = inject_trip_data(template, trip)
        self.assertIn("X-QW-Api-Key", web)
        self.assertIn("function weatherClient(", web)
        for private in ("privateRead(", "qauth(", "process.env", "ed25519-private", "WEATHER_SHARED", "open-meteo.com"):
            self.assertNotIn(private, web)
        trip["weather_endpoint"] = "https://weather.example.org/weather"
        self.assertNotIn("X-QW-Api-Key", inject_trip_data(template, trip))

    def test_render_omits_weather_query_points(self):
        trip = json.loads((ROOT / "examples/chengdu-2026-09-18.json").read_text(encoding="utf-8"))
        template = (ROOT / "assets/template.html").read_text(encoding="utf-8")
        trip["days"][0].update(weather_id="untrusted_fixture", weather_points=[
            dict(label="查询专用地标", center=[104.073456, 30.654321], adcode="519987")])
        for dynamic in (False, True):
            if dynamic:
                trip["weather_endpoint"] = "https://weather.example.org/weather"
            before = copy.deepcopy(trip)
            result = inject_trip_data(template, trip)
            self.assertEqual(trip, before)
            for private in ("查询专用地标", "104.073456", "30.654321", "519987", "untrusted_fixture"):
                self.assertNotIn(private, result)
            embedded = json.JSONDecoder().raw_decode(result.split("window.tripData = ", 1)[1])[0]
            self.assertNotIn("weather_points", embedded["days"][0])
            self.assertEqual("weather_id" in embedded["days"][0], dynamic)

    @unittest.skipUnless(shutil.which("node"), "Node is needed to compare the weather manifest")
    def test_manifest_matches_page_after_rounding_and_relocation(self):
        point = dict(label="\ufeff" + " 🌧" * 35, center=[112.125, 34.555], adcode="410303")
        trip = dict(weather_endpoint="https://weather.example.org/weather", days=[
            dict(day=1, date="2026-09-18", weather_points=[point]),
            dict(day=2, date="2026-09-19", region="示例城区", center=[103.9, 30.4])])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "trip.json"
            path.write_text(json.dumps(trip), encoding="utf-8")
            manifest = json.loads(subprocess.check_output(
                ["node", str(ROOT / "scripts/weather.cjs"), "manifest", str(path)]))
        expected = [day["weather_id"] for day in manifest["days"]]
        self.assertEqual(len(manifest["days"][0]["weather_points"][0]["label"]), 59)
        self.assertEqual([day["weather_id"] for day in page_data(trip)["days"]], expected)
        point["center"][0] += 1
        self.assertNotEqual(page_data(trip)["days"][0]["weather_id"], expected[0])

    def test_risk_words_and_unknown(self):
        day = dict(pois=[dict(weather_sensitive=True)],
                   plan_b=dict(trigger="有风险", alternative="室内", impact="改线"))
        self.assertEqual(check_v6(dict(day,weather="无雨"))["status"],"✅")
        self.assertEqual(check_v6(dict(day,weather="无雨雪"))["status"],"✅")
        self.assertNotIn("天气好",check_v6(day)["note"])
        for condition in ("大风", "道路结冰", "高温", "浓雾", "雨雪", "无雨但有雷电预警", "无降水，有8级阵风"):
            self.assertEqual(check_v6(dict(day,weather=condition))["status"],"❌")

    def test_24_hour_boundary(self):
        rows=[dict(item=k,category=k,checked_at="2026-01-01T11:00:00+08:00",
                   recheck_at="2026-01-04T18:00:00+08:00",source="official",source_ref="example",
                   status="verified") for k in ("price","transport","opening","weather")]
        trip=dict(weather_plan="行前核对",days=[dict(date="2026-01-03")],rechecks=rows)
        now=datetime.fromisoformat("2026-01-02T11:00:00+08:00")
        self.assertEqual(check_v12(trip,now)["status"],"✅")
        for invalid in ["2026-01-01T10:59:59+08:00","2026-01-02","2026-01-02T20:00:00+08:00"]:
            rows[-1]["checked_at"]=invalid
            self.assertEqual(check_v12(trip,now)["status"],"⚠️")
        rows[-1].update(category=" weather ", checked_at="2025-12-31T01:00:00+08:00")
        self.assertEqual(check_v12(trip, now)["status"], "⚠️")
        rows[-1]["checked_at"] = "2026-01-03T00:30:00+14:00"
        self.assertEqual(check_v12(trip, datetime.fromisoformat("2026-01-02T20:00:00+08:00"))["status"], "✅")
