#!/usr/bin/env python3
"""Build a static route comparison from separately generated itineraries."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from html import escape, unescape
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from urllib.parse import quote
from zipfile import ZIP_DEFLATED, ZipFile, BadZipFile

import publish_pages as pages
from check_plan import page_data
from render_offline import render_offline
from style_guide import trip_design

ASSETS = Path(__file__).resolve().parents[1] / "assets"
SLUG = re.compile(pages.SLUG)
CSS_URL = re.compile(r"url\(\s*([^)]+)\)", re.I)


@dataclass
class Route:
    path: Path
    trip: dict
    days: dict
    label: str
    highlight: str
    consideration: str
    offline: Path | None
    slug: str | None
    href: str
    prep: dict | None = None
    prep_backup: Path | None = None


@dataclass
class Comparison:
    ident: str
    title: str
    summary: str
    focus: list[str]
    important_dates: dict[str, str]
    routes: list[Route]

    @property
    def stamp(self) -> str:
        return sha256(self.ident.encode("utf-8")).hexdigest()

    @property
    def marker(self) -> str:
        return f'<meta name="travel-comparison-id" content="{self.stamp}">'


def plain(value, name, required=False):
    if not isinstance(value, str) or (required and not value.strip()):
        raise ValueError(f"请填写{name}文本")
    return value.strip()


def clean_date(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("请使用 YYYY-MM-DD 日期")
    return value


def child(root, value, suffix):
    raw = Path(plain(value, "路线文件", required=True))
    if raw.is_absolute() or ".." in raw.parts or raw.suffix != suffix:
        raise ValueError("路线文件必须使用对照清单目录内的相对路径")
    path = root / raw
    if path.resolve() != path or not path.is_file():
        raise ValueError("路线文件缺失或经由符号链接")
    return path


def days_of(trip):
    days = trip.get("days")
    if not isinstance(days, list) or not days:
        raise ValueError("路线须有逐日安排")
    result = {}
    for expected, day in enumerate(days, 1):
        stamp = clean_date(day["date"])
        if type(day.get("day")) is not int or day["day"] != expected:
            raise ValueError("路线日序从 1 开始且连续")
        if result and stamp <= next(reversed(result)):
            raise ValueError("路线日期应按时间递增")
        result[stamp] = (expected, plain(day.get("region") or trip.get("city", ""), "每日地点", required=True),
                         plain(day.get("theme", ""), "每日概述"), plain(day.get("effort", ""), "行程强度"))
    return result


def compare_identity(expected, actual):
    if expected.get("edition") and page_data(expected) != actual:
        raise ValueError("配套路书正文或版本不符，请同步生成路书和行前准备")
    fields = ("trip_id", "trip_name", "city", "edition", "revision")
    if any(expected.get(k) != actual.get(k) for k in fields) or days_of(expected) != days_of(actual):
        raise ValueError("路线数据与交互成品不符，请重新生成该路线")


def check_paired_source(trip, prep, page, live, backup):
    try:
        embedded = json.JSONDecoder().raw_decode(live.partition("<script>window.prepData=")[2])[0]
        if embedded != prep:
            raise ValueError("准备页与原始数据不一致")
        pages.check_preparation(trip, page, (live, backup))
    except (ValueError, pages.PublicationError) as exc:
        raise ValueError("配套准备页或离线件过期，请重新生成") from exc


def load_manifest(source, output, *, hosted=False, hub_slug=None, include_offline=False):
    if source.is_symlink() or not source.is_file():
        raise ValueError("对照清单须为普通文件")
    root = source.resolve().parent
    spec = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(spec, dict) or spec.keys() - {"comparison_id", "title", "summary", "focus", "important_dates", "routes"}:
        raise ValueError("请核对对照清单字段")
    ident = plain(spec.get("comparison_id"), "comparison_id", required=True)
    title = plain(spec.get("title"), "对照页标题", required=True)
    summary = plain(spec.get("summary", ""), "总览")
    focus = spec.get("focus", [])
    if not isinstance(focus, list):
        raise ValueError("focus 须为文字列表")
    focus = [plain(item, "共同出行重点", required=True) for item in focus]
    important = spec.get("important_dates", {})
    if not isinstance(important, dict):
        raise ValueError("important_dates 须为日期与提示的对应表")
    important = {clean_date(k): plain(v, "重点日期提示", required=True) for k, v in important.items()}
    records = spec.get("routes")
    if not isinstance(records, list) or len(records) < 2:
        raise ValueError("至少提供两条已经生成的路线")
    routes, ids, slugs, labels, route_pages = [], set(), set(), set(), set()
    companion_paths = set()
    for number, record in enumerate(records, 1):
        if not isinstance(record, dict) or record.keys() - {"trip", "page", "offline", "prepare", "prepare_offline", "pages_path", "label", "highlight", "consideration"}:
            raise ValueError("请核对对照清单的 routes 字段")
        path = child(root, record.get("trip"), ".json")
        if path.name.endswith((".plan.json", ".design.json")):
            raise ValueError("route.trip 需要公开行程数据")
        trip = json.loads(path.read_text(encoding="utf-8"))
        trip_id = plain(trip.get("trip_id"), "trip_id", required=True)
        if trip_id in ids or trip_id == ident:
            raise ValueError("备选路线须分别使用独立 trip_id")
        ids.add(trip_id)
        plain(trip.get("trip_name"), "路线名称", required=True)
        days = days_of(trip)
        label = plain(record.get("label", f"方案 {number}"), "路线标签", required=True)
        if label in labels:
            raise ValueError("路线标签须不同")
        labels.add(label)
        default_page = path.with_suffix(".html").relative_to(root).as_posix()
        page = child(root, record.get("page", default_page), ".html")
        if page in route_pages or page == output.resolve():
            raise ValueError("交互成品路径不能重用")
        route_pages.add(page)
        compare_identity(trip, pages.embedded(page.read_text(encoding="utf-8")))
        flat_file = "offline_flat.html" if path.stem == "trip" else f"{path.stem}.offline.html"
        flat_path = record.get("offline", path.with_name(flat_file).relative_to(root).as_posix())
        offline = child(root, flat_path, ".html") if include_offline else None
        prep = backup = None
        if trip.get("edition"):
            def companion(name, suffix=".html"):
                local = path.with_name(name).relative_to(root).as_posix()
                return child(root, local, suffix)
            prefix = "" if path.stem == "trip" else path.stem+"."
            prep = json.loads(companion(path.stem+".prep.json",".json").read_text(encoding="utf-8"))
            def paired_file(key, name):
                return child(root,record[key],".html") if key in record else companion(prefix+name)
            live_path = paired_file("prepare","prepare.html")
            live = live_path.read_text(encoding="utf-8")
            backup = paired_file("prepare_offline","prepare_offline.html")
            for companion_path in (live_path,backup):
                if companion_path in companion_paths or companion_path == output.resolve():
                    raise ValueError("行前准备成品路径不能重用")
                companion_paths.add(companion_path)
            check_paired_source(trip, prep, page.read_text(encoding="utf-8"), live, backup.read_text(encoding="utf-8"))
        slug = record.get("pages_path")
        if hosted:
            if not isinstance(slug, str) or not SLUG.fullmatch(slug) or slug in slugs or slug == hub_slug:
                raise ValueError("请为每条路线填写不同的 Pages 目录名")
            slugs.add(slug)
        href = f"../{slug}/" if hosted else quote(Path(os.path.relpath(page, output.resolve().parent)).as_posix())
        routes.append(Route(path, trip, days, label, plain(record.get("highlight", ""), "路线看点"),
                            plain(record.get("consideration", ""), "取舍"),
                            offline, slug, href, prep, backup))
    if companion_paths & route_pages:
        raise ValueError("路书和准备页须使用独立路径")
    if include_offline:
        fallback_paths = {route.offline for route in routes}
        if (len(fallback_paths) != len(routes) or fallback_paths & (route_pages | companion_paths)
                or output.resolve() in fallback_paths):
            raise ValueError("每条路线的离线备份须使用独立离线成品")
    if any(key not in {d for r in routes for d in r.days} for key in important):
        raise ValueError("重点日期须落在至少一条路线内")
    return Comparison(ident, title, summary, focus, important, routes)


def short_date(value):
    d = date.fromisoformat(value)
    return f"{d.month} 月 {d.day} 日"


def render(comparison):
    e = escape
    title, routes = e(comparison.title), comparison.routes
    css = (ASSETS / "compare.css").read_text(encoding="utf-8")
    headers, cards = [], []
    for i, route in enumerate(routes):
        tone = f"tone-{i % 4}"
        label, name = e(route.label), e(route.trip["trip_name"])
        span = e(f"{short_date(min(route.days))}至{short_date(max(route.days))}" if len(route.days) > 1
                 else short_date(min(route.days)))
        lead = e(route.highlight)
        tradeoff = e(route.consideration)
        city = e(str(route.trip.get("city") or ""))
        details = (f'<p class="lead">{lead}</p>' if lead else "")
        details += f'<dl><div><dt>选之前留意</dt><dd>{tradeoff}</dd></div></dl>' if tradeoff else ""
        cards.append(f'<article class="choice {tone}"><div class="eyebrow"><span class="label">{label}</span>'
                     f'<span>{len(route.days)} 天 · {span}</span></div><h2>{name}</h2>'
                     f'{f"<p>{city}</p>" if city and city != name else ""}{details}'
                     f'<a class="open" href="{e(route.href)}" target="_blank" rel="noopener noreferrer" aria-label="打开{label}交互版">'
                     "打开交互版 ↗</a></article>")
        headers.append(f'<th class="{tone}" scope="col">{label}</th>')
    rows = []
    for stamp in sorted({day for route in routes for day in route.days}):
        note = comparison.important_dates.get(stamp)
        label = e(short_date(stamp))
        today = date.fromisoformat(stamp)
        weekday = "一二三四五六日"[today.weekday()]
        day_label = (f'<time datetime="{stamp}"><span aria-label="{label}">{today.month}/{today.day}</span>'
                     f'<small>周{weekday}</small></time>')
        flag = f'<small>{e(note)}</small>' if note else ""
        row_class = ' class="important"' if note else ""
        cells = []
        for i, route in enumerate(routes):
            if stamp not in route.days:
                cells.append('<td class="empty">当天无安排</td>')
                continue
            n, region, theme, effort = route.days[stamp]
            link = f"{e(route.href)}#day-{n}"
            theme_class = "theme short" if not effort else "theme"
            desc = f'<small class="{theme_class}">{e(theme)}</small>' if theme else ""
            if effort:
                desc += f'<small class="effort">{e(effort)}</small>'
            cells.append(f'<td class="tone-{i % 4}"><a href="{link}" target="_blank" rel="noopener noreferrer" aria-label="{e(route.label)}，{label}，{e(region)}">'
                         f'<strong>{e(region)}</strong>{desc}</a></td>')
        rows.append(f'<tr{row_class}><th scope="row">{day_label}{flag}</th>{"".join(cells)}</tr>')
    intro = f"<p>{e(comparison.summary)}</p>" if comparison.summary else ""
    points = "".join(f"<li>{e(point)}</li>" for point in comparison.focus)
    focus = f'<section class="focus"><h2>先看这些</h2><ul>{points}</ul></section>' if points else ""
    help_text = "先看每条路线的特点，再打开交互版。左右滑动顶部日期，点地图里的站名看位置，点时间看安排。"
    if any(p.get("reading") for r in routes for d in r.trip["days"] for p in d.get("pois", [])):
        help_text += "粉色按钮里有精选的小红书笔记。"
    help_text += "回到本页，点逐日对照表里的地点，就能比较同一天的安排。"
    wide = len(routes) > 3
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
{comparison.marker}
<title>{title}</title><style>{css}</style></head>
<body><main id="top">
<nav aria-label="本页导航"><span>旅行路线对照</span><a href="#compare">逐日对照 ↓</a></nav>
<header><h1>{title}</h1>{intro}</header>
{focus}<section class="choices" aria-label="路线方案">{"".join(cards)}</section>
<section id="compare"{' class="many-routes"' if wide else ''}><h2>同一天，各线怎么走</h2>
<p>点地点直达当天安排。<span class="advance">左右滑动表格查看其他路线。</span></p>
<div class="table-wrap" role="region" aria-label="逐日对照表" tabindex="0">
<table{' class="many"' if wide else ''} style="--routes:{len(routes)}">
<thead><tr><th scope="col">日期</th>{"".join(headers)}</tr></thead><tbody>{"".join(rows)}</tbody></table></div></section>
<section class="guide-help"><h2>怎么看攻略</h2>
<p>{help_text}</p>
<a href="#top">回到开头 ↑</a></section>
</main></body></html>
"""


