"""Exercise the comparison and backup generator without network access."""
from html.parser import HTMLParser
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import compare_guides as compare

CFG = dict(branch="main", repository="owner/routes", site="https://owner.github.io/routes/")
SLUGS = ["20270403-river", "20270404-forest"]
HUB = "20270403-compare"


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.anchors = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.anchors.append(dict(attrs))


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.manifest = self.root / "compare.json"
        self.out = self.root / "index.html"
        self.archive = self.root / "backup.zip"
        self.routes = []
        for n, (directory, title, dates) in enumerate([
            ("A 水岸", "古城 & 江景", ("2027-04-03", "2027-04-04", "2027-04-05")),
            ("B 山林", "森林 <慢游>", ("2027-04-04", "2027-04-05")),
        ]):
            route = self.root / directory
            route.mkdir()
            self.routes.append(route)
            trip = dict(trip_id=f"travel-case-{n}", trip_name=title, city="目的地",
                        days=[dict(day=i, date=day, region=f"行程 {i} & 重点", theme="散步", effort="轻松")
                              for i, day in enumerate(dates, 1)])
            (route/"trip.json").write_text(json.dumps(trip, ensure_ascii=False), encoding="utf-8")
            (route/"trip.html").write_text(f"<html>window.tripData = {json.dumps(trip)};</html>", encoding="utf-8")
            from html import escape
            (route/"offline_flat.html").write_text(f'<html><style>body{{background-image:url("data:image/png;base64,AA==")}}</style>'
                                                  f'<a href="#top">{escape(title)}</a>{" ".join(dates)}</html>', encoding="utf-8")
        self.payload = dict(comparison_id="trip-options-7d9bac89", title="一起选路线",
                            summary="两条路线都可按天查看。", focus=["先看同行的两天"],
                            important_dates={"2027-04-04": "下午一起回城"},
                            routes=[dict(trip=f"{route.name}/trip.json", label=f"方案 {'AB'[i]}",
                                         pages_path=SLUGS[i], highlight="逛古城", consideration="当天要换乘")
                                    for i, route in enumerate(self.routes)])
        self.save()

    def save(self):
        self.manifest.write_text(json.dumps(self.payload, ensure_ascii=False), encoding="utf-8")

    def git(self, folder, *args):
        return subprocess.check_output(["git", "-C", str(folder), *args], text=True, stderr=subprocess.PIPE).strip()

    def local_remote(self):
        remote = self.root/"remote.git"
        remote.mkdir()
        self.git(remote, "init", "--bare")
        seed = self.root/"seed"
        seed.mkdir()
        self.git(seed, "init", "-b", "main")
        self.git(seed, "config", "user.name", "Fixture User")
        self.git(seed, "config", "user.email", "fixture@example.invalid")
        for i, route in enumerate(self.routes):
            target = seed/SLUGS[i]/"index.html"
            target.parent.mkdir()
            target.write_bytes((route/"trip.html").read_bytes())
        (seed/"index.html").write_text("keep catalog", encoding="utf-8")
        self.git(seed, "add", ".")
        self.git(seed, "commit", "-m", "Fixture guides")
        self.git(seed, "push", str(remote), "HEAD:refs/heads/main")
        self.git(remote, "symbolic-ref", "HEAD", "refs/heads/main")
        return remote

    def test_cli_builds_only_interactive_entries_and_offline_zip(self):
        cmd = [sys.executable, str(ROOT/"scripts/compare_guides.py"), str(self.manifest),
               "-o", str(self.out), "--offline-zip", str(self.archive), "--local-only"]
        result = subprocess.run(cmd, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        text = self.out.read_text(encoding="utf-8")
        links = Page(text).anchors
        self.assertEqual(len([attrs for attrs in links if attrs.get("class") == "open"]), 2)
        hrefs = [x["href"] for x in links]
        for link in links:
            if link['href'].startswith('#'):
                self.assertNotIn('target',link)
            else:
                self.assertEqual(link.get('target'),'_blank')
                self.assertIn('noopener',link.get('rel',''))
        self.assertIn("A%20%E6%B0%B4%E5%B2%B8/trip.html#day-2", hrefs)
        self.assertIn("B%20%E5%B1%B1%E6%9E%97/trip.html#day-1", hrefs)
        self.assertTrue(all("offline" not in href for href in hrefs))
        self.assertIn("森林 &lt;慢游&gt;", text)
        self.assertIn("下午一起回城", text)
        self.assertIn("先看同行的两天", text)
        self.assertEqual(text.count("当天无安排"), 1)
        self.assertFalse(any(t in text for t in ("travel-case-", "trip.json", str(self.root))))
        with ZipFile(self.archive) as packed:
            self.assertIsNone(packed.testzip())
            self.assertEqual(len(packed.namelist()), 2)
            for i, name in enumerate(packed.namelist()):
                self.assertEqual(packed.read(name), (self.routes[i]/"offline_flat.html").read_bytes())

    def test_blocks_stale_guide_and_wrong_trip(self):
        self.payload["routes"][0]["page"] = self.routes[1].name + "/trip.html"
        self.save()
        with self.assertRaisesRegex(ValueError, "路线数据与交互成品不符"):
            compare.load_manifest(self.manifest, self.out)
        self.payload["routes"][0].pop("page")
        self.payload["routes"][1]["trip"] = self.routes[0].name + "/trip.json"
        self.save()
        with self.assertRaisesRegex(ValueError, "独立 trip_id"):
            compare.load_manifest(self.manifest, self.out)

    def test_does_not_replace_unrelated_output_or_package_online_html(self):
        comp = compare.load_manifest(self.manifest, self.out, include_offline=True)
        text = compare.render(comp)
        self.out.write_text("existing entry", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "保留原文件"):
            compare.install_outputs(self.out, comp, text, self.archive)
        self.assertEqual(self.out.read_text(encoding="utf-8"), "existing entry")
        self.out.unlink()
        path = self.routes[1]/"offline_flat.html"
        path.write_text(path.read_text(encoding="utf-8").replace("</html>", '<a href="https://example.invalid">online</a></html>'),
                        encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "外部跳转"):
            compare.install_outputs(self.out, comp, text, self.archive)
        self.assertFalse(self.out.exists())
        self.assertFalse(self.archive.exists())

    def test_allows_regeneration_for_the_same_comparison(self):
        comp = compare.load_manifest(self.manifest, self.out, include_offline=True)
        compare.install_outputs(self.out, comp, compare.render(comp), self.archive)
        comp.title = "已确认的两条路线"
        compare.install_outputs(self.out, comp, compare.render(comp), self.archive)
        self.assertIn(comp.title, self.out.read_text(encoding="utf-8"))
        comp.ident = "another-comparison"
        with self.assertRaisesRegex(ValueError, "保留原文件"):
            compare.install_outputs(self.out, comp, compare.render(comp), self.archive)

    def test_dry_run_and_fast_forward_only_own_page(self):
        remote = self.local_remote()
        comp = compare.load_manifest(self.manifest, self.out, hosted=True, hub_slug=HUB)
        text = compare.render(comp)
        before = self.git(remote, "rev-parse", "HEAD")
        self.assertEqual([route.href for route in comp.routes], [f"../{slug}/" for slug in SLUGS])
        with TemporaryDirectory() as build:
            base, files, changed = compare.sync_comparison(build, str(remote), CFG, comp, HUB, text, dry_run=True)
        self.assertTrue(changed)
        self.assertEqual(before, base)
        self.assertEqual(self.git(remote, "rev-parse", "HEAD"), before)
        self.assertEqual(set(files), {f"{name}/index.html" for name in (*SLUGS, HUB)})
        with TemporaryDirectory() as build, patch.object(compare.pages, "api", return_value={"login": "owner", "id": 10}):
            sha, _, changed = compare.sync_comparison(build, str(remote), CFG, comp, HUB, text, expected_base=before)
        self.assertTrue(changed)
        self.assertEqual(self.git(remote, "rev-parse", "HEAD"), sha)
        self.assertEqual(self.git(remote, "diff", "--name-only", before, sha), f"{HUB}/index.html")
        self.assertEqual(self.git(remote, "show", "HEAD:index.html"), "keep catalog")
        with TemporaryDirectory() as build, self.assertRaisesRegex(compare.pages.PublicationError, "远端在预览后已有更新"):
            compare.sync_comparison(build, str(remote), CFG, comp, HUB, text, expected_base=before)
        comp.ident = "other-case"
        with TemporaryDirectory() as build, self.assertRaisesRegex(compare.pages.PublicationError, "目录已有其他内容"):
            compare.sync_comparison(build, str(remote), CFG, comp, HUB, compare.render(comp), dry_run=True)


if __name__ == "__main__":
    unittest.main()
