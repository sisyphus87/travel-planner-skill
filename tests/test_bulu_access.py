"""Exercise the handoff without opening a site, signing in or displaying a real dialog."""
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import bulu_access as access


class BuluAccess(unittest.TestCase):
    def test_block_takes_priority_over_visible_details(self):
        for prompt, state in [("登录后查看详情", "login"), ("客户端异常，请确认您是合法用户", "verify"),
                              ("当前环境 正在被调试，请登录", "debug"), ("访问过于频繁", "limited")]:
            with self.subTest(prompt=prompt):
                self.assertEqual(access.classify(prompt, details=True), state)
        self.assertEqual(access.classify("标题和缩略图"), "unknown")
        self.assertEqual(access.classify("", details=True), "ready")

    def test_popup_never_releases_block_or_echoes_prompt(self):
        with patch.object(sys, "stdin", io.StringIO("当前环境正在被调试 PRIVATE")), \
             patch.object(sys, "stdout", new_callable=io.StringIO) as output, \
             patch.object(sys, "argv", ["bulu_access.py", "--popup"]), \
             patch.object(access, "notify", return_value=True) as popup:
            self.assertEqual(access.main(), 2)
            popup.assert_called_once_with(access.MESSAGES["debug"])
            self.assertTrue(json.loads(output.getvalue())["stop"])
            self.assertNotIn("PRIVATE", output.getvalue())

    def test_native_fallback_handles_missing_dialog(self):
        with patch.object(sys, "platform", "darwin"), \
             patch.object(access.subprocess, "run", side_effect=OSError) as run:
            self.assertFalse(access.notify(access.MESSAGES["login"]))
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0][0], "/usr/bin/osascript")