def external_css(css):
    return "@import" in css.lower() or any(
        not url.strip().strip("\"'").startswith(("data:image/", "data:font/", "#"))
        for url in CSS_URL.findall(css))


class OfflineDocument(HTMLParser):
    """Allow inline styling and fragment links in standalone backup guides."""

    def __init__(self):
        super().__init__()
        self.style = False

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "iframe", "frame", "link", "object", "embed", "form", "base"}:
            raise ValueError("离线备用稿含在线组件，须重新生成离线版")
        self.style = self.style or tag == "style"
        for key, val in attrs:
            val = (val or "").strip()
            if (key.startswith("on") or key in {"srcset", "ping", "action", "formaction", "srcdoc"} or
                    (key in {"href", "xlink:href"} and not val.startswith("#")) or
                    (key in {"src", "poster", "background", "data"} and not val.startswith("data:image/")) or
                    (tag == "meta" and key == "http-equiv" and val.lower() == "refresh") or
                    (key == "style" and external_css(val))):
                raise ValueError("离线备用稿含外部跳转或资源，须重新生成离线版")

    def handle_endtag(self, tag):
        if tag == "style":
            self.style = False

    def handle_data(self, data):
        if self.style and external_css(data):
            raise ValueError("离线备用稿含外部样式资源")


