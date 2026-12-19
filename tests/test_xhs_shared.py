import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import xhs
from xhs_prompts import TEMPLATES, make_question
import xhs_build as b


def release(tag, *arches):
    return dict(tag_name=tag, assets=[
        dict(name=f"xiaohongshu-mcp-darwin-{arch}", digest="sha256:" + "a" * 64)
        for arch in arches])


class SharedMacTests(unittest.TestCase):
    current = dict(tag="v2.8.0", mode="pinned")

    def test_intel_without_package_requests_agent_build(self):
        job = b.plan(release("v2.10.0", "arm64"), "amd64", self.current)
        self.assertEqual(job["action"], "build_intel")
        self.assertEqual(job["command"], "python3 scripts/xhs.py upgrade v2.10.0")

    def test_prefer_official_even_if_added_on_same_tag(self):
        r = release(b.BASE, "amd64", "arm64")
        self.assertEqual(b.plan(r, "amd64", self.current)["action"], "official")
        self.assertEqual(list(b.plan(r, "arm64")["files"]), ["xiaohongshu-mcp-darwin-arm64"])

    def test_pinned_current_and_no_downgrade(self):
        r = release(b.BASE, "arm64")
        self.assertEqual(b.plan(r, "amd64")["files"], b.PIN)
        self.assertEqual(b.plan(r, "amd64", self.current)["action"], "none")
        self.assertEqual(b.plan(release("v2.7.9"), "amd64", self.current)["action"], "none")

    def test_reject_unsafe_or_non_stable_tag(self):
        for tag in ("v3.0.0-rc1", "v2.8.0; echo foo", "../../tmp", "main"):
            with self.assertRaises(ValueError):
                b.plan(release(tag), "amd64")
        with patch.object(b, "fetch", return_value=json.dumps(dict(release(b.BASE), prerelease=True))):
            with self.assertRaises(ValueError):
                b.latest()

    def test_unverified_package_never_activated(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(xhs, "HOME", Path(tmp)), \
             patch.object(b, "fetch", lambda url, path: path.write_bytes(b"wrong")), \
             patch.object(xhs, "activate") as activate:
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                xhs.install({}, b.plan(release(b.BASE), "amd64"), "amd64")
            activate.assert_not_called()

    def test_failed_switch_restores_old_service(self):
        state = {"active": self.current}
        with tempfile.TemporaryDirectory() as tmp, patch.object(xhs, "HOME", Path(tmp)), \
             patch.object(xhs, "stop"), patch.object(xhs, "ensure", side_effect=[RuntimeError, None]) as ensure:
            with self.assertRaises(RuntimeError):
                xhs.activate(state, dict(tag="v3.0.0"))
            self.assertEqual(ensure.call_count, 2)
            self.assertEqual(ensure.call_args.args[0]["active"], self.current)

    def test_tool_allowlist(self):
        self.assertEqual(set(xhs.TOOLS), {"check_login_status", "get_feed_detail", "search_feeds", "ask_diandian"})

    def test_offline_preflight_still_reports_running_service(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(xhs, "HOME", Path(tmp)), \
             patch.object(xhs, "arch", return_value="amd64"), patch.object(xhs, "ensure"), \
             patch.object(b, "latest", side_effect=OSError("offline")), \
             patch.object(sys, "argv", ["xhs.py", "preflight"]), patch.object(xhs.os, "umask"):
            xhs.write(Path(tmp)/"state.json", dict(active=dict(self.current, version=b.INTEL, pid=99)))
            status = xhs.main()
            self.assertEqual((status["action"], status["version"]), ("check_failed", b.INTEL))


    def test_update_existing_intel_without_upstream_change(self):
        old = dict(self.current, version=b.BASE + "-intel.1")
        self.assertEqual(b.plan(release(b.BASE), "amd64", old)["action"], "pinned")
        self.assertEqual(b.plan(release(b.BASE), "amd64", dict(old, version=b.INTEL))["action"], "none")

    def test_prompts_and_non_travel_fields(self):
        self.assertTrue({"food", "transit", "area", "route", "sight", "stay", "season",
                         "drive", "access", "backup"}.issubset(TEMPLATES))
        for scene in TEMPLATES:
            self.assertLessEqual(len(make_question(scene, {"topic": "山" * 240})), 1000)
            question = make_question(scene, {"topic": "昆明"})
            self.assertIn("昆明", question)
            self.assertIn("评论", question)
            self.assertIn("原帖", question)
        for fields in ({"topic": ""}, {"topic": "a", "secret": "b"}, {"topic": 2}):
            with self.assertRaises(ValueError):
                make_question("food", fields)

    def test_city_food_keeps_unbranded_flavors_and_distinguishes_branches(self):
        q = make_question("city_food", {"topic": "海城春天"})
        for term in ("海城春天", "全城", "没有固定门店", "鲜果", "分店", "差异", "攻略原帖", "评论纠错"):
            self.assertIn(term,q)
        self.assertNotIn("最多五家",q)
        self.assertNotEqual(q,make_question("food", {"topic": "海城春天"}))

    def test_followup_is_self_contained_and_isolated(self):
        first = dict(topic="古城外的接驳", clue="车站有两个名字", gap="同一地点还是迁站？")
        second = dict(topic="步行街", clue="东门有台阶", gap="西门能推车吗？")
        question = make_question("followup", first)
        for value in first.values():
            self.assertIn(value, question)
        self.assertNotIn(first["clue"], make_question("followup", second))
        self.assertNotIn(first["gap"], make_question("area", {"topic": first["topic"]}))
        maximum = dict(topic="甲"*240, clue="乙"*160, gap="丙"*160)
        self.assertLessEqual(len(make_question("followup", maximum)), 1000)
        for fields in ({"topic":"景区"}, dict(first, gap=" "), dict(first, clue=42),
                       dict(first, clue="山"*161), dict(first, gap="路"*161),
                       dict(first, history=["private"]), dict(first, xsec_token="private")):
            with self.assertRaises(ValueError):
                make_question("followup", fields)
        with self.assertRaises(ValueError):
            make_question("area", first)

    def test_followup_timeout_does_not_resubmit(self):
        import io
        fields = dict(topic="古城接驳", clue="东门西门都有候车记录", gap="差异与方向有关吗？")
        with tempfile.TemporaryDirectory() as tmp, patch.object(xhs, "HOME", Path(tmp)), \
             patch.object(xhs, "arch", return_value="amd64"), patch.object(xhs, "ensure", return_value=xhs.TOOLS), \
             patch.object(sys, "argv", ["xhs.py", "research", "followup"]), patch.object(xhs.os, "umask"), \
             patch.object(sys, "stdin", io.StringIO(json.dumps(fields))), \
             patch.object(xhs, "rpc", side_effect=TimeoutError) as rpc:
            xhs.write(Path(tmp)/"state.json", {"token":"test"})
            with self.assertRaises(TimeoutError):
                xhs.main()
            rpc.assert_called_once()
            self.assertEqual(rpc.call_args.args[3], {"name":"ask_diandian",
                             "arguments":{"question":make_question("followup", fields)}})

    def test_research_submits_one_question(self):
        import io
        with tempfile.TemporaryDirectory() as tmp, patch.object(xhs, "HOME", Path(tmp)), \
             patch.object(xhs, "arch", return_value="amd64"), patch.object(xhs, "ensure", return_value=xhs.TOOLS), \
             patch.object(sys, "argv", ["xhs.py", "research", "food"]), patch.object(xhs.os, "umask"), \
             patch.object(sys, "stdin", io.StringIO('{"topic":"昆明"}')), patch.object(xhs, "rpc") as rpc:
            xhs.write(Path(tmp)/"state.json", {"token":"test"})
            xhs.main()
            rpc.assert_called_once()
            request = rpc.call_args.args[3]
            self.assertEqual(request["name"], "ask_diandian")
            self.assertEqual(request["arguments"], {"question":make_question("food", {"topic":"昆明"})})

    def test_bound_session_keeps_guard_across_releases(self):
        current = dict(self.current, version=b.BASE+"-intel.3", mode="build_intel")
        self.assertEqual(b.plan(release(b.BASE, "amd64"), "amd64", current)["action"], "none")
        self.assertEqual(b.plan(release("v2.9.0", "amd64"), "amd64", current)["action"], "build_intel")

    def test_refuses_unprotected_rollback_before_stopping(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(xhs, "HOME", Path(tmp)), \
             patch.object(xhs, "stop") as stop:
            (Path(tmp)/"bound-account").write_text("sample")
            with self.assertRaises(RuntimeError):
                xhs.activate({"active": self.current}, dict(self.current, version=b.INTEL))
            stop.assert_not_called()

    def test_binding_required_and_private(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(xhs, "HOME", Path(tmp)):
            path = Path(tmp)/"bound-account"
            ver = b.BASE+"-intel.3"
            with self.assertRaises(RuntimeError):
                xhs.binding(ver)
            path.write_text("sample")
            path.chmod(0o644)
            with self.assertRaises(RuntimeError):
                xhs.binding(ver)
            path.chmod(0o600)
            self.assertEqual(xhs.binding(ver), "sample")
            with self.assertRaises(RuntimeError):
                xhs.ensure({"active": {"version": ver, "binding_sha": "old"}})

    def test_status_reports_busy_immediately_and_does_not_consume_lock(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(xhs,"HOME",Path(tmp)), \
             patch.object(xhs,"arch",return_value="amd64"),patch.object(xhs.os,"umask"), \
             patch.object(xhs,"ensure") as ensure, patch.object(xhs,"rpc") as rpc:
            marker=Path(tmp)/"service.lock"
            with marker.open("w+") as lock:
                xhs.fcntl.flock(lock,xhs.fcntl.LOCK_EX)
                for content,phase in [("","other"),("login","login")]:
                    lock.write(content)
                    lock.flush()
                    for args in (["status"],["preflight"],["call","check_login_status"]):
                        with patch.object(sys,"argv",["xhs.py",*args]):
                            self.assertEqual(xhs.main(),{"action":"busy","operation":phase})
                    self.assertEqual(marker.read_text(),content)
            with patch.object(sys,"argv",["xhs.py","status"]):
                self.assertEqual(xhs.main()["action"],"setup_required")
            self.assertEqual(marker.read_text(),"")
            ensure.assert_not_called()
            rpc.assert_not_called()

    def test_window_without_running_login_keeps_profile_lock_and_stops(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(xhs,"HOME",Path(tmp)), \
             patch.object(xhs,"arch",return_value="amd64"), patch.object(xhs.os,"umask"), \
             patch.object(xhs,"ensure",side_effect=xhs.ProfileBusy()),patch.object(sys,"argv",["xhs.py","status"]):
            xhs.write(Path(tmp)/"state.json",{"token":"test"})
            self.assertEqual(xhs.main(),{"action":"busy","operation":"window"})

    def test_failed_login_clears_only_operation_marker(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(xhs,"HOME",Path(tmp)), \
             patch.object(xhs,"arch",return_value="amd64"),patch.object(xhs.os,"umask"), \
             patch.object(sys,"argv",["xhs.py","login"]):
            lock=Path(tmp)/"service.lock"
            xhs.write(Path(tmp)/"state.json",{"token":"test"})
            def fail(state):
                self.assertEqual(lock.read_text(),"login")
                raise RuntimeError("test stop")
            with patch.object(xhs,"login",side_effect=fail), self.assertRaisesRegex(RuntimeError,"test stop"):
                xhs.main()
            self.assertEqual(lock.read_text(),"")

    def test_smoke_isolated_from_real_profile(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(xhs, "HOME", Path(tmp)), \
             patch.object(xhs.sp, "Popen") as popen, patch.object(xhs, "probe"), \
             patch.dict(xhs.os.environ, XHS_PROFILE_DIR="/other", XHS_EXPECTED_NUMBER="other",
                        GH_TOKEN="secret", TRIPAI_API_KEY="secret", MCP_AMAP_API_KEY="secret"):
            popen.return_value.poll.return_value = None
            path = Path(tmp)/"bound-account"
            path.write_text("expected")
            path.chmod(0o600)
            for cwd, name in [(Path(tmp), "expected"), (Path(tmp)/"temp", "smoke-test")]:
                xhs.start(Path("/fake"), b.BASE+"-intel.3", 0, "key", cwd)
                args = popen.call_args
                self.assertIn("-headless=true", args.args[0])
                self.assertFalse({"GH_TOKEN","TRIPAI_API_KEY","MCP_AMAP_API_KEY"} & args.kwargs["env"].keys())
                self.assertEqual(args.kwargs["env"]["XHS_PROFILE_DIR"], str(cwd/"chrome-profile"))
                self.assertEqual(args.kwargs["env"]["XHS_EXPECTED_NUMBER"], name)

    def test_manual_login_uses_same_profile_then_checks_identity(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(xhs, "HOME", Path(tmp)), \
             patch.object(xhs, "stop") as stop, patch.object(xhs, "ensure") as ensure, \
             patch.object(xhs, "rpc") as rpc, patch.object(xhs.sp, "run") as run, \
             patch.object(xhs, "free"), patch.dict(xhs.os.environ, XHS_SYSTEM_CHROME=sys.executable):
            path = Path(tmp)/"bound-account"
            path.write_text("expected")
            path.chmod(0o600)
            xhs.login({"active": {"version": b.BASE+"-intel.3"}, "token":"test"})
            stop.assert_called_once()
            run.assert_called_once()
            args = run.call_args.args[0]
            self.assertIn("--user-data-dir=" + str(Path(tmp)/"chrome-profile"), args)
            self.assertFalse(any("headless" in arg or "remote-debugging" in arg for arg in args))
            self.assertTrue((Path(tmp)/"chrome-profile/.session-started").is_file())
            ensure.assert_called_once()
            self.assertEqual(rpc.call_args.args[3]["name"], "check_login_status")

    def test_fresh_intel_and_legacy_migration_select_guarded_build(self):
        for args, initial in [([], None), (["--bind"], dict(self.current, version=b.INTEL))]:
            with tempfile.TemporaryDirectory() as tmp, patch.object(xhs, "HOME", Path(tmp)), \
                 patch.object(xhs, "arch", return_value="amd64"), patch.object(xhs.os, "umask"), \
                 patch.object(sys, "argv", ["xhs.py", "enable", *args]), \
                 patch.object(sys.stdin, "isatty", return_value=True), \
                 patch.object(xhs.getpass, "getpass", return_value="sample-account"), \
                 patch.object(b, "latest", side_effect=AssertionError("unexpected release download")), \
                 patch.object(xhs, "install", side_effect=RuntimeError("test stop")) as install:
                if initial:
                    xhs.write(Path(tmp)/"state.json", {"active":initial})
                with self.assertRaisesRegex(RuntimeError, "test stop"):
                    xhs.main()
                self.assertEqual(install.call_args.args[1], {"action":"build_intel", "latest":b.BASE})
                self.assertEqual(install.call_args.kwargs["number"], "sample-account")
                self.assertFalse((Path(tmp)/"bound-account").exists())

    def test_binding_never_prompts_without_tty_or_replaces_existing(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(xhs, "HOME", Path(tmp)), \
             patch.object(sys.stdin, "isatty", return_value=False), patch.object(xhs.getpass, "getpass") as prompt:
            with self.assertRaises(RuntimeError):
                xhs.first_binding()
            path = Path(tmp)/"bound-account"
            path.write_text("sample")
            path.chmod(0o600)
            self.assertIsNone(xhs.first_binding())
            self.assertEqual(path.read_text(), "sample")
            prompt.assert_not_called()

    def test_bound_install_only_writes_private_number_after_smoke(self):
        def build(tag, src, stage, **kwargs):
            self.assertTrue(kwargs["session"])
            (stage/"xiaohongshu-mcp-darwin-amd64").write_bytes(b"fixture")
            return b.BASE+"-intel.3"
        with tempfile.TemporaryDirectory() as tmp, patch.object(xhs, "HOME", Path(tmp)), \
             patch.object(b, "build", side_effect=build), patch.object(xhs, "smoke", side_effect=[RuntimeError("smoke"),None]), \
             patch.object(xhs, "activate") as activate:
            args = ({}, {"action":"build_intel","latest":b.BASE}, "amd64")
            with self.assertRaisesRegex(RuntimeError,"smoke"):
                xhs.install(*args, number="sample-account")
            path = Path(tmp)/"bound-account"
            self.assertFalse(path.exists())
            activate.assert_not_called()
            xhs.install(*args, number="sample-account")
            self.assertEqual(path.stat().st_mode & 0o777,0o600)
            self.assertEqual(path.read_text().strip(),"sample-account")
            self.assertNotIn("sample-account",str(activate.call_args))
