import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import xhs
from xhs_prompts import make_question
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
        with patch.object(xhs, "stop"), patch.object(xhs, "ensure", side_effect=[RuntimeError, None]) as ensure:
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
        for scene in ("food", "transit", "area"):
            question = make_question(scene, {"topic": "昆明"})
            self.assertIn("昆明", question)
            self.assertIn("评论", question)
            self.assertIn("原帖", question)
        for fields in ({"topic": ""}, {"topic": "a", "secret": "b"}, {"topic": 2}):
            with self.assertRaises(ValueError):
                make_question("food", fields)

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
