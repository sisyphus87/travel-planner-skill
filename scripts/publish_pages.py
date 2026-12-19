#!/usr/bin/env python3
"""Publish checked guides via GitHub Pages or a private source and Cloudflare Pages."""
from __future__ import annotations

import argparse
from datetime import date
import hashlib
import html
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.parse import unquote

from check_plan import public_only, check_public_fields
from render_checklist import all_days, variant_suffix
from trip_bundle import js_data, schema, render_preparation, validate_prep
from trip_slug import city_slug
from process_env import child_env
import cloudflare_pages as mirror

CONFIG = Path.home() / ".travel-planner/pages.json"
SLUG = r"[0-9]{8}-[a-z0-9]+(?:-[a-z0-9]+)*"
LIMIT = 12 * 1024 * 1024


class PublicationError(Exception):
    """Safe status for the caller. Never echo subprocess output or itinerary data."""


def settings():
    if CONFIG.is_symlink() or CONFIG.parent.is_symlink():
        raise PublicationError("发布配置不能是符号链接")
    if not CONFIG.exists():
        return None
    st = CONFIG.stat()
    if not CONFIG.is_file() or st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise PublicationError("请检查本机 pages.json 的所有者与权限 600")
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    if not isinstance(cfg, dict) or type(cfg.get("sync_on_delivery")) is not bool:
        raise PublicationError("pages.json 需要布尔值 sync_on_delivery")
    if not cfg["sync_on_delivery"]:
        return None
    if (not all(isinstance(cfg.get(k), str) for k in ("repository", "branch", "site"))
            or not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_-][A-Za-z0-9_.-]*", str(cfg.get("repository")))
            or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._-]*", str(cfg.get("branch", "")))
            or cfg.get("visibility") not in ("public", "private")
            or not re.fullmatch(r"https://[a-zA-Z0-9.-]+/(?:[a-zA-Z0-9._-]+/)*", str(cfg.get("site")))):
        raise PublicationError("请核对 pages.json 的仓库、分支、可见性与 HTTPS 站点根地址")
    try:
        cf = mirror.settings(cfg)
        if private_source(cfg) and not cf:
            raise PublicationError("私有来源需要 Cloudflare 发布目标")
    except mirror.MirrorError as exc:
        raise PublicationError(str(exc)) from None
    return cfg


def eligible(path, trip):
    """Keep fixtures, archived files and explicitly marked drafts offline."""
    if {"examples", "tests", "_history"} & set(Path(path).resolve().parts):
        return False
    if trip.get("draft") or trip.get("private") or trip.get("demo") or trip.get("example"):
        return False
    if re.match(r"^(?:demo|test|sample|example|fixture)(?:[-_]|$)", str(trip.get("trip_id")), re.I):
        return False
    if any(marker in json.dumps(trip, ensure_ascii=False)
           for marker in ("demo-estimate", "示例数据", "仅供测试")):
        return False
    return not any("示例" in str(s) for s in trip.get("assumptions") or [])


# Redact before rendering, so the itinerary JSON, checklist, URLs and both visible
# versions agree. Reject ambiguous credentials instead of trying to repair them.
SENSITIVE = re.compile(
    r"(?:https?://[^/\s]+@|(?:[?&#])(?:k|key|api[_-]?key|token|xsec_token|access_token|jwt|sign|signature)="
    r"(?!\$\{window\.AMAP_KEY\})[^&\s\"'<>]+|(?:sk-|tc-|ghp_|github_pat_)[a-z0-9_-]{20,}|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY|Bearer\s+\S+|(?:https?://)?(?:127\.0\.0\.1|localhost)[:/]|"
    r"file:///|/Users/|/home/|[a-z0-9._%+-]{1,64}@[a-z0-9.-]+\.[a-z]{2,}|"
    r"(?<![0-9a-z])[a-f0-9]{32}(?![0-9a-z])|"
    r"(?:身份证号|取票号|检票码|取票码|订单号|预约码|车牌|手机号|乘客姓名)\s*[:：]?\s*[a-z0-9-]{4,})", re.I)
PHONE = re.compile(r"(?<![a-zA-Z0-9])(?:\+?86[- ]?)?1[3-9](?:[- ]?\d){9}(?![a-zA-Z0-9])")
ID_NUMBER = re.compile(r"(?<![a-zA-Z0-9])\d{17}[\dXx](?![a-zA-Z0-9])")
SEAT = re.compile(r"\d{1,2}车(?:厢)?[ ：:]*\d{1,2}[A-F](?:\s*/\s*\d{0,2}[A-F])?")
PLATE = re.compile(r"[京津沪渝冀豫云辽黑湘皖鲁新苏浙赣鄂桂甘晋蒙陕吉闽贵粤青藏川宁琼]\s*[A-Z][· ]?[A-Z0-9]{5,6}\b")
PRIVATE_FIELD = re.compile(
    r"(?:phone|mobile|contact|passenger|driver|real_name|guest_name|id_card|passport|license_plate|"
    r"ticket_no|order|booking_code|pickup_code|password|token|cookie|secret|api_key|authorization|"
    r"身份证号|联系电话|手机号|订单号|取票号|检票码|乘客姓名|司机姓名|车牌|座位号)(?:_.*)?$|seat(?:_no|_number)?$", re.I)


