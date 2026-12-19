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
import io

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
        with patch.object(pf, "run", return_value=None), patch.object(pf, "ROOT", self.home):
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
            rpc.assert_called_once_with("status")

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
             patch("publish_pages.check_deployment", return_value="built") as proc:
            report = pf.pages(True)
            self.assertEqual(report["status"], "verified")
            self.assertNotIn("sample-private", json.dumps(report))
            proc.assert_called_once_with({"enabled": True})

    def test_web_by_purpose_with_amap_and_outdoor(self):
        for kinds, expected in [(["train"], ["web.official"]), (["ticket"], ["web.official"]),
                                (["hotel"], ["web.official", "web.reviews"])]:
            rows = pf.check(["amap", "web", "ota"], kinds=kinds)
            self.assertEqual([r["id"] for r in rows if r["id"].startswith("web.")], expected)
        rows = pf.check(["web"], web=["food", "food"], outdoor=["hike","cycling","hike"])
        self.assertEqual(results(rows), {"web.food":"pending","outdoor.hike":"pending","outdoor.cycling":"pending"})
        self.assertEqual([(v["primary"], v["fallback"]) for v in rows[1:]],
                         [("bulu","sixfoot"), ("xingzhe","sixfoot")])
        report = pf.summarize(rows)
        self.assertFalse(report["needs_user"])
        self.assertEqual(set(report["first_use"]), set(results(rows)))

    def test_summary_deferred_quota_and_known_blockers_only(self):
        rows = [pf.item("xhs","blocked","登录",user="login"), pf.item("ota.hotel","limited","额度"),
                pf.item("web.food","pending","餐饮")]
        report = pf.summarize(rows, needs=["xhs.login","bulu.login","bulu.login"])
        self.assertEqual(list(report["needs_user"]), ["xhs.login","bulu.login"])
        self.assertEqual(report["paused"], ["xhs","bulu"])
        self.assertIn("ota.hotel", report["assistant"])
        report = pf.summarize(rows, needs=["bulu.login","bulu.verify"], notified=["xhs.login","bulu.login"])
        self.assertEqual(list(report["needs_user"]), ["bulu.verify"])

    def test_stronger_challenge_replaces_generic_login_and_quota_is_not_a_login(self):
        report=pf.summarize([],needs=["bulu.login","bulu.debug","bulu.verify","xhs.login","xhs.verify"])
        self.assertEqual(set(report["needs_user"]),{"bulu.debug","xhs.verify"})
        self.assertFalse(pf.summarize([],needs=["bulu.login","xhs.window"],
                                      notified=["bulu.debug","xhs.login"])["needs_user"])
        with patch.object(pf.ota,"fly_ready",return_value=True):
            rows=list(pf.channels(dict.fromkeys(self.keys,""),22,["ticket","train","flight"],None))
        self.assertEqual(list(pf.summarize(rows)["needs_user"]),["fliggy.configure"])
        self.assertEqual(list(pf.summarize(rows,needs=["ctrip.configure"])["needs_user"]),["ctrip.configure"])

    def test_existing_handoff_scopes_do_not_hide_independent_checks(self):
        rows=pf.check(["web"],web=["food","official"],outdoor=["hike","cycling"])
        report=pf.summarize(rows,needs=["bulu.login","web.food"],notified=["bulu.login"])
        self.assertEqual(report["paused"],["bulu","web.food"])
        self.assertEqual(list(report["needs_user"]),["web.food"])
        self.assertNotIn("web.food",report["first_use"])
        self.assertIn("web.official",report["first_use"])
        self.assertIn("首选暂停",report["first_use"]["outdoor.hike"])
        self.assertIn("六只脚",report["first_use"]["outdoor.hike"])
        self.assertIn("行者",report["first_use"]["outdoor.cycling"])
        report=pf.summarize(rows,needs=["bulu.debug","sixfoot.verify"])
        self.assertIn("均已暂停",report["first_use"]["outdoor.hike"])

    def test_native_popup_merged_and_never_restores_status(self):
        for notified in [[], ["--notified","bulu.login","xhs.verify"]]:
            argv = ["preflight","--only","web","--popup","--need","bulu.login","xhs.verify","bulu.login",*notified]
            with patch.object(sys,"argv",argv), patch.object(sys,"stdout",new_callable=io.StringIO) as out, \
                 patch.object(pf, "notify", return_value=True) as dialog:
                self.assertEqual(pf.main(),2)
                result=json.loads(out.getvalue())
                self.assertEqual(dialog.call_count, 0 if notified else 1)
                if not notified:
                    self.assertEqual(dialog.call_args.args[0].count("两步路"),1)
                    self.assertEqual(len(result["needs_user"]),2)
                    self.assertTrue(result["popup_acknowledged"])

    def test_one_available_ota_needs_no_new_login_otherwise_one_suffices(self):
        keys = dict.fromkeys(self.keys,"")
        with patch.object(pf.ota, "fly_ready", return_value=True):
            rows=list(pf.channels(keys,22,["ticket","train"],["tongcheng","ctrip"]))
            self.assertEqual(list(pf.summarize(rows)["needs_user"]),["tongcheng.configure"])
            keys["ctrip"]="sample-private"
            rows=list(pf.channels(keys,22,["ticket","train"],["tongcheng","ctrip"]))
            self.assertFalse(pf.summarize(rows)["needs_user"])
            self.assertNotIn("sample-private",json.dumps(pf.summarize(rows)))

    def test_busy_does_not_trigger_login_and_status_never_checks_releases(self):
        for phase in ("login","window","other"):
            busy={"action":"busy","operation":phase}
            status={"tools":["check_login_status","get_feed_detail","search_feeds"], "account_bound":True}
            for replies in ([busy],[status,busy]):
                with patch.object(Path,"is_file",return_value=True), patch.object(pf,"xhs_json",side_effect=replies) as cmd:
                    rows=list(pf.xhs(True,False))
                self.assertEqual(rows[-1]["status"],"blocked")
                self.assertEqual(cmd.call_args_list[0],call("status"))
                self.assertEqual(cmd.call_count,len(replies))
                self.assertEqual(list(pf.summarize(rows)["needs_user"]),{"login":["xhs.window"],"window":["xhs.profile"],"other":[]}[phase])

    def test_identity_challenge_precedes_success_and_no_echo(self):
        status={"tools":["check_login_status","get_feed_detail","search_feeds"], "account_bound":True}
        for message,action in [("当前小红书号与绑定不符","identity"),("未登录","login"),
                               ("已登录，小红书号与本机绑定一致：请完成安全验证","verify"),
                               ("无法确认小红书身份或页面需要验证","verify")]:
            with patch.object(Path,"is_file",return_value=True), patch.object(pf,"xhs_json",
                    side_effect=[status,{"content":[{"text":message+"sample-private"}]}]):
                report=pf.summarize(list(pf.xhs(True,False)))
                self.assertEqual(list(report["needs_user"]),["xhs."+action])
                self.assertNotIn("sample-private",json.dumps(report))

    def test_all_content_blocks_checked_and_network_failure_never_triggers_login(self):
        state={"tools":["check_login_status","get_feed_detail","search_feeds"],"account_bound":True}
        for content, expected in [
                (["已登录，小红书号与本机绑定一致：sample-private","需安全验证"],["xhs.verify"]),
                (["网络连接超时 sample-private"],[])]:
            with patch.object(Path,"is_file",return_value=True), patch.object(pf,"xhs_json",
                    side_effect=[state,{"content":[{"text":v} for v in content]}]):
                report=pf.summarize(list(pf.xhs(True,False)))
                self.assertEqual(list(report["needs_user"]),expected)
                self.assertNotIn("sample-private",json.dumps(report))

    def test_probe_does_not_forward_other_service_credentials(self):
        secrets = dict(GH_TOKEN="sample",GITHUB_TOKEN="sample",MCP_AMAP_API_KEY="sample",
                       CUSTOM_TOKEN="sample",TRIPAI_API_KEY="sample",NODE_OPTIONS="sample")
        with patch.dict(os.environ,**secrets, NODE_PATH="tools", CHROME_PATH="browser"), \
             patch.object(subprocess,"run",return_value=subprocess.CompletedProcess([],0,b"")) as run:
            pf.run("node","file")
        env=run.call_args.kwargs["env"]
        self.assertFalse(secrets.keys() & env.keys())
        self.assertEqual((env["NODE_PATH"],env["CHROME_PATH"]),("tools","browser"))

    def test_missing_optional_or_mapped_asset_detected_at_preflight(self):
        read=Path.read_text
        for name in ("map.css","reading.html","reading.css","ledger.js","preparation.css","weather-web.js"):
            def missing(p,*args,**kwargs):
                if p.name == name:
                    raise FileNotFoundError
                return read(p,*args,**kwargs)
            with patch.object(Path,"read_text",missing), patch.object(pf,"run",return_value="ok"):
                self.assertEqual(results(pf.guide())["guide"],"blocked",name)

    def test_pages_error_separate_from_login(self):
        import publish_pages as pages
        cfg={"repository":"example/path"}
        for status in ("errored","building","queued","unknown","built"):
            with patch.object(pages,"settings",return_value=cfg), patch.object(pages,"target"), \
                 patch.object(pages,"api",return_value={"status":status}), patch.object(pf.shutil,"which",return_value=True):
                row=pf.pages(True)
                self.assertEqual(row["status"],"verified" if status=="built" else "limited")
                self.assertIn("权限",row["detail"])
                self.assertFalse(pf.summarize([row])["needs_user"])