def offline_files(comparison):
    files = []
    for n, route in enumerate(comparison.routes, 1):
        text = route.offline.read_text(encoding="utf-8")
        raw_text = unescape(re.sub(r"<[^>]*>", "", text))
        title = route.trip["trip_name"].split("（")[0].strip()
        if (title not in raw_text or any(d not in raw_text for d in route.days)
                or "</html>" not in text.lower()):
            raise ValueError("离线备用稿与路线标题或日期不符")
        OfflineDocument().feed(text)
        label = re.sub(r'[\\/:*?"<>|\s]+', "-", route.label)[:72].strip(".-") or "方案"
        if route.prep is not None:
            design = trip_design(route.path,route.trip)
            if text != render_offline(route.trip,design):
                raise ValueError("离线路书已过期，请按当前行程重新生成")
            backup = route.prep_backup.read_text(encoding="utf-8")
            if backup != pages.render_preparation(route.trip,route.prep,design)[1]:
                raise ValueError("离线准备页已过期，请重新生成")
            OfflineDocument().feed(backup)
            files.append((f"{n:02d}-{label}-路书.html", text.encode("utf-8")))
            files.append((f"{n:02d}-{label}-行前准备.html", backup.encode("utf-8")))
        else:
            files.append((f"{n:02d}-{label}.html", text.encode("utf-8")))
    return files