def check_text(text):
    plain = unquote(html.unescape(text))
    if any(rx.search(plain) for rx in (SENSITIVE, PHONE, ID_NUMBER, SEAT, PLATE)):
        raise PublicationError("发现可能的私密信息、签名链接或本地地址，请检查公开副本")


def redact(value):
    if isinstance(value, dict):
        return {k: redact(v) for k, v in value.items() if not PRIVATE_FIELD.fullmatch(k) and k != "deleted"}
    if isinstance(value, list):
        return [redact(v) for v in value]
    if not isinstance(value, str):
        return value
    text = re.sub(r"(姓名|联系人|乘客|入住人|导游|司机)[：:]\s*[\u4e00-\u9fff·]{2,6}(?=[，、。；\s]|$)", r"\1见订单", value)
    text = re.sub(r"(司机|联系人|乘客|入住人|导游)[：: ]*[\u4e00-\u9fff]{2,4}(?=[，、 ]*1[3-9]\d{9})", r"\1", text)
    text = re.sub(r"(取票号|取票码|检票码|订单号?|预约码|身份证号)[：: ]*[A-Za-z0-9-]{4,}", r"\1见原订单", text)
    for rx, label in ((ID_NUMBER, "证件已隐藏"), (PHONE, "电话见订单"), (SEAT, "座位见车票"), (PLATE, "车牌见订单")):
        text = rx.sub(label, text)
    check_text(text)
    return text


def embedded(page):
    match = re.search(r"window\.tripData\s*=\s*", page)
    if not match:
        raise PublicationError("缺少交互版行程数据")
    return json.JSONDecoder().raw_decode(page[match.end():])[0]


def check_pair(page, flat):
    trip = embedded(page)
    public_only(trip)
    check_public_fields(trip)
    flat_text = html.unescape(re.sub(r"<[^>]*>", "", flat))
    if trip.get("edition") and f'data-revision="{html.escape(trip["revision"])}"' not in flat:
        raise PublicationError("离线路书版本与网页不符")
    if (not trip.get("days") or any("weather_points" in d for d in all_days(trip))
            or trip["trip_name"].split("（")[0].strip() not in flat_text
            or trip != redact(trip) or re.search(r"<(?:script|details|input)\b", flat, re.I)
            or any(d["date"] not in flat for d in trip["days"])):
        raise PublicationError("两版日期或公开字段异常，请复核行程、静态版和天气点")
    for text in (page, flat):
        if not 0 < len(text.encode()) <= LIMIT or "</html>" not in text.lower():
            raise PublicationError("HTML 不完整或超过 12 MiB")
        check_text(text)
    return trip


def check_preparation(trip, page, pair):
    """Only accept an exact re-render, with the same trip/version and public schema."""
    if not trip.get("edition") and pair is None:
        return
    if not trip.get("edition") or not pair or len(pair) != 2:
        raise PublicationError("同次交付需要行前准备及离线副本")
    live, flat = pair
    try:
        prep = json.JSONDecoder().raw_decode(live.split("<script>window.prepData=", 1)[1])[0]
        validate_prep(trip, prep)
        if prep != redact(prep) or "window.travelSchema="+js_data(schema(prep))+";" not in page:
            raise ValueError
        for text in pair:
            check_text(text)
            if not (0 < len(text.encode()) <= LIMIT and text.endswith("</html>")):
                raise ValueError
        if re.search(r"<(?:script|form|input|button|details|iframe|a)\b", flat, re.I):
            raise ValueError
        # Presentation is the same inline design on both files. Compare all content,
        # including the interactive script, against a fresh render of the public input.
        name = html.unescape(re.search(r'<main id="prep" class="tp" data-guide="([^"]+)">', live)[1])
        if not re.fullmatch(r"[^/\\?#]+[.]html", name):
            raise ValueError
        for actual, expected in zip(pair, render_preparation(trip, prep, guide=name)):
            def without_style(s):
                return re.sub(r"<style>[^<]*</style>", "", s, count=1)
            if without_style(actual) != without_style(expected):
                raise ValueError
        if live.partition("</head>")[0] != flat.partition("</head>")[0]:
            raise ValueError
    except (AttributeError, ValueError, KeyError, IndexError, TypeError) as err:
        raise PublicationError("准备页版本、公开字段或离线内容不匹配") from err


