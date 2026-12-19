#!/usr/bin/env python3
"""将 tripData JSON 注入 template.html，输出可部署的单文件 HTML。

用法：
  python scripts/render_html.py assets/template.html trip.json -o out.html
  python scripts/render_html.py assets/template.html trip.json --auto-dir ~/.travel-planner/travel-plans
"""
from __future__ import annotations

import argparse
import html as html_module
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

from check_plan import guard, public_only, page_data
from render_checklist import digest, render_checklist, trip_key, all_days, variant_suffix
from trip_bundle import asset, js_data, schema
from render_guides import comparison_link, day_context, guide_slots, slot_html
from render_offline import flat_body
from hiking import hike_html
from food_guide import food_html

from style_guide import ASSETS, LINK, style_guide, trip_design
from trip_slug import trip_paths


def inject_trip_data(html: str, trip: dict, design: Path | None = None, *, prep=None, prepare_name="prepare.html") -> str:
    public_only(trip)
    start_marker = "// TRIP_DATA_START"
    end_marker = "// TRIP_DATA_END"
    start = html.find(start_marker)
    end = html.find(end_marker)
    if start < 0 or end < 0 or end <= start:
        raise ValueError("template 中缺少 TRIP_DATA_START/TRIP_DATA_END 标记")

    # JSON 位于 <script> 中，必须转义可提前结束 script 的字符。
    trip_json = json.dumps(page_data(trip), ensure_ascii=False, indent=2)
    trip_json = (
        trip_json.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )
    assignment = f"{start_marker}\n    window.tripData = {trip_json};\n    "
    html = html[:start] + "{{TRIP_DATA}}" + html[end:]

    hotel = trip.get("hotel") or {}
    def text(value: object) -> str:
        return html_module.escape("" if value is None else str(value), quote=True)

    def safe_url(value: object) -> str:
        raw = "" if value is None else str(value).strip()
        try:
            parsed = urlparse(raw)
        except ValueError:
            return "#"
        return text(raw) if parsed.scheme in {"http", "https"} and parsed.netloc else "#"

    repl = {
        "{{TRIP_KEY}}": trip_key(trip),
        "{{BUDGET_KEY}}": digest([trip.get("days"), trip.get("budget_summary")]),
        "{{TRIP_NAME}}": trip.get("trip_name", ""),
        "{{DATE_RANGE}}": trip.get("date_range", ""),
        "{{N_DAYS}}": trip.get("n_days", ""),
        "{{CITY}}": trip.get("city", ""),
        "{{SUMMARY}}": trip.get("summary", ""),
        "{{HOTEL_NAME}}": hotel.get("name", ""),
        "{{HOTEL_ADDRESS}}": hotel.get("address", ""),
        "{{HOTEL_WHY}}": hotel.get("why", ""),
        "{{HOTEL_AMAP_URI}}": safe_url(hotel.get("amap_uri", "#")),
    }
    checklist = render_checklist(trip)
    components = food_html(trip, checklist)
    food_script = (ASSETS / "food.js").read_text(encoding="utf-8") if components != checklist else ""
    html = html.replace("/* FOOD_MODULE */", food_script)
    weather = ""
    if not trip.get("weather_endpoint") and "/* WEATHER_WEB */" in html:
        # Only inline the pure helpers. Never include the Node transports or credentials.
        source = Path(__file__).with_name("weather.cjs").read_text(encoding="utf-8")
        _, shared, _ = re.split(r"^// WEATHER_SHARED_(?:START|END)$", source, flags=re.M)
        if re.search(r"\b(?:require|process|qauth|privateRead|module|fs)\b|</script", shared, re.I):
            raise ValueError("天气模块包含非浏览器代码")
        weather = (ASSETS / "weather-web.js").read_text(encoding="utf-8").replace("/* WEATHER_SHARED */", shared)
    html = html.replace("/* WEATHER_WEB */", weather)
    for marker, filename in (("WEATHER_UI", "weather-ui.js"), ("WEATHER_STYLE", "weather.css"),
                          ("MAP_MODULE", "map.js"), ("MAP_STYLE", "map.css"),
                          ("AMAP_APP", "amap-app.js"), ("PROGRESS_MODULE", "progress.js"), ("READING_MODULE", "reading.js"), ("READING_STYLE", "reading.css")):
        token = f"/* {marker} */"
        if token in html:
            html = html.replace(token, (ASSETS / filename).read_text(encoding="utf-8"))
    days = trip.get("days") or []
    if prep is not None:
        head = "<style>"+asset("companion.css")+asset("ledger.css")+"</style>"
        html = html.replace("</head>", head+"</head>", 1)
        tools = asset("ledger.html").replace('id="book-prep"', 'id="book-prep" data-local="'+text(prepare_name)+'"')
        components = tools+components+'<template id="road-static">'+flat_body(trip)+'</template>'
        html = html.replace("/* BOOK_SHARED */", "{{BOOK_SHARED}}")
        html = html.replace("/* BOOK_LEDGER */", asset("ledger.js"))
    for day in all_days(trip):
        i = day["day"]
        suffix = variant_suffix(day)
        context = day_context(day)
        if context:
            components += f'<template id="context-{i}{suffix}">{context}</template>'
        for poi in day.get("pois", []):
            if poi.get("hike") or poi.get("ride"):
                slot = f'd{i}-p{int(poi["idx"])}'
                components += f'<template id="hike-{slot}{suffix}">{hike_html(poi, online=True)}</template>'
        for idx, items in guide_slots(day).items():
            if items:
                slot = str(i) if idx is None else f"d{i}-p{int(idx)}"
                components += f'<template id="guide-{slot}{suffix}">{slot_html(items, interactive=True)}</template>'
    if trip.get("food_readings") or any(p.get("reading") for d in all_days(trip) for p in d.get("pois", [])):
        components += (ASSETS / "reading.html").read_text(encoding="utf-8")
    fragments = {
        "{{BOOK_SHARED}}": ("window.travelSchema="+js_data(schema(prep))+";\n"+asset("companion.js")) if prep else "",
        "<!-- TRIP_COMPONENTS -->": components,
        "<!-- COMPARISON_BACK -->": comparison_link(trip),
        "<!-- NO_SCRIPT_GUIDE -->": flat_body(trip) if days and "<!-- NO_SCRIPT_GUIDE -->" in html else "",
    }
    # Make one pass over the template. Data containing marker text stays literal.
    html = re.sub(r"\{\{[A-Z_]+\}\}|<!-- (?:TRIP_COMPONENTS|COMPARISON_BACK|NO_SCRIPT_GUIDE) -->", lambda m: (
        fragments[m[0]] if m[0] in fragments else
        assignment if m[0] == "{{TRIP_DATA}}" else
        repl[m[0]] if m[0] == "{{HOTEL_AMAP_URI}}" else
        text(repl[m[0]]) if m[0] in repl else m[0]
    ), html)

    title = trip.get("trip_name", "行程")
    dr = trip.get("date_range", "")
    if dr:
        title = f"{title} · {dr}"
    html = re.sub(r"<title>[^<]*</title>", lambda _: f"<title>{text(title)}</title>", html, count=1)
    return style_guide(html, design) if LINK in html else html


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("template", type=Path)
    ap.add_argument("trip_json", type=Path)
    ap.add_argument("-o", "--output", type=Path, help="输出 HTML 路径")
    ap.add_argument(
        "--auto-dir",
        type=Path,
        help="按 {城市拼音}-{出发日} 写入该目录下的 .html（及 --sync-json 时的 .json）",
    )
    ap.add_argument(
        "--sync-json",
        action="store_true",
        help="与 --auto-dir 联用：将 JSON 同步为同名 {slug}.json",
    )
    ap.add_argument("--design", type=Path, help="默认读取行程同名的 .design.json，未配置时使用文字封面")
    args = ap.parse_args()

    html = args.template.read_text(encoding="utf-8")
    trip = json.loads(args.trip_json.read_text(encoding="utf-8"))
    try:
        guard(args.trip_json, trip)
        design = trip_design(args.trip_json, trip, args.design)
        out = inject_trip_data(html, trip, design)
    except (ValueError, OSError) as exc:
        ap.error(str(exc))

    if args.auto_dir:
        _, html_path = trip_paths(trip, args.auto_dir)
        html_path.parent.mkdir(parents=True, exist_ok=True)
        html_path.write_text(out, encoding="utf-8")
        print(f"✅ wrote {html_path}")
        if args.sync_json:
            json_path, _ = trip_paths(trip, args.auto_dir)
            json_path.write_text(
                json.dumps(trip, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            print(f"✅ wrote {json_path}")
        return 0

    if not args.output:
        ap.error("请指定 -o/--output 或 --auto-dir")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(out, encoding="utf-8")
    print(f"✅ wrote {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
