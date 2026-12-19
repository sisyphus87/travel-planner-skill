"""Exercise the publication protocol without GitHub credentials or external writes."""
from pathlib import Path
import html
import json
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import publish_pages as pages
import build_guide

CFG = dict(repository="owner/routes", branch="main", visibility="public",
           site="https://owner.github.io/routes/", sync_on_delivery=True)


def pair(identity="journey-a", day="2027-04-05", city="成都"):
    trip = dict(trip_id=identity, city=city, trip_name=city + " [春] | <b>",
                days=[dict(day=1, date=day, pois=[])])
    return trip, "<html>window.tripData = " + json.dumps(trip) + ";</html>", f"""<html>{html.escape(trip["trip_name"])} {day}</html>"""


class PublicationTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config = self.root / "pages.json"
        local = patch.object(pages, "CONFIG", self.config)
        local.start()
        self.addCleanup(local.stop)

    def test_opt_in_and_file_permissions(self):
        self.assertIsNone(pages.settings())
        self.config.write_text(json.dumps(CFG))
        self.config.chmod(0o644)
        with self.assertRaises(pages.PublicationError):
            pages.settings()
        self.config.chmod(0o600)
        self.assertEqual(pages.settings(), CFG)
        for key, value in (("repository", "owner/../../other"), ("branch", "--help"),
                           ("site", "https://token@example.org/"), ("sync_on_delivery", "false")):
            self.config.write_text(json.dumps({**CFG, key: value}))
            with self.assertRaises(pages.PublicationError):
                pages.settings()
        self.config.write_text('{"sync_on_delivery":false}')
        self.assertIsNone(pages.settings())

    @patch.object(pages, "api")
    def test_wrong_site_or_branch_blocks_push(self, api):
        info = dict(full_name=CFG["repository"], visibility="public", permissions={"push": True})
        for site, branch in ((CFG["site"], "other"), ("https://example.org/", "main")):
            api.side_effect = [info, dict(html_url=site, public=True, build_type="legacy",
                                         source=dict(path="/", branch=branch))]
            with self.assertRaises(pages.PublicationError):
                pages.target(CFG)

    def test_privacy_and_mismatched_versions(self):
        source = {"note": "司机张三 13900000000，取票号 A123456789，03车02F，豫A12345",
                  "driver_name": "私有姓名", "nested": [{"order_id": 1234}], "deleted": ["旧"]}
        out = pages.redact(source)
        self.assertEqual(out["nested"], [{}])
        self.assertNotIn("driver_name", out)
        self.assertNotIn("deleted", out)
        self.assertIn("张三", source["note"])
        for field in ("张三", "13900000000", "A123456789", "03车02F", "豫A12345"):
            self.assertNotIn(field, out["note"])
        _, page, flat = pair()
        for raw in ("https://example.org/?xsec_token=bad", "https://example.org/?%6bey=redacted",
                    "http://127.0.0.1:123/weather", "/Users/example/secret", "13900000000"):
            with self.assertRaises(pages.PublicationError):
                pages.check_pair(page, flat + raw)
        with self.assertRaises(pages.PublicationError):
            pages.check_pair(page, "<html>2030-01-01</html>")
        with self.assertRaises(pages.PublicationError):
            pages.check_pair(page, pair(city="另一座城")[2])
        self.assertEqual(pages.check_pair(page, flat)["city"], "成都")

    def test_multiformat_library_preserves_both_sites_and_pdf_snapshots(self):
        cfg = dict(CFG, visibility="private", cloudflare={"project":"example"})
        slug = "20270405-chengdu"
        home = "https://example.pages.dev/"
        index = "<body><footer></footer></body>"
        readme = pages.LIBRARY + "\n| 2027-03-01 | older | keep |\n"
        versions = {"": (slug+"/offline_flat.html", slug+"/guide.pdf", False, True),
                    "prepare.html": (slug+"/prepare_offline.html", slug+"/prepare.pdf", True, False)}
        def update():
            return pages.catalogs(index, readme, home, slug, "", pair()[0], True,
                                  library=(cfg, versions))
        index, readme = update()
        self.assertNotIn("prepare.html", index)
        self.assertEqual(readme.count(home), 2)
        self.assertEqual(readme.count(cfg["site"]), 2)
        self.assertIn("[PDF](./"+slug+"/guide.pdf)", readme)
        self.assertIn("[HTML](./"+slug+"/prepare_offline.html)", readme)
        self.assertNotIn("prepare.pdf", readme)
        self.assertTrue(readme.endswith("older | keep |\n"))
        self.assertEqual((index, readme), update())
        versions[""] = (slug+"/offline_flat.html", slug+"/guide.pdf", True, True)
        index, readme = update()
        self.assertEqual(readme.count("[上版 PDF]"), 1)
        self.assertEqual(readme.count("2027-04-05"), 2)
        self.assertEqual(readme.count("行前准备"), 1)

    def test_samples_and_archives_are_not_publishable(self):
        for trip in (dict(trip_id="test-a"), dict(demo=True), dict(private=True),
                     dict(assumptions=["仅供测试"]), json.loads((ROOT/"examples/chengdu-2026-09-18.json").read_text())):
            self.assertFalse(pages.eligible(self.root/"trip.json", trip))
        self.assertFalse(pages.eligible(self.root/"_history/trip.json", {}))

    def test_verified_means_exact_live_html_and_commit(self):
        sha = "a" * 40
        files = {"index.html": "home", "sample/index.html": "web",
                 "sample/offline_flat.html": "static", "README.md": "readme"}
        with patch.object(pages, "api", side_effect=[dict(status="built", commit=sha), {"sha": sha}]), \
                patch.object(pages, "fetch_url", side_effect=[b"home", b"web", b"static"]) as fetch:
            pages.verify(CFG, sha, files, attempts=1)
            self.assertEqual(fetch.call_count, 3)
        with patch.object(pages, "api", return_value=dict(status="built", commit=sha)), \
                patch.object(pages, "fetch_url", return_value=b"stale"), self.assertRaises(pages.PublicationError):
            pages.verify(CFG, sha, files, attempts=1)
        with patch.object(pages, "api", return_value=dict(status="built", commit="old")), \
                patch.object(pages, "fetch_url") as fetch, self.assertRaises(pages.PublicationError):
            pages.verify(CFG, sha, files, attempts=1)
        fetch.assert_not_called()

    @patch.object(pages, "api", return_value={"login": "mock", "id": 100})
    def test_atomic_git_delivery_and_stable_links(self, api):
        origin = self.root/"origin"
        origin.mkdir()
        def git(*args):
            return subprocess.check_output(["git", "-c", "user.name=test", "-c", "user.email=test@example.org",
                                            *args], cwd=origin).decode().strip()
        git("init", "-q", "-b", "main")
        (origin/"index.html").write_text('<html><body><header>原来的目录</header><footer>保留</footer></body></html>')
        (origin/"README.md").write_text("# Original\n")
        (origin/"untouched").write_text("other")
        git("add", "--", "index.html", "README.md", "untouched")
        git("commit", "-qm", "original")
        git("checkout", "-qb", "hold")
        def send(items, path=None, dry=False):
            with TemporaryDirectory() as tmp:
                return pages.sync_tree(tmp, str(origin), CFG, *items, path, dry)
        original = git("rev-parse", "main")
        send(pair(), dry=True)
        self.assertEqual(git("rev-parse", "main"), original)
        sha, slug, files = send(pair())
        self.assertEqual(slug, "20270405-chengdu")
        self.assertEqual(git("rev-parse", "main"), sha)
        self.assertEqual(git("show", "main:untouched"), "other")
        self.assertIn("原来的目录", files["index.html"])
        self.assertNotIn("offline_flat.html", files["index.html"])
        self.assertIn("# Original", files["README.md"])
        self.assertNotIn("<b>", files["index.html"])
        self.assertEqual(git("diff", "--name-only", original, sha).splitlines(), sorted(files))
        self.assertEqual(send(pair())[0], sha)
        changed = pair(day="2027-04-06", city="杭州")
        second, same, files = send(changed)
        self.assertNotEqual(second, sha)
        self.assertEqual(same, slug)
        self.assertEqual(files["README.md"].count("offline_flat.html"), 1)
        self.assertEqual(files["index.html"].count('class="card"'), 1)
        self.assertIn("2027-04-06", files["README.md"])
        self.assertNotIn("2027-04-05", files["index.html"])
        self.assertNotEqual(send(pair("another"))[1], slug)
        for requested in ("../bad", slug):
            with self.assertRaises(pages.PublicationError):
                send(pair("another-id"), requested)
        before = git("rev-parse", "main")
        def compete(_):
            git("branch", "-f", "main", git("commit-tree", "main^{tree}", "-p", "main", "-m", "competing"))
            return {"login": "mock", "id": 100}
        api.side_effect = compete
        with self.assertRaises(pages.PublicationError):
            send(pair("third"))
        self.assertEqual(git("rev-parse", "main^"), before)
        self.assertEqual(git("log", "-1", "--format=%s", "main"), "competing")

    @patch.object(pages, "api", return_value={"login": "mock", "id": 100})
    def test_existing_site_weather_links_only_the_published_interactive_guide(self, api):
        origin = self.root/"repo"
        origin.mkdir()
        def git(*args):
            return subprocess.check_output(["git", "-c", "user.name=test", "-c", "user.email=test@example.org",
                                            *args], cwd=origin).decode().strip()
        git("init", "-q", "-b", "main")
        git("commit", "--allow-empty", "-qm", "empty")
        trip, page, flat = pair()
        page = page.replace("<html>", "<html><head><!-- AMAP_SITE --><!-- WEATHER_SITE --></head>")
        def preview():
            with TemporaryDirectory() as tmp:
                return pages.sync_tree(tmp, str(origin), CFG, trip, page, flat, None, True)[2]
        entry = "20270405-chengdu/index.html"
        self.assertNotIn('name="travel-weather-site"', preview()[entry])
        (origin/"weather-site.json").write_text('{"key":"TEST_DATA_NOT_FOR_PAGE"}')
        self.assertNotIn('name="travel-amap-site"', preview()[entry])
        (origin/"amap-site.json").write_text('{"key":"MAP_TEST_DATA_NOT_FOR_PAGE"}')
        git("add", "-f", "weather-site.json", "amap-site.json")
        git("commit", "-qm", "public site configuration")
        files = preview()
        self.assertNotIn("weather-site.json", files)
        self.assertNotIn("amap-site.json", files)
        self.assertIn('name="travel-amap-site" content="' + CFG["site"] + '"', files[entry])
        self.assertNotIn("travel-amap-site", files["20270405-chengdu/offline_flat.html"])
        self.assertNotIn("travel-amap-site", page)
        self.assertIn('name="travel-weather-site" content="' + CFG["site"] + '"', files[entry])
        self.assertNotIn("TEST_DATA_NOT_FOR_PAGE", str(files))
        self.assertNotIn("travel-weather-site", files["20270405-chengdu/offline_flat.html"])
        self.assertNotIn("travel-weather-site", page)

    @patch.object(build_guide, "browser_check")
    @patch.object(pages, "publish")
    def test_real_build_auto_sync_after_qa_and_offline_switches(self, publish, qa):
        path = self.root/"route.json"
        trip = json.loads((ROOT/"examples/chengdu-2026-09-18.json").read_text())
        trip.update(trip_id="journey", assumptions=["同行两人"], checklist=["司机电话 13900000000"])
        path.write_text(json.dumps(trip))
        plan = dict(trip_id="journey", kind="private_plan", pending_decisions=[],
                    stay_choices=[{"in":"2026-09-18","out":"2026-09-20","basis":"selected",
                                   "name":trip["hotel"]["name"]}])
        path.with_suffix(".plan.json").write_text(json.dumps(plan))
        self.config.write_text(json.dumps(CFG))
        self.config.chmod(0o600)
        with patch.object(build_guide.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)):
            for kw in (dict(local_only=True), dict(as_of="2026-08-24"), dict(manual_qa=True)):
                build_guide.build(path, **kw)
            publish.assert_not_called()
            qa.reset_mock()
            outputs = build_guide.build(path)
            self.assertEqual([x.name for x in outputs], ["route.html", "route.offline.html"])
            self.assertIn("13900000000", outputs[0].read_text())
            self.assertEqual(qa.call_count, 2)
            publish.assert_called_once()
            cfg, page, flat, _, _ = publish.call_args.args
            self.assertEqual(cfg, CFG)
            self.assertNotIn("13900000000", page + flat)
            pages.check_pair(page, flat)
            publish.side_effect = pages.PublicationError("failed")
            with self.assertRaises(pages.PublicationError):
                build_guide.build(path)
            self.assertTrue(all(p.is_file() for p in outputs))