def command(args, cwd=None, data=None):
    env = child_env("github") if args[0] in ("gh", "git") else child_env()
    env.update(GIT_TERMINAL_PROMPT="0", GH_PROMPT_DISABLED="1", GH_HOST="github.com")
    try:
        p = subprocess.run(args, input=data, cwd=cwd, env=env, capture_output=True, timeout=45)
    except (OSError, subprocess.TimeoutExpired):
        raise PublicationError(f"{args[0]} 不可用或操作超时") from None
    if p.returncode:
        raise PublicationError(f"{args[0]} 操作未成功，请检查网络、登录与权限")
    return p.stdout


def api(endpoint):
    for attempt in range(2):
        try:
            return json.loads(command(["gh", "api", "--hostname", "github.com", endpoint]))
        except PublicationError:
            if attempt:
                raise


def private_source(cfg):
    return cfg.get("visibility") == "private"


def share_site(cfg):
    return mirror.site(cfg["cloudflare"]) if private_source(cfg) else cfg["site"]


def target(cfg):
    repo = cfg["repository"]
    info = api("repos/" + repo)
    if private_source(cfg):
        if (info["full_name"].lower() != repo.lower() or info["visibility"] != "private"
                or not info["permissions"]["push"] or info.get("has_pages") is not False):
            raise PublicationError("请核对私有仓库、写入权限和 GitHub Pages 停用状态")
        return
    pages = api(f"repos/{repo}/pages")
    if (info["full_name"].lower() != repo.lower() or info["visibility"] != "public"
            or not info["permissions"]["push"] or not pages.get("public")
            or pages.get("build_type") != "legacy" or pages["html_url"] != cfg["site"]
            or pages.get("source") != {"branch": cfg["branch"], "path": "/"}):
        raise PublicationError("GitHub 仓库或 Pages 来源与本机授权不一致，未上传")


def route(trip, index, names, requested=None):
    identity = trip.get("trip_id")
    if identity is not None and (not isinstance(identity, str) or not identity.strip()):
        raise PublicationError("无效 trip_id")
    if not identity and not requested:
        raise PublicationError("新旅行需要稳定的 trip_id。迁移旧页时请明确指定 --pages-path")
    stamp = hashlib.sha256(identity.encode()).hexdigest() if identity else ""
    matches = re.findall(rf'<a class="card" href="\./({SLUG})/" data-trip="{stamp}"(?: target="_blank" rel="noopener noreferrer")?>', index) if stamp else []
    if len(matches) > 1 or (matches and requested and requested != matches[0]):
        raise PublicationError("同一旅行的发布路径有冲突")
    if requested is not None and not re.fullmatch(SLUG, requested):
        raise PublicationError("发布路径应为 YYYYMMDD-目的地拼音")
    if matches:
        return matches[0], stamp
    if requested:
        return requested, stamp
    prefix = date.fromisoformat(trip["days"][0]["date"]).strftime("%Y%m%d")
    hint = str(trip.get("trip_slug", "")).removesuffix("-" + trip["days"][0]["date"])
    try:
        slug = hint if re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", hint) else city_slug(trip["city"])
    except (KeyError, ValueError):
        slug = "trip-" + stamp[:10]
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        slug = "trip-" + stamp[:10]
    name = prefix + "-" + slug
    if name in names:
        name += "-" + stamp[:10]
    return name, stamp


LIBRARY = "<!-- travel-library-v1 -->"


def library_rows(readme, cfg, slug, first, title, versions):
    """Keep the original Pages links and use repository files for offline access."""
    cf = mirror.site(cfg["cloudflare"])
    lines = readme.splitlines(keepends=True)
    dates = [(i, line[2:12]) for i, line in enumerate(lines)
             if re.match(r"^\| \d{4}-\d\d-\d\d \| ", line)]
    if not dates:
        raise PublicationError("多格式目录缺少日期行，请核对 README")
    old = {}
    for i, _ in dates:
        for path in versions:
            if f"]({cf}{slug}/{path})" in lines[i]:
                if path in old:
                    raise PublicationError("多格式目录含重复条目")
                old[path] = i
    # In-place updates keep curated names and the order of trips sharing a date.
    block = []
    for path, (offline, pdf, changed, exists) in versions.items():
        previous = lines[old[path]] if path in old else ""
        label = title + (" · 行前准备" if path else "")
        if previous:
            label = previous.split(" | ", 2)[1]
        pdf_label = "上版 PDF" if changed or "[上版 PDF]" in previous else "PDF"
        attachment = f"[{pdf_label}](./{pdf})" if exists else "—"
        page = slug + "/" + path
        status = "预留" if private_source(cfg) else "打开"
        block.append(f"| {first} | {label} | [{status}]({cfg['site']}{page}) | "
                     f"[打开]({cf}{page}) | [HTML](./{offline}) | {attachment} |\n")
    pos = (min(old.values()) if old and lines[min(old.values())][2:12] == first else
           next((i for i, day in dates if day < first), dates[-1][0] + 1))
    for i in old.values():
        lines[i] = ""
    lines[pos:pos] = block
    return "".join(lines)


