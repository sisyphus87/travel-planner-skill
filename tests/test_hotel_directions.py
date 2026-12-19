"""Synthetic direction responses. Do not call the live service or inspect a real account."""
from pathlib import Path
import os
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import add_hotel_legs as legs
import ota


class Directions(unittest.TestCase):
    route = ("fixture", "driving", (110,30), (110.02,30.01), "示例")

    def test_amap_file_and_env_share_precedence_and_security_checks(self):
        with TemporaryDirectory() as folder, patch.dict(os.environ, {}, clear=True), \
             patch.object(ota, "CONFIG", Path(folder)/"config"):
            path=ota.CONFIG
            path.write_text("MCP_AMAP_API_KEY=file-alt\nAMAP_MCP_KEY=file-main")
            path.chmod(0o644)
            with self.assertRaises(SystemExit):
                legs.load_amap_key()
            path.chmod(0o600)
            self.assertEqual(legs.load_amap_key(),"file-main")
            with patch.dict(os.environ,MCP_AMAP_API_KEY="alt"):
                self.assertEqual(legs.load_amap_key(),"alt")
                with patch.dict(os.environ,AMAP_MCP_KEY="main"):
                    self.assertEqual(legs.load_amap_key(),"main")
            link=path.with_name("link")
            link.symlink_to(path)
            with patch.object(ota,"CONFIG",link), self.assertRaises(SystemExit):
                legs.load_amap_key()

    def test_auth_rate_network_and_invalid_data_do_not_try_other_modes(self):
        for response, message in [(HTTPError("https://example.invalid/?key=fixture",401,"",{},None),"凭据"),
                                  ({"status":"0","infocode":"10005"},"权限"),
                                  ({"status":"0","infocode":"10003"},"限额"),
                                  (TimeoutError("fixture"),"超时"),
                                  ({"status":"1","route":{"paths":[{}]}},"字段"),
                                  ({"status":"1","route":{"paths":[{"duration":"0"}]}},"时长")]:
            with patch.object(ota,"request",side_effect=[response]) as request, self.assertRaisesRegex(RuntimeError,message) as e:
                legs.amap_direction(*self.route)
            self.assertNotIn("fixture",str(e.exception))
            request.assert_called_once()

    def test_only_explicit_empty_routes_can_change_mode(self):
        responses=[{"status":"1","route":{"paths":[]}},
                   {"errcode":0,"data":{"paths":[{"duration":121,"distance":100,"steps":[]}]}}]
        with patch.object(ota,"request",side_effect=responses) as request:
            result=legs.amap_direction(*self.route)
        self.assertEqual(result["mode"],"biking")
        self.assertEqual(result["duration_min"],3)
        self.assertIn("/v4/direction/bicycling",request.call_args.args[0])
        self.assertEqual(request.call_count,2)

    def test_no_traffic_geometry_invented_or_copied(self):
        with patch.object(legs,"_fetch_direction") as fetch:
            for mode in ("driving","walking","biking","transit"):
                route=dict(mode=mode,path=[],duration_min=10)
                self.assertEqual(legs.finalize_route("fixture",route,*self.route[2:])["path"],[])
            fetch.assert_not_called()
        route=dict(mode="walking",path=[],duration_min=38)
        with patch.object(ota,"request",return_value={"status":"0","infocode":"10003"}) as request:
            with self.assertRaisesRegex(RuntimeError,"限额"):
                legs.finalize_route("fixture",route,*self.route[2:])
            request.assert_called_once()
