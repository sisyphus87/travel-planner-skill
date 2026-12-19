from contextlib import redirect_stdout, redirect_stderr
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ota
import validate


class DomesticOTA(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        runtime = patch.object(ota, "RUNTIME", Path(tmp.name))
        runtime.start()
        self.addCleanup(runtime.stop)
        self.keys = {p: "fixture-" + p for p in ota.KEYS}
        self.hotel = dict(kind="hotel", city="郑州", name="示例酒店", date="2027-01-16",
                          checkout="2027-01-17", adults=2, rooms=1, bed="twin")

    def cli(self, kind, *options):
        args = ["ota", "search", kind, "--city", "郑州", "--date", "2027-01-16"]
        args += ["--origin", "杭州"] if kind in ("flight", "train") else ["--name", "示例酒店"]
        if kind == "hotel":
            args += ["--checkout", "2027-01-17", "--adults", "2", "--rooms", "1"]
        output = io.StringIO()
        with patch.object(ota, "credentials", return_value=self.keys), \
                patch.object(sys, "argv", args + list(options)), redirect_stdout(output):
            code = ota.main()
        return code, json.loads(output.getvalue())["results"]

    def test_provider_routing_and_priority(self):
        for kind in ("flight", "train", "ticket", "hotel"):
            expected = {"fliggy", "ctrip", "tongcheng"}
            if kind in ("hotel", "ticket"):
                expected.add("meituan")
            with self.subTest(kind=kind), patch.object(ota, "call", return_value={}) as call:
                code, results = self.cli(kind)
                self.assertEqual(code, 1)
                self.assertEqual({r["provider"] for r in results}, expected)
                self.assertEqual({c.args[0] for c in call.call_args_list}, expected)
                if kind == "hotel":
                    self.assertEqual(call.call_args_list[0].args[0], "tongcheng")
                    self.assertEqual(results[0]["provider"], "tongcheng")

    def test_only_requested_supported_providers(self):
        with patch.object(ota, "call", return_value={}) as call:
            _, rows = self.cli("hotel", "--providers", "ctrip", "fliggy", "fliggy")
            self.assertEqual([r["provider"] for r in rows], ["ctrip", "fliggy"])
            _, rows = self.cli("train", "--providers", "meituan", "tongcheng")
            self.assertEqual([r["provider"] for r in rows], ["tongcheng"])
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.cli("flight", "--providers", "meituan")
            self.assertEqual(call.call_count, 3)

    def test_daily_limit_continues_current_and_later_searches(self):
        calls = []
        def respond(p, key, q):
            calls.append(p)
            if p == "ctrip":
                return {"result": {"content": '{"error":"Per-token daily limit exceeded (50)."}'}}
            if p == "tongcheng":
                return {"data": {"hotelDataList": [{"hotelList": [{"name":"示例酒店","price":"199"}]}]}}
            if p == "fliggy":
                return {"data": {"itemList": [{"name":"示例酒店","price":"188"}]}}
            return {"data":"房型待核"}
        with patch.object(ota, "call", side_effect=respond):
            code, rows = self.cli("hotel")
            self.assertEqual(code, 0)
            self.assertEqual([r["status"] for r in rows], ["ok","ok","response","quota"])
            self.assertEqual(rows[0]["rows"][0]["display_price"], "199")
            self.assertEqual(rows[-1]["quota_period"], "day")
            self.assertTrue(rows[-1]["pause_recorded"])
            self.assertNotIn(self.keys["ctrip"], (ota.RUNTIME/"ctrip-daily-limit").read_text())
            calls.clear()
            code, rows = self.cli("flight")
            self.assertEqual(code, 0)
            self.assertEqual(set(calls), {"fliggy", "tongcheng"})
            self.assertTrue(rows[-1]["skipped"])
            self.assertFalse(ota.daily_limit("ctrip", "hotel", "new-key", ota.dt.datetime.now(ota.CHINA).date()))
            tomorrow = ota.dt.datetime.now(ota.CHINA).date() + ota.dt.timedelta(days=1)
            self.assertFalse(ota.daily_limit("ctrip", "hotel", self.keys["ctrip"], tomorrow))

    def test_rate_limit_is_not_a_quote_or_day_long_pause(self):
        for raw in ({"result":'{"error":"Per-token minute limit exceeded (5)."}'},
                    {"error":"Per-token minute limit exceeded (5)."},
                    {"result":{"error":"Per-token minute limit exceeded (5)."}}):
            with patch.object(ota, "call", return_value=raw):
                code, rows = self.cli("hotel", "--providers", "ctrip")
            self.assertEqual((code,rows[0]["status"],rows[0]["quota_period"]), (1,"quota","minute"))
            self.assertFalse(rows[0].get("skipped"))
        with patch.object(ota, "call", side_effect=HTTPError("https://example.org",429,"",{},io.BytesIO())):
            result = ota.lookup("ctrip", self.keys, self.hotel)
            self.assertEqual(result["status"], "quota")
            self.assertNotIn("quota_period", result)
        self.assertFalse((ota.RUNTIME/"ctrip-daily-limit").exists())

    def test_daily_http_429_and_unwritable_marker_do_not_block_other_sources(self):
        body = io.BytesIO("当日查询额度已用完".encode())
        def respond(p, key, q):
            if p == "ctrip":
                raise HTTPError("https://example.org", 429, "", {}, body)
            return {"data":"门票候选"}
        with patch.object(ota, "atomic", side_effect=PermissionError), \
                patch.object(ota, "call", side_effect=respond):
            code, rows = self.cli("ticket", "--providers", "ctrip", "meituan")
        self.assertEqual(code, 0)
        self.assertEqual(rows[0]["quota_period"], "day")
        self.assertFalse(rows[0]["pause_recorded"])
        self.assertEqual(rows[1]["status"], "response")

    def test_partial_configuration_and_failed_hotel_first_source(self):
        self.keys = {p: "" for p in self.keys}
        self.keys["meituan"] = "fixture-meituan"
        with patch.object(ota, "credentials", return_value=self.keys), patch.object(sys, "argv", ["ota","status"]), \
                redirect_stdout(io.StringIO()):
            self.assertEqual(ota.main(), 0)
        with patch.object(ota, "call", return_value={"data":"双床房"}) as call:
            code, rows = self.cli("hotel")
            self.assertEqual(code, 0)
            self.assertEqual(rows[0]["status"], "missing")
            self.assertEqual(call.call_count, 1)
            self.assertEqual(call.call_args.args[0], "meituan")

    def test_config_permissions_and_precedence(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            f = Path(tmp)/"config"
            with patch.object(ota, "CONFIG", f):
                f.write_text("TRIPAI_API_KEY=fixture\n")
                f.chmod(0o644)
                with self.assertRaises(ValueError):
                    ota.credentials()
                f.chmod(0o600)
                self.assertEqual(ota.credentials()["ctrip"], "fixture")
                os.environ["TRIPAI_API_KEY"] = "override"
                self.assertEqual(ota.credentials()["ctrip"], "override")

    def test_missing_or_expired_credentials(self):
        with patch.object(ota,"call") as call:
            self.assertEqual(ota.lookup("ctrip", {"ctrip":""}, self.hotel)["status"], "missing")
            call.assert_not_called()
            call.side_effect = HTTPError("https://example.org",401,"",{},None)
            response = ota.lookup("ctrip", self.keys, self.hotel)
            self.assertEqual(response["status"], "reauthorize")
            self.assertEqual(response["action"], ota.LINKS["ctrip"])
        self.assertEqual(ota.parse("meituan",self.hotel,{"code":4,"msg":"Token 已过期"})["status"],"reauthorize")
        self.assertEqual(ota.parse("tongcheng",self.hotel,{"code":0,"data":{"code":"3","message":"额度不足"}})["status"],"quota")

    def test_only_one_secret_in_each_request(self):
        for p in ("tongcheng","meituan","ctrip","amap"):
            with patch.object(ota,"request") as send:
                ota.call(p,self.keys[p],self.hotel)
                args = str(send.call_args)
                self.assertIn(self.keys[p],args)
                self.assertFalse(any(v in args for k,v in self.keys.items() if k!=p))
        with patch.object(ota,"fly_ready",return_value=True), patch.object(ota.subprocess,"run") as run:
            run.return_value.stdout = '{}'
            ota.call("fliggy",self.keys["fliggy"],self.hotel)
            self.assertNotIn(self.keys["fliggy"],str(run.call_args.args))
            self.assertEqual(run.call_args.kwargs["env"]["FLYAI_API_KEY"],self.keys["fliggy"])
            self.assertNotIn("TRIPAI_API_KEY",run.call_args.kwargs["env"])

    def test_credential_echo_and_provider_failure(self):
        def call(p, key, q):
            if p=="tongcheng":
                raise OSError(key)
            return {"result":"候选报价 " + key, "state":{"token":key}}
        output=io.StringIO()
        args=["ota","search","train","--date","2027-01-16","--city","郑州","--origin","杭州",
              "--providers","tongcheng","ctrip"]
        with patch.object(ota,"credentials",return_value=self.keys), patch.object(ota,"call",side_effect=call), \
                patch.object(sys,"argv",args), redirect_stdout(output):
            self.assertEqual(ota.main(),0)
        self.assertNotIn("fixture-",output.getvalue())
        self.assertNotIn("token",output.getvalue())
        self.assertEqual([r["status"] for r in json.loads(output.getvalue())["results"]],["network_error","response"])

    def test_train_and_ticket_stop_after_first_candidate_without_parallel_requests(self):
        for kind, first, raw in [
            ("train", "fliggy", {"data": {"itemList": [{"trainNo": "G1"}]}}),
            ("ticket", "meituan", {"data": "景区成人票 80 元，双人联票 150 元"}),
        ]:
            with self.subTest(kind=kind), patch.object(ota, "call", return_value=raw) as call, \
                    patch.object(ota.concurrent.futures, "ThreadPoolExecutor") as pool:
                code, results = self.cli(kind)
                self.assertEqual(code, 0)
                self.assertEqual([r["provider"] for r in results], [first])
                self.assertEqual([c.args[0] for c in call.call_args_list], [first])
                pool.assert_not_called()

    def test_train_skips_exhausted_channel_only_for_that_product(self):
        def reply(p, key, q):
            if p == "fliggy" and q["kind"] == "train":
                return {"error": "今日查询额度已用尽"}
            if p == "tongcheng":
                return {"data": {"trainDataList": [{"trainList": [{"trainNo": "G3"}]}]}}
            return {}

        with patch.object(ota, "call", side_effect=reply) as call:
            _, first = self.cli("train")
            self.assertEqual([r["provider"] for r in first], ["fliggy", "tongcheng"])
            self.assertTrue(first[0]["pause_recorded"])
            _, second = self.cli("train")
            self.assertTrue(second[0]["skipped"])
            self.cli("flight", "--providers", "fliggy")
            self.assertEqual([c.args[0] for c in call.call_args_list],
                             ["fliggy", "tongcheng", "tongcheng", "fliggy"])
            self.keys["fliggy"] = "fixture-changed"
            self.cli("train")
            self.assertEqual(call.call_args_list[-2].args[0], "fliggy")

    def test_transfer_only_skips_direct_only_and_checks_explicit_order(self):
        q = dict(kind="train", origin="杭州", city="郑州", date="2027-01-16", transfer_only=True)
        self.assertEqual(ota.fly_args(q)[-2:], ["--journey-type", "2"])
        self.assertIn("仅查中转", ota.query_text(q))
        direct = {"data": {"itemList": [{"trainNo": "G1"}]}}
        legs = [{"trainNo": "G2"}, {"trainNo": "G3"}]
        transfer = {"data": {"trainDataList": [{"trainList": [{"segmentList": legs}]}]}}
        with patch.object(ota, "call", side_effect=[direct, transfer]) as call:
            _, results = self.cli("train", "--transfer-only")
            self.assertEqual([r["provider"] for r in results], ["fliggy", "tongcheng"])
            self.assertEqual(call.call_count, 2)
        with patch.object(ota, "call", return_value=transfer) as call:
            self.cli("train", "--providers", "tongcheng", "ctrip")
            self.assertEqual([c.args[0] for c in call.call_args_list], ["tongcheng"])
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.cli("ticket", "--transfer-only")

    def test_ticket_only_falls_through_as_needed(self):
        for first in ({"data": "暂无可售门票"}, {"error": "分钟限流"}, TimeoutError()):
            with self.subTest(first=first), patch.object(ota, "call", side_effect=[
                first, {"data": {"itemList": [{"title": "示例酒店景区门票"}]}}
            ]) as call:
                _, results = self.cli("ticket")
                self.assertEqual([c.args[0] for c in call.call_args_list], ["meituan", "fliggy"])
                self.assertEqual(results[-1]["status"], "ok")
        with patch.object(ota, "call", return_value={"data": "暂无可售门票"}) as call:
            self.cli("ticket", "--providers", "meituan")
            self.assertEqual(call.call_count, 1)

    def test_hotel_missing_on_one_platform_keeps_single_source_listing(self):
        def reply(p, key, q):
            return {"data": "示例民宿一晚 218 元"} if p == "meituan" else {}

        with patch.object(ota, "call", side_effect=reply):
            code, results = self.cli("hotel")
        self.assertEqual(code, 0)
        self.assertEqual([r["status"] for r in results], ["empty", "empty", "response", "empty"])
        self.assertEqual(results[2]["text"], "示例民宿一晚 218 元")
        self.assertEqual(ota.comparisons(results, self.hotel), [])

    def test_display_price_is_not_confirmed(self):
        masked = {"data":"1成人0儿童入住 **1晚共￥5XX** 未含税","code":0}
        flags=ota.parse("meituan",self.hotel,masked)["flags"]
        self.assertEqual(flags,["masked","occupancy_conflict","tax_excluded"])
        self.assertFalse(ota.parse("meituan",self.hotel,{"data":"**¥90**"})["flags"])
        self.assertEqual(ota.parse("fliggy",self.hotel,{"systemMessage":"体验模式"})["status"],"trial")
        self.assertIsNone(ota.safe_link("https://example.org/?token=test"))

    def test_tc_ticket_exact_name_fallback(self):
        q={"kind":"ticket","city":"洛阳","name":"龙门石窟"}
        failed={"code":0,"data":{"code":"3","message":"下游服务调用失败: null"}}
        rows=[{"name":"龙门石窟讲解","price":"15"},{"name":"龙门石窟","price":"90"}]
        data={"sceneryDataList":[{"sceneryList":rows}]}
        with patch.object(ota,"call",side_effect=[failed,{"code":0,"data":{"code":"0","data":data}}]):
            r=ota.lookup("tongcheng",self.keys,q)
            self.assertEqual(r["status"],"city_reference")
            self.assertFalse(r["date_verified"])
            self.assertEqual([i["display_price"] for i in r["rows"]],["90"])

    def test_price_provenance(self):
        price=dict(source="fliggy-api",min=300,unit="night",source_ref="酒店日期查询",
                   checked_at="2026-12-12T12:00:00+08:00",quote_scope="verified")
        self.assertIsNone(validate._valid_price_field(price,"test"))
        for change in (dict(quote_scope="reference"),dict(min="5XX"),dict(checked_at=""),dict(source_ref="")):
            self.assertIsNotNone(validate._valid_price_field(dict(price,**change),"test"))
        self.assertTrue(validate.check_v10({"party_size":2,"hotel":{"price":dict(price,min="5xx")}})["errors"])

    def test_matches_require_exact_name_or_full_route(self):
        group=[{"provider":p,"status":"ok","rows":[ota.make_row("hotel",{"name":"示例酒店","price":"500"})]} for p in ota.OTA[:2]]
        self.assertEqual(ota.comparisons(group,self.hotel)[0]["scope"],"reference_only")
        group[0]["rows"][0]["name"]="示例酒店分店"
        self.assertFalse(ota.comparisons(group,self.hotel))
        seg=dict(marketingTransportNo="G1",depDateTime="2027-01-16 10:00",arrDateTime="2027-01-16 11:00")
        row=ota.make_row("train",dict(journeys=[dict(segments=[seg,dict(seg,marketingTransportNo="G2")])],price="50"))
        self.assertEqual(len(row["segments"]),2)
        group[0]["rows"]=[row]
        group[1]["rows"]=[dict(row,segments=row["segments"][:1])]
        self.assertFalse(ota.comparisons(group,dict(self.hotel,kind="train")))

    def test_expired_products_are_not_expired_accounts(self):
        for text in ("门票过期不可使用", "优惠券已失效", "expired offer", "里程积分额度已用完", "房券过期不退","普通价 200 元，会员价需要登录才能查看"):
            self.assertEqual(ota.parse("meituan",self.hotel,{"data":text})["status"],"response",text)
        for text in ("授权已失效", "Token expired", "invalid api key", "登录已过期","令牌错误","TOKEN_EXPIRED"):
            self.assertEqual(ota.parse("ctrip",self.hotel,{"result":text})["status"],"reauthorize",text)

    def test_protocol_errors_override_offer_prose(self):
        for code,expected in [(401,"reauthorize"),(403,"access_denied"),(429,"quota"),(503,"upstream_error")]:
            err={"code":code,"message":"体验模式 Token 已过期"}
            for raw in (err,{"result":err},{"result":{"content":json.dumps(err)}}):
                self.assertEqual(ota.parse("ctrip",self.hotel,raw)["status"],expected)
        self.assertEqual(ota.parse("meituan",self.hotel,{"data":"尚未开售"})["status"],"not_on_sale")

    def test_trial_never_stops_sequential_lookup(self):
        for provider in ("meituan","ctrip"):
            with patch.object(ota,"call",side_effect=[{"data":"体验模式，门票 100 元","result":{"content":"体验模式"}},
                                                     {"data":{"itemList":[{"name":"示例酒店","ticketPrice":"120"}]}}]) as calls:
                code,rows=self.cli("ticket","--providers",provider,"fliggy")
                self.assertEqual([r["status"] for r in rows],["trial","ok"])
                self.assertEqual(calls.call_count,2)
                self.assertEqual(code,0)
        with patch.object(ota,"call",return_value={"data":"体验模式，门票 100 元"}):
            self.assertEqual(self.cli("ticket","--providers","meituan")[0],1)