def catalogs(index, readme, site, slug, stamp, trip, paired=False, *, library=None):
    """Replace only this guide's entries, retaining existing hand-written content."""
    first = date.fromisoformat(trip["days"][0]["date"]).isoformat()
    last = date.fromisoformat(trip["days"][-1]["date"]).isoformat()
    title = html.escape(" ".join(trip["trip_name"].split())[:96])
    title_md = re.sub(r"([\\\[\]|*_~])", r"\\\1", title)
    span = first if first == last else first + " 至 " + last
    url = site + slug + "/"
    tag = f' data-trip="{stamp}"' if stamp else ""
    entry = (f'<a class="card" href="./{slug}/"{tag} target="_blank" rel="noopener noreferrer"><div class="date">{span}</div>'
             f'<div class="name">{title}</div></a>\n')
    row = f'| {first} | [{title_md}]({url}) | [打开静态版]({url}offline_flat.html) |\n'
    if paired and not library:
        entry += f'<a class="extra" href="./{slug}/prepare.html" target="_blank" rel="noopener noreferrer">行前准备 ↗</a>\n'
        row = (f'| {first} | [{title_md}]({url}) · [行前准备]({url}prepare.html) | '
               f'[路书]({url}offline_flat.html) · [准备]({url}prepare_offline.html) |\n')
    if not index:
        index = ('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
                 '<meta name="viewport" content="width=device-width,initial-scale=1">'
                 '<title>旅行攻略</title><style>body{max-width:42rem;margin:auto;padding:1rem;font:18px/1.6 sans-serif}'
                 '.card{display:block;border-top:1px solid #ccc;padding-top:1rem;margin-top:1rem}'
                 '.date,.extra{font-size:.9rem}</style></head><body><header><h1>旅行攻略</h1></header>\n</body></html>\n')
    index = re.sub(rf'<a class="(?:card|extra)" href="\./{slug}/(?:(?:offline_flat|prepare)\.html)?"[^>]*>.*?</a>[ \t]*\n?',
                   "", index, flags=re.S)
    if f'./{slug}/' in index:
        raise PublicationError("旧目录入口格式不明确，请先核对该路径")
    cards = list(re.finditer(r'<a class="card" href="\./[^"]+/"[^>]*><div class="date">(\d{4}-\d\d-\d\d)', index))
    end = re.search(r"<footer\b|</body>", index)
    if not end:
        raise PublicationError("目录缺少可插入的位置，保留原站点")
    pos = next((m.start() for m in cards if m[1] < first), end.start())
    index = index[:pos] + entry + index[pos:]
    if library:
        cfg, versions = library
        return index, library_rows(readme, cfg, slug, first, title_md, versions)
    lines = [line for line in readme.splitlines(True) if not (line.startswith("| ") and f"]({url})" in line)]
    rows = [(i, line[2:12]) for i, line in enumerate(lines) if re.match(r"^\| \d{4}-\d\d-\d\d \| ", line)]
    if rows:
        pos = next((i for i, day in rows if day < first), rows[-1][0]+1)
    else:
        header = "| 出发日期 | 交互攻略 | 静态展开版 |"
        pos = next((i+2 for i, line in enumerate(lines) if line.strip() == header), None)
        if pos is None:
            lines.append(f"\n\n[打开全部攻略]({site})\n\n{header}\n| --- | --- | --- |\n")
            pos = len(lines)
    lines.insert(pos, row)
    return index, "".join(lines)


def reading_codes(page, trip, base):
    """Use only the confirmed Pages address. Never send a note ID to a QR service."""
    try:
        import qrcode
    except ImportError:
        print("未安装可选的 qrcode，保留原题和 App 入口，略过扫码。", file=sys.stderr)
        return page
    parts = []
    for day in all_days(trip):
        for poi in day.get("pois", []):
            if not poi.get("reading"):
                continue
            n, idx = int(day["day"]), int(poi["idx"])
            code = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=4)
            branch = "&variant="+day["variant_id"] if day.get("variant_id") else ""
            code.add_data(f"{base}?note={idx}{branch}#day-{n}", optimize=0)
            code.make(fit=True)
            matrix = code.get_matrix()
            width = len(matrix)
            path = "".join(f"M{match.start()} {y}h{len(match[0])}v1H{match.start()}z"
                           for y, row in enumerate(matrix)
                           for match in re.finditer("1+", "".join("1" if bit else "0" for bit in row)))
            parts.append(f'<template id="qr-d{n}-p{idx}{variant_suffix(day)}"><svg viewBox="0 0 {width} {width}" role="img" '
                         f'aria-label="扫码打开笔记卡片" shape-rendering="crispEdges">'
                         f'<rect fill="white" width="{width}" height="{width}"/>'
                         f'<path fill="#211b15" d="{path}"/></svg></template>')
    return page.replace("<!-- READING_CODES -->", "".join(parts), 1)