def install_outputs(output, comparison, page, archive=None):
    if output.is_symlink() or (output.exists() and
            (not output.is_file() or comparison.marker not in output.read_text(encoding="utf-8"))):
        raise ValueError("目标首页属于其他项目，保留原文件")
    previous_page = output.read_bytes() if output.exists() else None
    previous_pack = None
    if archive:
        if archive.is_symlink():
            raise ValueError("离线包目标不能是符号链接")
        previous_pack = archive.read_bytes() if archive.exists() else None
        if previous_pack is not None:
            with ZipFile(archive) as old_pack:
                if old_pack.comment != comparison.stamp.encode():
                    raise ValueError("离线包属于其他项目，保留原文件")
        files = offline_files(comparison)
    for item in (output, archive):
        if item:
            item.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".compare-", dir=output.parent) as tmp:
        draft = Path(tmp) / output.name
        draft.write_text(page, encoding="utf-8")
        if not archive:
            if (output.read_bytes() if output.exists() else None) != previous_page:
                raise ValueError("首页生成中已有变化，请重试")
            draft.replace(output)
            return
        with TemporaryDirectory(prefix=".offline-", dir=archive.parent) as pack_tmp:
            draft_pack = Path(pack_tmp) / archive.name
            with ZipFile(draft_pack, "w", ZIP_DEFLATED) as z:
                z.comment = comparison.stamp.encode()
                for name, content in files:
                    z.writestr(name, content)
            with ZipFile(draft_pack) as z:
                if z.testzip() is not None or z.namelist() != [name for name, _ in files]:
                    raise ValueError("离线包校验未通过")
            if ((archive.read_bytes() if archive.exists() else None) != previous_pack or
                    (output.read_bytes() if output.exists() else None) != previous_page):
                raise ValueError("交付文件生成中已有变化，请重试")
            draft.replace(output)
            try:
                draft_pack.replace(archive)
            except OSError:
                if previous_page is None:
                    output.unlink()
                else:
                    draft.write_bytes(previous_page)
                    draft.replace(output)
                raise


