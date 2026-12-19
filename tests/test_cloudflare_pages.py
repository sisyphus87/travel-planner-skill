"""Synthetic sites only. Do not require a Wrangler installation or real accounts."""
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import tempfile
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import publish_pages as pages
import cloudflare_pages as cf
import preflight


class MirrorTests(unittest.TestCase):
    def setUp(self):
        self.cf = dict(project="guide-test",account_id="a"*32, public_configs={})
        self.cfg = dict(site="https://example.github.io/travel/",cloudflare=self.cf,
                        repository="example/travel",branch="main")
        self.slug = "20280101-test/"
        self.raw = {
            "index.html": b'<a href="./20280101-test/">example</a>',
            self.slug+"index.html": b'<meta name="travel-amap-site" content="https://example.github.io/travel/"><meta name="travel-weather-site" content="https://example.github.io/travel/">Trip',
            self.slug+"prepare.html": b"prep",
            self.slug+"prepare_offline.html": b"flat",
            self.slug+"offline_flat.html": b"guide",
            self.slug+"trip.json": b"not for publication",
            "20280101-hidden/index.html": b"unlisted",
            "_worker.js": b"ignored", "preview/index.html":b"ignored",
            "amap-site.json": json.dumps(dict(site=self.cfg["site"],key="example",version="1.4.15",
                                               securityJsCode="example-js")).encode(),
            "weather-site.json": json.dumps(dict(site=self.cfg["site"],key="example",
                                                  host="example.qweatherapi.com")).encode()}
        self.paths = dict.fromkeys(self.raw,"100644")

    def snapshot(self):
        return cf.snapshot(self.cfg,self.paths,self.raw.__getitem__,pages.SLUG)

    def pin(self,key):
        self.cf["public_configs"][key] = hashlib.sha256(self.raw[key+"-site.json"]).hexdigest()

    def test_no_implicit_mirror_or_provider(self):
        self.assertIsNone(cf.settings({}))
        files = self.snapshot()
        self.assertEqual(files[self.slug+"index.html"],b"Trip")
        self.assertEqual(set(files),{"index.html","404.html","_headers"} |
                         {self.slug+n for n in ("index.html","offline_flat.html","prepare.html","prepare_offline.html")})
        for invalid in (None,{**self.cf,"project":"../../oops"},{**self.cf,"token":"private"},
                        {**self.cf,"public_configs":{"other":"0"*64}}):
            with self.assertRaises(cf.MirrorError):
                cf.settings({"cloudflare":invalid})

    def test_pinned_web_configs_only(self):
        for key in ("amap","weather"):
            self.pin(key)
        files = self.snapshot()
        for key in ("amap","weather"):
            self.assertEqual(json.loads(files[key+"-site.json"])["site"],cf.site(self.cf))
        self.assertEqual(files[self.slug+"index.html"].count(cf.site(self.cf).encode()),2)
        self.raw["weather-site.json"] += b" "
        with self.assertRaises(cf.MirrorError):
            self.snapshot()
        self.raw["weather-site.json"]=json.dumps(dict(site=self.cfg["site"],key="example",
                                                      host="example.qweatherapi.com",jwt="hidden")).encode()
        self.pin("weather")
        with self.assertRaises(cf.MirrorError):
            self.snapshot()

    def test_symlink_and_empty_catalog_stop_publication(self):
        self.paths[self.slug+"index.html"]="120000"
        with self.assertRaises(cf.MirrorError):
            self.snapshot()
        self.raw["index.html"]=b"no public trips"
        with self.assertRaises(cf.MirrorError):
            self.snapshot()

    def test_unlisted_comparison_needs_local_authorization_and_marker(self):
        name="20280101-compare/index.html"
        self.raw[name]=b"unrelated"
        self.paths[name]="100644"
        self.assertNotIn(name,self.snapshot())
        self.cf["comparisons"]=["20280101-compare"]
        with self.assertRaises(cf.MirrorError):
            self.snapshot()
        self.raw[name]=b'<meta name="travel-comparison-id" content="'+b'a'*64+b'">'
        self.assertIn(name,self.snapshot())

    def test_project_binding_and_preflight(self):
        row={"Project Name":"guide-test","Git Provider":"No","Project Domains":"guide-test.pages.dev"}
        with patch.object(cf,"wrangler",return_value=json.dumps([row])) as run:
            cf.check(self.cf)
            run.assert_called_once_with(self.cf,"project","list","--json")
            for key in row:
                run.return_value=json.dumps([{**row,key:"wrong"}])
                with self.assertRaises(cf.MirrorError):
                    cf.check(self.cf)
            with patch.object(pages,"settings",return_value=self.cfg), patch.object(pages,"check_deployment",return_value="built"), patch.object(preflight.shutil,"which",return_value=True):
                self.assertEqual(preflight.pages(True)["status"],"limited")

    def test_export_is_private_and_exclusive(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"site.zip"
            cf.export_zip(self.snapshot(),path)
            self.assertFalse(path.stat().st_mode & 0o077)
            with zipfile.ZipFile(path) as z:
                self.assertEqual(set(z.namelist()),set(self.snapshot()))
            with self.assertRaises(FileExistsError):
                cf.export_zip(self.snapshot(),path)

    def test_canonical_paths_and_stale_content(self):
        files={"index.html":b"OK",self.slug+"prepare.html":b"OK",self.slug+"index.html":b"OK"}
        with patch.object(cf.subprocess,"run") as run:
            run.return_value.returncode=0
            run.return_value.stdout=b"OK200"
            cf.verify(self.cf,files,attempts=1)
            self.assertEqual({v.args[0][-1] for v in run.call_args_list},
                             {cf.site(self.cf)+s for s in ("",self.slug,self.slug+"prepare")})
            run.return_value.stdout=b"old200"
            with self.assertRaises(cf.MirrorError):
                cf.verify(self.cf,files,attempts=1)

    def test_no_push_on_race_or_verify(self):
        sha="a"*40
        built={"commit":sha,"status":"built"}
        with patch.object(pages,"mirror_snapshot",return_value=self.snapshot()), patch.object(cf,"check"), \
             patch.object(cf,"deploy") as deploy, patch.object(cf,"verify") as verify, patch.object(pages,"api") as api:
            api.side_effect=[built,{"sha":"b"*40}]
            with self.assertRaises(pages.PublicationError):
                pages.sync_mirror(self.cfg,sha)
            deploy.assert_not_called()
            api.side_effect=[built,{"sha":sha}]
            pages.sync_mirror(self.cfg,sha,verify_only=True)
            deploy.assert_not_called()
            verify.assert_called_once()

    def test_dry_run_never_mirrors(self):
        with patch.object(pages,"check_pair",return_value={}),patch.object(pages,"check_preparation"), \
             patch.object(pages,"eligible",return_value=True),patch.object(pages,"target"), \
             patch.object(pages,"sync_tree",return_value=("a"*40,"example",{})), \
             patch.object(pages,"verify"),patch.object(pages,"sync_mirror") as sync:
            pages.publish(self.cfg,"","",dry_run=True)
            sync.assert_not_called()
            pages.publish(self.cfg,"","")
            sync.assert_called_once_with(self.cfg,"a"*40,required=[])

    def test_private_source_needs_target_and_never_reads_pages_build(self):
        self.cfg["visibility"]="private"
        repo=dict(full_name=self.cfg["repository"],visibility="private",permissions={"push":True},has_pages=False)
        with patch.object(pages,"api",return_value=repo) as api:
            pages.target(self.cfg)
            api.assert_called_once_with("repos/example/travel")
            for delta in ({"visibility":"public"},{"has_pages":True},{"permissions":{"push":False}}):
                api.return_value={**repo,**delta}
                with self.assertRaises(pages.PublicationError):
                    pages.target(self.cfg)
        self.assertEqual(pages.share_site(self.cfg),"https://guide-test.pages.dev/")
        with tempfile.TemporaryDirectory() as tmp, patch.object(pages,"CONFIG",Path(tmp)/"pages.json"):
            cfg=dict(self.cfg,sync_on_delivery=True)
            pages.CONFIG.write_text(json.dumps(cfg))
            pages.CONFIG.chmod(0o600)
            self.assertEqual(pages.settings(),cfg)
            del cfg["cloudflare"]
            pages.CONFIG.write_text(json.dumps(cfg))
            with self.assertRaises(pages.PublicationError):
                pages.settings()

    def test_private_sync_checks_commit_and_live_content(self):
        self.cfg["visibility"]="private"
        sha="d"*40
        files=self.snapshot()
        with patch.object(pages,"api",return_value={"sha":sha}) as api,patch.object(pages,"target"), \
             patch.object(pages,"mirror_snapshot",return_value=files),patch.object(cf,"check"), \
             patch.object(cf,"deploy") as deploy,patch.object(cf,"verify") as verify:
            pages.verify(self.cfg,sha,{})
            pages.sync_mirror(self.cfg,sha,required=["index.html"])
            deploy.assert_called_once_with(self.cf,files,sha)
            verify.assert_called_once_with(self.cf,files)
            self.assertTrue(all(c.args[0]=="repos/example/travel/commits/main" for c in api.call_args_list))
            api.return_value={"sha":"b"*40}
            with self.assertRaises(pages.PublicationError):
                pages.sync_mirror(self.cfg,sha)
            self.assertEqual(deploy.call_count,1)

    def test_rewrite_existing_reading_qr_checks_all_ids(self):
        prefix='window.tripData = {};'
        old='<template id="qr-d1-p1">old</template>'
        base="https://example.pages.dev/20280101-example/"
        with patch.object(pages,"reading_codes",return_value=old.replace("old","new")) as codes:
            self.assertEqual(pages.retarget_codes(prefix+old,base),prefix+old.replace("old","new"))
            codes.assert_called_once_with("<!-- READING_CODES -->",{},base)
            codes.return_value=""
            with self.assertRaises(pages.PublicationError):
                pages.retarget_codes(prefix+old,base)