def check_upgrade(previous, current):
    """IDs are storage keys. Reject ambiguous reuse before changing a shared site."""
    if previous == current:
        return
    if previous["revision"] == current["revision"]:
        raise PublicationError("准备内容已更新，请同时更新路书和准备页的 revision")
    def indexed(rows):
        return {r["id"]: r for r in rows}

    changed = []
    for field, attrs in (("groups", ("category","use_date","end_date","branch")),
                         ("events", ("type","date","time","use_date","group","when","leg_index"))):
        old, new = indexed(previous[field]), indexed(current[field])
        for key in sorted(old.keys() & new.keys()):
            a,b = old[key],new[key]
            if any(a.get(k)!=b.get(k) for k in attrs):
                changed.append(key)
                continue
            if field != "groups":
                continue
            before,after = indexed(a["options"]),indexed(b["options"])
            for opt in sorted(before.keys() & after.keys()):
                def identity(o):
                    if b["category"] == "住宿":
                        return o.get("lookup") or o["title"]
                    if b["category"] == "交通":
                        return o.get("service_no") or re.findall(
                            r"(?<![A-Z0-9])[A-Z][A-Z0-9]?\s?\d{2,5}(?!\d)",o["title"]+" "+o["detail"])
                    return o.get("lookup")
                if identity(before[opt]) != identity(after[opt]):
                    changed.append(key+"/"+opt)
    def packing(data):
        return {(kit["id"],i["id"]):i["text"] for kit in data["packing"] for i in kit["items"]}
    before, after = packing(previous),packing(current)
    changed.extend("/".join(k) for k in sorted(before.keys() & after.keys()) if before[k] != after[k])
    if changed:
        raise PublicationError("以下编号对应的日期、班次、住宿或提醒已改变，请换用新编号并核对关联项：" +
                               "、".join(changed[:12]))


