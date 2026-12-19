"""Optional Cloudflare Pages mirror of the public, catalogued GitHub Pages snapshot."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
import time
import zipfile

from process_env import child_env


class MirrorError(Exception):
    """Never include a subprocess log or credential in a diagnostic."""


def settings(cfg):
    if "cloudflare" not in cfg:
        return None
    cf = cfg["cloudflare"]
    if (not isinstance(cf, dict) or set(cf) - {"project", "account_id", "public_configs", "comparisons"}
            or not {"project", "account_id", "public_configs"} <= set(cf)
            or not isinstance(cf.get("comparisons", []), list)
            or any(not isinstance(v,str) or not re.fullmatch(r"[0-9]{8}-[a-z0-9]+(?:-[a-z0-9]+)*",v)
                   for v in cf.get("comparisons", []))
            or not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,56}[a-z0-9])?", str(cf.get("project", "")))
            or not isinstance(cf["project"], str)
            or not isinstance(cf["account_id"], str)
            or not re.fullmatch("[0-9a-f]{32}", cf["account_id"])
            or not isinstance(cf["public_configs"], dict)
            or any(k not in ("amap", "weather") or not isinstance(v, str)
                   or not re.fullmatch("[a-f0-9]{64}", v) for k,v in cf["public_configs"].items())):
        raise MirrorError("请核对 pages.json 的 cloudflare 项目、账号和已授权网页配置指纹")
    return cf


def site(cf):
    return "https://" + cf["project"] + ".pages.dev/"


def wrangler(cf, *args):
    local = Path.home()/".local/share/travel-planner/cloudflare/node_modules/.bin/wrangler"
    binary = str(local) if local.is_file() else shutil.which("wrangler")
    if not binary:
        raise MirrorError("未安装 Wrangler，参见发布说明")
    env = dict(child_env(), CLOUDFLARE_ACCOUNT_ID=cf["account_id"], WRANGLER_SEND_METRICS="false",
               WRANGLER_HIDE_BANNER="true", CI="true")
    with TemporaryDirectory(prefix="pages-cli-") as tmp:
        try:
            result = subprocess.run([binary, "pages", *args], cwd=tmp, env=env,
                                    stdin=subprocess.DEVNULL, capture_output=True, timeout=150)
        except (OSError, subprocess.TimeoutExpired):
            raise MirrorError("Wrangler 未完成，请核对网络和项目部署状态") from None
    if result.returncode:
        raise MirrorError("Wrangler 操作未确认，请检查登录、Pages 权限和网络")
    return result.stdout


def check(cf):
    try:
        rows = json.loads(wrangler(cf, "project", "list", "--json"))
        if any(row["Project Name"] == cf["project"] and row["Git Provider"] == "No"
               and cf["project"] + ".pages.dev" in row["Project Domains"].split(", ") for row in rows):
            return
    except (TypeError, KeyError, ValueError):
        pass
    raise MirrorError("Cloudflare 账号、直接上传项目或生产域名不匹配")


def snapshot(cfg, paths, read, slug_pattern):
    """Only copy regular files in public catalog entries. No checkout or build hooks."""
    cf = settings(cfg)
    base = site(cf)
    pins = cf["public_configs"]
    files = {"_headers": b"/*\n  X-Robots-Tag: noindex, nofollow\n",
             "404.html": '<!doctype html><meta charset=utf-8><a href=/>返回路书目录</a>'.encode()}

    def get(name):
        if paths.get(name) != "100644":
            raise MirrorError("公开目录缺少页面或含非普通文件")
        raw = read(name)
        if not 0 < len(raw) <= 12*1024*1024:
            raise MirrorError("备用站文件为空或超出大小限制")
        return raw

    for provider, pin in pins.items():
        name = provider + "-site.json"
        raw = get(name)
        if hashlib.sha256(raw).hexdigest() != pin:
            raise MirrorError("网页配置已更换，需重新核对域名、公开授权与文件指纹")
        data = json.loads(raw)
        fields = ({"site", "host", "key"} if provider == "weather" else
                  {"site", "key", "securityJsCode", "serviceHost", "version"})
        if (not isinstance(data, dict) or data.get("site") != cfg["site"] or set(data)-fields
                or not all(isinstance(v, str) and v for v in data.values()) or not data.get("key")
                or (provider == "weather" and not re.fullmatch(r"[a-z0-9.-]+\.qweatherapi\.com", data.get("host","")))
                or (provider == "amap" and ("securityJsCode" in data) == ("serviceHost" in data))):
            raise MirrorError("网页配置字段或来源与授权不符")
        files[name] = json.dumps({**data, "site": base}, separators=(",", ":")).encode()

    catalog = get("index.html").decode()
    slugs = set(re.findall(r'''href=["']\./(''' + slug_pattern + r''')/["']''', catalog))
    if not slugs:
        raise MirrorError("未找到正式行程目录，未覆盖备用站")
    files["index.html"] = catalog.replace(cfg["site"], base).encode()
    for hub in set(cf.get("comparisons", [])) - slugs:
        name = hub + "/index.html"
        body = get(name).decode()
        if not re.search(r'<meta name="travel-comparison-id" content="[a-f0-9]{64}">', body):
            raise MirrorError("附加对照首页标识错误")
        files[name] = body.replace(cfg["site"], base).encode()
    for slug in sorted(slugs):
        for filename in ("index.html","prepare.html","prepare_offline.html","offline_flat.html","styles.css"):
            name = slug + "/" + filename
            if filename != "index.html" and name not in paths:
                if filename == "prepare.html" and "./"+name in catalog:
                    raise MirrorError("目录所列准备页不存在")
                continue
            text = get(name).decode()
            for provider in ("amap", "weather"):
                if provider not in pins:
                    text = re.sub(r'<meta name="travel-'+provider+r'-site" [^>]+>', '', text)
            files[name] = text.replace(cfg["site"], base).encode()
    return files


def export_zip(files, dest):
    """Exclusive creation, private even if the caller's umask is permissive."""
    with open(dest, "xb", opener=lambda path, flags: os.open(path, flags, 0o600)) as handle:
        with zipfile.ZipFile(handle, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in files.items():
                z.writestr(name, data)


def deploy(cf, files, sha):
    with TemporaryDirectory(prefix="guide-static-") as tmp:
        for name, data in files.items():
            path = Path(tmp)/name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(data)
        wrangler(cf, "deploy", tmp, "--project-name", cf["project"], "--commit-hash", sha)


def verify(cf, files, attempts=5):
    # Pages canonicalizes prepare.html to prepare and index.html to its directory.
    pending = {name.removesuffix("index.html").removesuffix(".html"): data
               for name,data in files.items() if name not in ("_headers","404.html")}

    def matches(path):
        try:
            r = subprocess.run(["curl","--disable","-fsS","--compressed","--proto","=https",
                                "--max-filesize","12582912","--max-time","15","-w","%{http_code}",
                                site(cf)+path], capture_output=True, env=child_env(), timeout=18)
            return r.returncode == 0 and r.stdout.endswith(b"200") and r.stdout[:-3] == pending[path]
        except (OSError, subprocess.TimeoutExpired):
            return False

    with ThreadPoolExecutor(max_workers=5) as pool:
        for i in range(attempts):
            if i:
                time.sleep(3)
            names = list(pending)
            for name, ok in zip(names, pool.map(matches, names)):
                if ok:
                    del pending[name]
            if not pending:
                return
    raise MirrorError("Cloudflare 线上内容尚未核实，请检查生产部署和网络")
