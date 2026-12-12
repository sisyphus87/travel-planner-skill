from contextlib import redirect_stdout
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
        self.keys = {p: "fixture-" + p for p in ota.KEYS}
        self.hotel = dict(kind="hotel", city="郑州", name="示例酒店", date="2027-01-16",
                          checkout="2027-01-17", adults=2, rooms=1, bed="twin")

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
              "--providers","ctrip","tongcheng"]
        with patch.object(ota,"credentials",return_value=self.keys), patch.object(ota,"call",side_effect=call), \
                patch.object(sys,"argv",args), redirect_stdout(output):
            self.assertEqual(ota.main(),0)
        self.assertNotIn("fixture-",output.getvalue())
        self.assertNotIn("token",output.getvalue())
        self.assertEqual([r["status"] for r in json.loads(output.getvalue())["results"]],["response","network_error"])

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