def sync_tree(directory, origin, cfg, trip, page, flat, requested, dry_run=False, prep_pair=None):
    # No checkout, hooks from the repository, local index or working files involved.
    def git(*args, data=None):
        return command(["git", "-c", "http.version=HTTP/1.1", "-c", "credential.helper=",
                        "-c", "credential.helper=!gh auth git-credential", *args], directory, data)

    ref = "refs/heads/" + cfg["branch"]
    git("init", "-q")
    for attempt in range(2):
        try:
            git("fetch", "-q", "--no-tags", "--depth=1", origin, ref)
            break
        except PublicationError:
            if attempt:
                raise
    base = git("rev-parse", "FETCH_HEAD").decode().strip()
    git("read-tree", base)
    paths = {}
    for record in git("ls-tree", "-rz", base).decode().strip("\0").split("\0"):
        if record:
            meta, path = record.split("\t", 1)
            paths[path] = meta.split()

    def read(path):
        if path not in paths:
            return ""
        if paths[path][0] != "100644":
            raise PublicationError("目标必须为普通文件")
        return git("cat-file", "blob", paths[path][2]).decode()

    index, readme = read("index.html"), read("README.md")
    names = {p.split("/")[0] for p in paths}
    slug, stamp = route(trip, index, names, requested)
    main, offline = slug + "/index.html", slug + "/offline_flat.html"
    prepare, backup = slug + "/prepare.html", slug + "/prepare_offline.html"
    check_preparation(trip, page, prep_pair)
    if prepare in paths or backup in paths:
        if not prep_pair:
            raise PublicationError("请同时更新此行程的行前准备，避免旧文件残留")
        old = read(prepare).partition("<script>window.prepData=")[2]
        if not old or json.JSONDecoder().raw_decode(old)[0].get("trip_id") != trip.get("trip_id"):
            raise PublicationError("准备页属于其他行程，未覆盖")
        current = prep_pair[0].partition("<script>window.prepData=")[2]
        check_upgrade(json.JSONDecoder().raw_decode(old)[0], json.JSONDecoder().raw_decode(current)[0])
    # Site administrators provision this public, domain-restricted file separately.
    # Never read its contents or carry a credential from the build machine to Git.
    if (not trip.get("weather_endpoint") and paths.get("weather-site.json", [None])[0] == "100644"
            and "<!-- WEATHER_SITE -->" in page):
        meta = '<meta name="travel-weather-site" content="' + html.escape(cfg["site"], quote=True) + '">'
        page = page.replace("<!-- WEATHER_SITE -->", meta, 1)
        check_pair(page, flat)
    if paths.get("amap-site.json", [None])[0] == "100644" and "<!-- AMAP_SITE -->" in page:
        meta = '<meta name="travel-amap-site" content="' + html.escape(cfg["site"], quote=True) + '">'
        page = page.replace("<!-- AMAP_SITE -->", meta, 1)
        check_pair(page, flat)
    if "<!-- READING_CODES -->" in page:
        page = reading_codes(page, trip, share_site(cfg) + slug + "/")
        check_pair(page, flat)
    if slug in names:
        previous = embedded(read(main))
        old_id = previous.get("trip_id")
        if ((old_id and old_id != trip.get("trip_id")) or
                (not old_id and (not requested or previous["days"][0]["date"] != trip["days"][0]["date"]))):
            raise PublicationError("目录已属于其他行程，未覆盖")
    root = share_site(cfg)
    library = None
    if LIBRARY in readme:
        if not cfg.get("cloudflare"):
            raise PublicationError("多格式目录需要 Cloudflare 站点配置")
        versions = {}
        def version(path, source, pdf, text):
            versions[path] = (source, pdf, text != read(source),
                              paths.get(pdf, [None])[0] == "100644")
        version("", offline, slug + "/guide.pdf", flat)
        if prep_pair:
            version("prepare.html", backup, slug + "/prepare.pdf", prep_pair[1])
        library = (cfg, versions)
    elif private_source(cfg):
        readme = readme.replace(cfg["site"], root)
    already_linked = (f'./{slug}/"' in index and f'./{offline}"' not in index and
                      all(f"({root}{name})" in readme for name in (slug + "/", offline)))
    stable = not stamp or f'data-trip="{stamp}"' in index
    if prep_pair:
        already_linked = already_linked and f'./{prepare}"' in index and all(
            f"({root}{p})" in readme for p in (prepare, backup))
    if library:
        already_linked = (f'./{slug}/"' in index and f'./{prepare}"' not in index and
                          all(not changed and f"](./{source})" in readme
                              for source, _, changed, _ in versions.values()))
    if not (already_linked and stable and page == read(main) and flat == read(offline)):
        index, readme = catalogs(index, readme, root, slug, stamp, trip, bool(prep_pair), library=library)
    files = {main: page, offline: flat, "index.html": index, "README.md": readme}
    if prep_pair:
        files.update({prepare: prep_pair[0], backup: prep_pair[1]})
    changes = {name: text for name, text in files.items() if read(name) != text}
    if dry_run:
        print("预览，未上传。待更新文件", ", ".join(changes) or "无")
        return base, slug, files
    if not changes:
        return base, slug, files
    for name, text in changes.items():
        blob = git("hash-object", "-w", "--stdin", data=text.encode()).decode().strip()
        git("update-index", "--add", "--cacheinfo", "100644", blob, name)
    tree = git("write-tree").decode().strip()
    user = api("user")
    login = user["login"]
    email = f"{int(user['id'])}+{login}@users.noreply.github.com"
    new = git("-c", "user.name=" + login, "-c", "user.email=" + email,
              "commit-tree", tree, "-p", base, "-m", "Update travel guide " + slug).decode().strip()
    # An ordinary fast-forward push rejects a competing update. Never force or
    # automatically replay a stale guide over someone else's newer edition.
    try:
        git("push", "-q", origin, new + ":" + ref)
    except PublicationError:
        if not git("ls-remote", origin, ref).startswith((new + "\t").encode()):
            raise PublicationError("推送未确认，检查远端并发更新和 GitHub 权限后再试") from None
    return new, slug, files


def fetch_url(url):
    response = command(["curl", "--disable", "--silent", "--fail", "--compressed", "--http1.1",
                        "--max-time", "15", "--max-filesize", str(LIMIT), "--proto", "=https",
                        "--write-out", "%{http_code}", url])
    if not response.endswith(b"200"):
        raise PublicationError("页面未返回 HTTP 200")
    return response[:-3]