def sync_comparison(folder, origin, cfg, comparison, slug, page, *, dry_run=False, expected_base=None, before_commit=None):
    """Update just the bound comparison page in an isolated Git index."""
    if not SLUG.fullmatch(slug):
        raise ValueError("对照页目录使用 YYYYMMDD-拼音")
    pages.check_text(page)
    def git(*args, data=None):
        return pages.command(["git", "-c", "http.version=HTTP/1.1", "-c", "credential.helper=",
                              "-c", "credential.helper=!gh auth git-credential", *args], folder, data)
    ref = "refs/heads/" + cfg["branch"]
    git("init", "-q")
    git("fetch", "-q", "--no-tags", "--depth=1", origin, ref)
    base = git("rev-parse", "FETCH_HEAD").decode().strip()
    if expected_base and base != expected_base:
        raise pages.PublicationError("远端在预览后已有更新，请重新核对")
    git("read-tree", base)
    paths = {}
    for rec in git("ls-tree", "-rz", base).decode().strip("\0").split("\0"):
        if rec:
            meta, path = rec.split("\t", 1)
            paths[path] = meta.split()
    def read(path):
        if path not in paths or paths[path][:2] != ["100644", "blob"]:
            raise pages.PublicationError("Pages 目录不存在或成品不是普通文件")
        return git("cat-file", "blob", paths[path][2]).decode()
    files = {}
    for route in comparison.routes:
        if not pages.eligible(route.path, route.trip):
            raise pages.PublicationError("示例、草案或私密路线不能发布")
        name = f"{route.slug}/index.html"
        body = read(name)
        public_trip = pages.embedded(body)
        if not pages.eligible(route.path, public_trip):
            raise pages.PublicationError("线上子路线不是正式攻略")
        compare_identity(pages.redact(route.trip), public_trip)
        if route.prep is not None:
            live, backup = (f"{route.slug}/{filename}" for filename in ("prepare.html","prepare_offline.html"))
            files[live], files[backup] = read(live),read(backup)
            check_paired_source(public_trip, route.prep, body, files[live], files[backup])
        files[name] = body
    name = f"{slug}/index.html"
    if slug in paths or any(p.startswith(f"{slug}/") for p in paths):
        old = read(name)
        if comparison.marker not in old:
            raise pages.PublicationError("目录已有其他内容，保留原站点")
    else:
        old = ""
    files[name] = page
    if before_commit and not dry_run:
        before_commit()
    if dry_run or old == page:
        return base, files, old != page
    blob = git("hash-object", "-w", "--stdin", data=page.encode()).decode().strip()
    git("update-index", "--add", "--cacheinfo", "100644", blob, name)
    tree = git("write-tree").decode().strip()
    account = pages.api("user")
    login = account["login"]
    email = f"{int(account['id'])}+{login}@users.noreply.github.com"
    new = git("-c", "user.name=" + login, "-c", "user.email=" + email, "commit-tree", tree,
              "-p", base, "-m", "Update travel route comparison " + slug).decode().strip()
    try:
        git("push", "-q", origin, new + ":" + ref)
    except pages.PublicationError:
        if not git("ls-remote", origin, ref).startswith((new + "\t").encode()):
            raise pages.PublicationError("推送未确认，请检查远端并发改动") from None
    return new, files, True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("-o", "--output", type=Path, required=True, help="本地对照首页")
    parser.add_argument("--offline-zip", type=Path, help="单独保存各路线的离线 HTML")
    parser.add_argument("--pages-path", help="已获授权的对照页 Pages 目录名")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--local-only", action="store_true", help="只生成本地文件，默认行为")
    mode.add_argument("--dry-run", action="store_true", help="核对线上路线和目录范围，不写远端")
    mode.add_argument("--publish", action="store_true", help="按本机发布配置更新线上对照页")
    args = parser.parse_args()
    try:
        output, archive = args.output, args.offline_zip
        if output.suffix != ".html" or (archive and archive.suffix != ".zip"):
            raise ValueError("首页后缀须为 .html，离线包须为 .zip")
        hosted = args.dry_run or args.publish
        if hosted != bool(args.pages_path) or (hosted and not SLUG.fullmatch(args.pages_path)):
            raise ValueError("线上预览和发布需同时指定 --pages-path YYYYMMDD-拼音")
        comparison = load_manifest(args.manifest, output, hosted=hosted, hub_slug=args.pages_path,
                                   include_offline=bool(archive))
        page = render(comparison)
        if hosted:
            cfg = pages.settings()
            if not cfg:
                raise pages.PublicationError("本机未开启 Pages 同步")
            pages.target(cfg)
            origin = "https://github.com/" + cfg["repository"] + ".git"
            with TemporaryDirectory(prefix="guide-comparison-") as folder:
                sha, files, changed = sync_comparison(
                    folder, origin, cfg, comparison, args.pages_path, page, dry_run=args.dry_run,
                    before_commit=lambda: install_outputs(output, comparison, page, archive))
                if args.dry_run:
                    if archive:
                        offline_files(comparison)
                    print("预览，未替换本地文件或上传", args.pages_path + "/index.html" if changed else "远端已一致")
                    return
            try:
                pages.verify(cfg, sha, files)
            except pages.PublicationError:
                print(f"提交 {sha[:12]} 已在远端，Pages 内容尚未核实", file=sys.stderr)
                raise
            if not pages.private_source(cfg):
                print(cfg["site"] + args.pages_path + "/")
            if cfg.get("cloudflare"):
                pages.sync_mirror(cfg, sha, required=files)
                print("对照页" if pages.private_source(cfg) else "备用对照页", pages.mirror.site(cfg["cloudflare"]) + args.pages_path + "/")
        else:
            install_outputs(output, comparison, page, archive)
        print(output)
        if archive:
            print(archive)
    except (ValueError, TypeError, KeyError, OSError, AttributeError, BadZipFile, pages.PublicationError) as exc:
        if type(exc) is ValueError or isinstance(exc, pages.PublicationError):
            parser.exit(2, str(exc) + "\n")
        parser.exit(2, "请核对对照清单、成品路径及字段\n")


if __name__ == "__main__":
    main()
