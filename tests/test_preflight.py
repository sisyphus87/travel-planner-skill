"""Offline checks for the planning gate. No real credentials or network."""
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import call, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import preflight as pf


def results(rows):
    return {row["id"]: row["status"] for row in rows}


class PlanningPreflight(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        for mock in (patch.dict(os.environ, {"HOME": folder.name, "PATH": ""}, clear=True),
                     patch.object(pf.ota, "CONFIG", self.home / ".travel-planner/config"),
                     patch.object(pf.ota, "RUNTIME", self.home / "ota"),
                     patch.object(pf.ota, "request", side_effect=AssertionError("network"))):
            mock.start()
            self.addCleanup(mock.stop)
        self.keys = {p: "sample-private-" + p for p in pf.ota.KEYS}

    def test_all_missing_reported_together(self):
        with patch.object(pf, "run", return_value=None):
            rows = results(pf.check(live=True, local_only=True))
        for name in ["xhs", "amap", "guide", *["ota." + k for k in pf.ota.KINDS]]:
            self.assertEqual(rows[name], "blocked")
        for name in [*pf.ota.OTA, "fliggy.runtime", "guide.qa", "weather.amap", "weather.qweather"]:
            self.assertEqual(rows[name], "limited")
        self.assertEqual(rows["web.food"], "pending")
        self.assertEqual(rows["pages"], "skipped")

    def test_offline_no_providers_called_and_web_not_verified(self):
        with patch.object(pf.ota, "credentials", return_value=self.keys), \
             patch.object(pf.ota, "fly_ready", return_value=True), \
             patch.object(pf, "node_version", return_value=22), \
             patch.object(pf, "run", return_value="ok"), patch.object(pf, "xhs_json") as rpc:
            rows = pf.check(["amap", "ota", "weather", "web", "xhs"])
        rpc.assert_not_called()
        self.assertNotIn("sample-private", json.dumps(rows))
        status = results(rows)
        for name in (*pf.ota.KEYS, "weather.qweather", "weather.amap", "ota.ticket"):
            self.assertEqual(status[name], "configured")
        for name in ("web.official", "web.food", "web.reviews"):
            self.assertEqual(status[name], "pending")

    def test_quota_scoped_by_channel_and_product(self):
        date = pf.datetime.now(pf.ota.CHINA).date()
        pf.ota.daily_limit("meituan", "ticket", self.keys["meituan"], date, record=True)
        with patch.object(pf.ota, "fly_ready", return_value=True):
            status = results(pf.channels(self.keys, 22, ["hotel", "ticket", "train"], None))
            self.assertEqual(status["ota.ticket"], "limited")
            self.assertEqual(status["ota.hotel"], "configured")
            self.assertEqual(status["ota.train"], "configured")
            only = results(pf.channels(self.keys, 22, ["ticket"], ["meituan"]))
            self.assertEqual(only["ota.ticket"], "blocked")
            self.assertNotIn("ctrip", only)
            self.keys["meituan"] = "renewed"
            self.assertEqual(results(pf.channels(self.keys, 22, ["ticket"], ["meituan"]))["ota.ticket"], "configured")

    def test_unsupported_provider_is_not_an_auth_or_quota_issue(self):
        with patch.object(pf.ota, "daily_limit") as limit:
            rows = list(pf.channels(self.keys, 22, ["train"], ["meituan"]))
            limit.assert_not_called()
        self.assertEqual(results(rows), {"ota.train": "blocked"})
        self.assertIn("不支持", rows[0]["detail"])
        self.assertNotIn("额度", rows[0]["action"])

    def test_flyai_runtime_problem_does_not_mask_other_providers(self):
        with patch.object(pf.ota, "fly_ready", side_effect=PermissionError()):
            rows = results(pf.channels(self.keys, 22, ["train"], None))
        self.assertEqual(rows["fliggy.runtime"], "limited")
        self.assertEqual(rows["ota.train"], "configured")
        self.assertNotIn("meituan", rows)

    def test_cli_scoping_and_exit_codes(self):
        script = ROOT / "scripts/preflight.py"
        for code, args, env in [(2, [], {}), (1, [], {"TRIPAI_API_KEY": "sample-private"}),
                                (0, ["--providers", "ctrip"], {"TRIPAI_API_KEY": "sample-private"})]:
            out = subprocess.run([sys.executable, str(script), "--only", "ota", "--kinds", "train", *args],
                                 env={**os.environ, **env}, text=True, capture_output=True)
            self.assertEqual(out.returncode, code, out.stderr)
            self.assertNotIn("sample-private", out.stdout + out.stderr)
            report = results(json.loads(out.stdout))
            self.assertIn("ota.train", report)
            self.assertFalse({"amap", "xhs", "ota.ticket", "meituan", "guide"}.intersection(report))

    def test_unsafe_config_does_not_hide_other_checks(self):
        path = pf.ota.CONFIG
        path.parent.mkdir()
        path.write_text("TRIPAI_API_KEY=sample-private")
        path.chmod(0o644)
        rows = pf.check(["ota", "web", "weather", "xhs"])
        self.assertNotIn("sample-private", json.dumps(rows))
        self.assertEqual(results(rows)["config"], "blocked")
        self.assertIn("web.reviews", results(rows))
        self.assertIn("xhs", results(rows))

    def test_amap_requires_coordinates_and_route_time(self):
        poi = {"infocode": "10000", "pois": [{"location": "104.0658,30.6574"}]}
        route = {"status": "1", "route": {"paths": [{"duration": "0"}]}}
        for duration, expected in (("0", "blocked"), ("384", "verified")):
            route["route"]["paths"][0]["duration"] = duration
            with patch.object(pf.ota, "request", side_effect=[poi, route]) as req:
                self.assertEqual(pf.amap("sample-private", True)["status"], expected)
                self.assertEqual(req.call_count, 2)
        for response in ({"infocode": "10000", "pois": [{}]}, {"infocode": "10001"},
                         {"infocode": "10003"}, http.client.IncompleteRead(b"sample-private")):
            with patch.object(pf.ota, "request", side_effect=[response]) as req:
                check = pf.amap("sample-private", True)
                self.assertEqual(check["status"], "blocked")
                self.assertNotIn("sample-private", json.dumps(check))
                req.assert_called_once()

    def test_login_only_once_and_reject_wrong_identity(self):
        state = self.home / ".local/share/travel-planner/xhs/state.json"
        state.parent.mkdir(parents=True)
        state.touch()
        tools = ["check_login_status", "search_feeds", "get_feed_detail", "ask_diandian"]
        status = {"account_bound": True, "tools": tools}
        for message, error, expected in [("已登录", False, "blocked"), ("与绑定不符", True, "blocked"),
                                         ("已登录，小红书号与本机绑定一致：", True, "blocked"),
                                         ("已登录，小红书号与本机绑定一致：", False, "verified")]:
            result = dict(content=[dict(text=message + "sample-private")], isError=error)
            with patch.object(pf, "xhs_json", side_effect=[status, result]) as rpc:
                rows = list(pf.xhs(True, local_only=True))
                self.assertEqual(results(rows)["xhs"], expected)
                self.assertNotIn("sample-private", json.dumps(rows))
                self.assertEqual(rpc.call_args_list, [call("status"), call("call", "check_login_status")])
        with patch.object(pf, "xhs_json", return_value={"tools": tools[:2]}) as rpc:
            self.assertEqual(results(pf.xhs(True, False))["xhs"], "blocked")
            rpc.assert_called_once_with("preflight")

    def test_unbound_login_never_accepts_challenge_or_exposes_name(self):
        tools = ["check_login_status", "search_feeds", "get_feed_detail"]
        for extra, expected in [("，用户名 sample-private", "verified"), ("\n请完成安全验证", "blocked")]:
            status = {"account_bound": False, "tools": tools}
            reply = {"content": [{"text": "✅ 已登录" + extra}]}
            with patch.object(Path, "is_file", return_value=True), \
                 patch.object(pf, "xhs_json", side_effect=[status, reply]):
                rows = list(pf.xhs(True, False))
                self.assertNotIn("sample-private", json.dumps(rows))
                self.assertEqual(results(rows)["xhs"], expected)
                self.assertEqual(results(rows)["xhs.diandian"], "limited")

    def test_weather_only_does_not_require_ota_and_train_omits_reviews(self):
        with patch.object(pf.ota, "credentials", side_effect=ValueError()), \
             patch.object(pf, "node_version", return_value=22), patch.object(pf, "run", return_value="ok"):
            status = results(pf.check(["weather"]))
            self.assertEqual(status, {"weather.qweather": "configured", "weather.amap": "limited"})
        status = results(pf.check(["ota", "web"], kinds=["train"]))
        self.assertIn("web.official", status)
        self.assertNotIn("web.reviews", status)
        self.assertNotIn("web.food", status)

    def test_local_only_does_not_read_pages_and_live_only_checks(self):
        with patch.object(pf, "pages") as pages:
            self.assertEqual(results(pf.check(["pages"], live=True, local_only=True))["pages"], "skipped")
            pages.assert_not_called()
        with patch("publish_pages.settings", return_value={"enabled": True}), \
             patch.object(pf.shutil, "which", return_value="/available"), \
             patch.object(pf, "run", return_value="sample-private") as proc:
            report = pf.pages(True)
            self.assertEqual(report["status"], "verified")
            self.assertNotIn("sample-private", json.dumps(report))
            self.assertEqual(proc.call_args.args[-1], "--check")