def verify(cfg, sha, files, attempts=18):
    repo, site = cfg["repository"], cfg["site"]
    if private_source(cfg):
        if api(f"repos/{repo}/commits/{cfg['branch']}")["sha"] != sha:
            raise PublicationError("私有仓库提交已变动")
        return
    # The remote SHA binds all four blobs, including README. Pages serves the
    # directory URL instead of index.html. Never accept an old cached HTML page.
    pending = {site + name.removesuffix("index.html"): text.encode()
               for name, text in files.items() if name.endswith(".html")}
    built = False
    deadline = time.monotonic() + 150
    for i in range(attempts):
        if time.monotonic() > deadline:
            break
        if i:
            time.sleep(5)
        try:
            if not built:
                state = api(f"repos/{repo}/pages/builds/latest")
                if state.get("commit") != sha:
                    continue
                if state["status"] == "errored":
                    break
                if state["status"] != "built":
                    continue
                built = True
            for url in list(pending):
                if fetch_url(url + "?v=" + sha[:12]) == pending[url]:
                    del pending[url]
            if not pending:
                current = api(f"repos/{repo}/commits/{cfg['branch']}")
                if current["sha"] == sha:
                    return
                break
        except PublicationError:
            continue
    raise PublicationError("Pages 构建或线上内容未核实，请检查部署状态并重试")


def retarget_codes(page, base):
    # The old QR target is encoded in an SVG, invisible to ordinary URL rewriting.
    pattern = r'(?:<template id="qr-[^"]+">.*?</template>\s*)+'
    def replace(match):
        rendered = reading_codes("<!-- READING_CODES -->", embedded(page), base)
        ids = r'<template id="(qr-[^"]+)"'
        if sorted(re.findall(ids, rendered)) != sorted(re.findall(ids, match.group())):
            raise PublicationError("无法更新站内二维码，请检查 qrcode 和路线数据")
        return rendered
    return re.sub(pattern, replace, page, flags=re.S)


def mirror_snapshot(cfg, sha):
    # Only gh accesses private archives. Never extract untrusted paths to disk.
    import io
    import tarfile
    if not re.fullmatch("[a-f0-9]{40}", sha):
        raise PublicationError("主站提交编号无效")
    url = "https://codeload.github.com/" + cfg["repository"] + "/tar.gz/" + sha
    if private_source(cfg):
        for attempt in range(2):
            try:
                data = command(["gh", "api", "--hostname", "github.com", "repos/"+cfg["repository"]+"/tarball/"+sha])
                break
            except PublicationError:
                if attempt:
                    raise
    else:
        data = command(["curl", "--disable", "-fsS", "--proto", "=https", "--max-time", "18",
                        "--retry", "1", "--max-filesize", "67108864", url])
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
            entries = {}
            for entry in archive:
                name = entry.name.partition("/")[2]
                if not entry.isfile() or entry.mode & 0o111:
                    continue
                if name in entries or entry.size > LIMIT:
                    raise PublicationError("来源归档含重复或超限文件")
                entries[name] = entry
            files = mirror.snapshot(cfg, {name:"100644" for name in entries},
                                    lambda name: archive.extractfile(entries[name]).read(), SLUG)
            if private_source(cfg):
                for name, raw in files.items():
                    if name.endswith("/index.html") and b'<template id="qr-' in raw:
                        files[name] = retarget_codes(raw.decode(), share_site(cfg)+name.removesuffix("index.html")).encode()
            return files
    except tarfile.TarError:
        raise PublicationError("来源归档不可用") from None


def sync_mirror(cfg, sha=None, *, export=None, verify_only=False, required=None):
    cf = mirror.settings(cfg)
    if not cf:
        raise PublicationError("未启用 Cloudflare Pages")
    repo = "repos/" + cfg["repository"]
    def current():
        return api(repo + "/commits/" + cfg["branch"])["sha"]
    try:
        if sha is None or private_source(cfg):
            target(cfg)
        if sha is None:
            sha = current()
        if not private_source(cfg):
            build = api(repo + "/pages/builds/latest")
            if build.get("commit") != sha or build.get("status") != "built":
                raise PublicationError("GitHub Pages 尚未完成该版本构建")
        files = mirror_snapshot(cfg, sha)
        if required and not set(required).issubset(files):
            raise PublicationError("仓库已核实，Cloudflare 缺少目标页，请核对目录或 cloudflare.comparisons")
        if export:
            mirror.export_zip(files, export)
            print("已导出备用站上传包，尚未发布", export)
            return
        if not verify_only:
            mirror.check(cf)
            if current() != sha:
                raise PublicationError("主分支已有更新，未部署旧版本")
            mirror.deploy(cf, files, sha)
        mirror.verify(cf, files)
        if current() != sha:
            raise PublicationError("主分支已更新，需重新核对备用站")
    except (ValueError, OSError, TypeError, KeyError, AttributeError):
        raise PublicationError("请核对备用站配置、归档和输出路径") from None
    except mirror.MirrorError as exc:
        raise PublicationError("Cloudflare 站点未确认。"+str(exc)) from None
    print("已核对 Cloudflare 目录和配套文件", mirror.site(cf), sha[:12])


def publish(cfg, page, flat, requested=None, dry_run=False, *, prep_pair=None):
    trip = check_pair(page, flat)
    check_preparation(trip, page, prep_pair)
    if not eligible(Path("."), trip):
        raise PublicationError("示例、草案或私密行程不能发布")
    target(cfg)
    with TemporaryDirectory(prefix="guide-pages-") as directory:
        origin = "https://github.com/" + cfg["repository"] + ".git"
        sha, slug, files = sync_tree(directory, origin, cfg, trip, page, flat, requested, dry_run, prep_pair)
    if dry_run:
        return
    print("远端提交", sha, flush=True)
    try:
        verify(cfg, sha, files)
    except (PublicationError, ValueError, KeyError, TypeError) as exc:
        raise PublicationError(f"仓库已有提交 {sha[:12]}，Pages 尚未核实") from exc
    if private_source(cfg):
        sync_mirror(cfg, sha, required=[k for k in files if k.endswith(".html")])
    url = share_site(cfg) + slug + "/"
    print("交互版", url)
    if prep_pair:
        print("行前准备", url+"prepare.html")
        print("行前离线备用", url+"prepare_offline.html")
    print("离线备用下载", url + "offline_flat.html")
    if cfg.get("cloudflare") and not private_source(cfg):
        sync_mirror(cfg, sha, required=[k for k in files if k.endswith(".html")])
        backup = mirror.site(cfg["cloudflare"]) + slug + "/"
        print("备用路书", backup)
        if prep_pair:
            print("备用行前准备", backup+"prepare")


def check_deployment(cfg):
    """Check the target separately from the last deployment, without writing to Pages."""
    target(cfg)
    if private_source(cfg):
        api(f"repos/{cfg['repository']}/commits/{cfg['branch']}")["sha"]
        return "private"
    try:
        state = api("repos/" + cfg["repository"] + "/pages/builds/latest")
        status = state.get("status") if isinstance(state, dict) else None
    except (PublicationError, ValueError):
        status = None
    if status == "built":
        return "built"
    if status in ("building", "queued"):
        return "building"
    return "errored" if status in ("errored", "failed") else "unknown"


def main():
    parser = argparse.ArgumentParser(description="核对发布配置，或发布一对已经人工验收的旧版路书")
    parser.add_argument("--check", action="store_true", help="只读核实 Pages 配置和权限")
    parser.add_argument("--reviewed", nargs=2, type=Path, metavar=("INTERACTIVE", "FLAT"),
                        help="已核对两版为同一旅行且适合公开。仅用于旧稿换肤或人工验收")
    parser.add_argument("--pages-path", help="既有旅行的目录名")
    parser.add_argument("--dry-run", action="store_true", help="只读比较，不推送")
    parser.add_argument("--mirror", action="store_true", help="从已授权的 GitHub 仓库重新同步 Cloudflare")
    parser.add_argument("--verify-mirror", action="store_true", help="仅核对 Cloudflare 文件")
    parser.add_argument("--mirror-zip", type=Path, help="仅导出手动上传包，不覆盖已有文件")
    args = parser.parse_args()
    if sum(map(bool, (args.check, args.reviewed, args.mirror, args.verify_mirror, args.mirror_zip))) != 1:
        parser.error("请选择一项核验、发布或备用站操作")
    if not args.reviewed and (args.dry_run or args.pages_path):
        parser.error("--dry-run 与 --pages-path 仅用于 --reviewed")
    try:
        cfg = settings()
        if not cfg:
            raise PublicationError("本机未开启 Pages 同步")
        if args.mirror or args.mirror_zip or args.verify_mirror:
            sync_mirror(cfg, export=args.mirror_zip, verify_only=args.verify_mirror)
            return
        if args.check:
            status = check_deployment(cfg)
            if status not in ("built", "private"):
                parser.error("Pages 权限与来源已核实。最新部署" +
                             {"errored": "失败", "building": "尚在进行", "unknown": "状态未知"}[status])
            print("已核实私有仓库、分支与写入权限，GitHub Pages 已关闭" if status=="private" else
                  "已核实仓库、分支、写入权限与 Pages 来源，最近一次部署成功")
            if cfg.get("cloudflare"):
                mirror.check(cfg["cloudflare"])
                print("已核对 Cloudflare 登录和直接上传项目，未试写")
            return
        page, flat = args.reviewed
        if any(p.is_symlink() or p.suffix != ".html" or not eligible(p, {}) for p in (page, flat)):
            raise PublicationError("请使用已验收的正式 HTML 文件")
        publish(cfg, page.read_text(encoding="utf-8"), flat.read_text(encoding="utf-8"),
                args.pages_path, args.dry_run)
    except (PublicationError, mirror.MirrorError) as exc:
        parser.error(str(exc))
    except (ValueError, KeyError, TypeError, OSError, IndexError, AttributeError):
        parser.error("请检查发布配置、行程字段和文件内容，未确认上线")


if __name__ == "__main__":
    main()
