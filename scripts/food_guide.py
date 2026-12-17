"""A city food index shared by the three guide renderers. No network or budget changes."""
from __future__ import annotations

from html import escape
import re
from urllib.parse import quote, urlencode

SLOTS = {"breakfast": "早餐", "lunch": "午餐", "dinner": "晚餐"}
FIELDS = {"city", "dish", "category", "name", "area", "specialty", "per_person", "hours", "queue"}


def _coords(item):
    x, y = item.get("lng", item.get("lon")), item.get("lat")
    if "location" in item and isinstance(item["location"], (list, tuple)) and len(item["location"]) == 2:
        x, y = item["location"]
    if type(x) in (float, int) and type(y) in (float, int) and 73 <= x <= 136 and 3 <= y <= 54:
        return x, y
    return None


def food_index(trip):
    """Match full branch names within a city. Meal assignments always come from days."""
    stores, searches = {}, {}
    days = trip.get("days") or []
    entries = trip.get("food_guide", [])
    if not isinstance(entries, list):
        raise ValueError("food_guide 应为数组")
    for i, entry in enumerate(entries):
        field = f"food_guide[{i}]"
        if not isinstance(entry, dict) or set(entry) - FIELDS - {"days", "lng", "lat"}:
            raise ValueError(f"{field} 仅接受公开美食字段")
        if not {"city", "category", "dish"} <= entry.keys() or any(
                not isinstance(entry[k], str) or not entry[k].strip() for k in FIELDS & entry.keys()):
            raise ValueError(f"{field} 需要城市、类别、菜品及非空文字")
        item = {k: entry[k].strip() for k in FIELDS & entry.keys()}
        city, dish = item["city"], item["dish"]
        if "name" not in item:
            if set(entry) - {"city", "category", "dish"}:
                raise ValueError(f"{field} 按菜找店只填 city、category 和 dish")
            searches.setdefault((city, dish), item)
            continue
        route = entry.get("days", [])
        if (not isinstance(route, list) or any(type(n) is not int or not 1 <= n <= len(days) for n in route)
                or len(route) != len(set(route))):
            raise ValueError(f"{field}.days 需要不重复的有效行程日序")
        coords = _coords(entry)
        if ("lng" in entry or "lat" in entry) and not coords:
            raise ValueError(f"{field} 的高德经纬度无效或不完整")
        key = (city, item["name"])
        if key in stores:
            raise ValueError(f"{field} 同城同分店请合并，分店名须完整")
        stores[key] = dict(item, coords=coords, days=set(route), slots=[])

    for day in days:
        if not isinstance(day, dict) or type(day.get("day")) is not int:
            continue
        if "city" in day and (not isinstance(day["city"], str) or not day["city"].strip()):
            raise ValueError(f"D{day['day']} 的 city 需要填写城市名称")
        meals = day.get("meals")
        if not isinstance(meals, dict):
            continue
        for slot, label in SLOTS.items():
            meal = meals.get(slot)
            if not isinstance(meal, dict):
                continue
            for role, place in (("main", meal.get("main")), ("alt", meal.get("alt") or meal.get("alt1"))):
                if not isinstance(place, dict) or not isinstance(place.get("name"), str) or not place["name"].strip():
                    continue
                city = str(place.get("city") or day.get("city") or trip.get("city") or "").strip()
                name, coords = place["name"].strip(), _coords(place)
                if not coords and name in {"自理", "酒店早餐", "酒店含早", "打包", "自带干粮", "景区内解决"}:
                    continue
                key = (city, name)
                item = stores.setdefault(key, dict(city=city, name=name, dish=name, slots=[], days=set(),
                                                   category="早餐" if slot == "breakfast" else "正餐", coords=None))
                if coords and item["coords"] and any(abs(a-b) > 1e-5 for a,b in zip(coords,item["coords"])):
                    raise ValueError(f"D{day['day']} 同城同名餐厅坐标冲突，请核对分店")
                item["coords"] = coords or item["coords"]
                # An explicitly curated alternative may be a detour. Only tag verified days.
                if role == "main" or not entries:
                    item["days"].add(day["day"])
                if role == "main":
                    item["slots"].append(f"D{day['day']} {label}")
                price = place.get("price")
                if isinstance(price, dict) and price.get("unit") == "per_person" and price.get("currency", "CNY") == "CNY":
                    low, high = price.get("min"), price.get("max", price.get("min"))
                    if all(type(v) in (int, float) for v in (low, high)) and 0 <= low <= high:
                        item.setdefault("per_person", f"¥{low:g}" + (f"–{high:g}" if high != low else ""))

    groups = {}
    for (city, _), row in stores.items():
        groups.setdefault(city, {"stores": [], "searches": []})["stores"].append(row)
    for (city, _), row in searches.items():
        groups.setdefault(city, {"stores": [], "searches": []})["searches"].append(row)
    return groups


def destination(item):
    if item.get("coords"):
        x, y = item["coords"]
        target = f"{x},{y}," + quote(item["name"], safe="")
        return "导航", f"https://uri.amap.com/navigation?to={target}&mode=walk&coordinate=gaode&callnative=1"
    params = dict(keyword=item.get("name") or item["dish"], city=item["city"], callnative=1)
    return "搜店", "https://uri.amap.com/search?" + urlencode(params, quote_via=quote)


def detail_parts(item):
    parts = [item.get("area")]
    for field, label in (("per_person", "人均 "), ("specialty", "招牌 "), ("hours", "营业 "), ("queue", "排队 ")):
        if item.get(field):
            parts.append(label + item[field])
    return [p for p in parts if p]


def food_markdown(trip):
    def text(value):
        return re.sub(r"([\\*_`\[\]|])", r"\\\1", escape(" ".join(value.split()), quote=False))

    lines = []
    for city, group in food_index(trip).items():
        lines.extend(["", f"### {text(city)}吃什么"])
        for item in group["stores"]:
            action, url = destination(item)
            values = [item["dish"], item["name"], *item["slots"], *detail_parts(item)]
            desc = " · ".join(text(x) for x in dict.fromkeys(values) if x)
            lines.append(f"- {desc} [{action}]({url})")
        if group["searches"]:
            links = [f'[{text(x["dish"])}]({destination(x)[1]})' for x in group["searches"]]
            lines.append("- 按当地味道找店 · " + " / ".join(links))
    return ["", "## 本地美食", *lines] if lines else []


ICONS = {
 'pot':'<path d="M4 15h24l-3 10H7zM10 25v3m12-3v3M2 17h3m22 0h3M6 12h20M12 9c3-3-3-3 0-6m7 6c3-3-3-3 0-6"/><path stroke="#bc6744" d="M15 15c7 4-6 6 1 10"/>',
 'tea':'<path d="M5 14h22l-5 10H10zM7 11q9-6 18 0zM14 8V5h4v3M3 25q13 6 26 0M12 17q4 6 8 0"/>',
 'noodle':'<path d="M3 16h26q-3 11-13 11T3 16M10 28h12M8 16V8q2-3 4 0v8m0-7q2-3 4 0v7m0-7q2-3 4 0v7M5 7l23-5M5 9l24-4"/>',
 'sticks':'<path d="M5 28 20 2m-9 28L26 4M18 30 30 9"/><g transform="rotate(30 16 16)" fill="#f4cb9d"><rect x="7" y="7" width="5" height="8" rx="1"/><circle cx="9.5" cy="19" r="2.4"/><rect x="14" y="7" width="5" height="12" rx="2"/><circle cx="23" cy="11" r="2.5"/><circle cx="23" cy="17" r="2.5"/></g>',
 'plate':'<path d="M2 18h28l-8 7H10zM6 16q-1-5 4-4 1-6 7-2 4-5 6 1 6 0 4 5m-15 0q2-5 6-2m1 2q3-4 5-1M9 7l1-3m6 1V2m6 4 1-3"/>',
 'bowl':'<path d="M3 14h26q-2 11-13 11T3 14M11 27h10M6 13q0-5 4-5 3-7 9-2 4-2 6 3 4 0 2 5M12 10l1-1m4 1 1 1m3-3 1 1"/>'
}


def icon(k):
    return '<svg aria-hidden="true" class="dish '+k+'" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linejoin="round" stroke-linecap="round">'+ICONS[k]+'</svg>'


ARROW = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" aria-hidden="true"><path d="M20 4 4 11l7 2 2 7z"/></svg>'


def _row(item, interactive):
    label = item["dish"]
    art = next((k for key, k in (("火锅", "pot"), ("茶", "tea"), ("面", "noodle"), ("串", "sticks"),
                                ("菜", "plate")) if key in label), "bowl")
    name = escape(item["name"])
    line = f'<div class="fd-name">{name}</div>' if label != item["name"] else ""
    tags = "".join(f'<span class="when">{s}</span>' for s in item["slots"])
    route = " ".join(map(str, sorted(item["days"])))
    info = "".join(f'<span>{escape(part)}</span>' for part in detail_parts(item))
    arrow = ARROW if item["coords"] else ""
    link = ""
    if interactive:
        action, url = destination(item)
        link = f""" <a class="fd-link{'' if arrow else ' fd-find'}" href="{escape(url)}" target="_blank" rel="noopener noreferrer"
 aria-label="高德{action} {name}">{arrow}{action}</a>"""
    return f"""<li class="fd-row" data-kind="{escape(item['category'])}" data-days="{route}">
 <span class="fd-ill">{icon(art)}</span>
 <div class="fd-txt"><div class="fd-title"><b>{escape(label)}</b>{tags}</div>{line}
 <div class="fd-zone">{info}</div></div>
 {link}</li>"""


def _city(city, group, interactive):
    rows = "".join(_row(x, interactive) for x in group["stores"])
    if interactive:
        extra = "".join(f'<a data-kind="{escape(x["category"])}" href="{escape(destination(x)[1])}" '
                        f'target="_blank" rel="noopener noreferrer">{escape(x["dish"])}</a>' for x in group["searches"])
        more = (f'<div class="fd-extra"><strong>按口味找店</strong>'
                f'<nav aria-label="高德搜索当地美食">{extra}</nav></div>') if extra else ""
    else:
        flavors = " · ".join(escape(x["dish"]) for x in group["searches"])
        more = f'<p class="fd-extra">当地风味 · {flavors}</p>' if flavors else ""
    return (f'<section class="fd-city" data-city="{escape(city)}"><h3>{escape(city)}吃什么</h3>'
            f'<ul class="fd-list">{rows}</ul>{more}</section>')


def food_html(trip, checklist=None):
    groups = food_index(trip)
    if not groups:
        return checklist or ""
    sections = "".join(_city(city, group, checklist is not None) for city, group in groups.items())
    if checklist is None:
        return f'<section class="sec fd-offline"><h2>本地美食</h2>{sections}</section>'
    types = dict.fromkeys(x["category"] for group in groups.values() for rows in group.values() for x in rows)
    options = "".join(f'<option>{escape(k)}</option>' for k in types)
    # Keep a day with no local coverage empty instead of defaulting to an unrelated city.
    choices = dict.fromkeys(groups)
    for d in trip.get("days", []):
        if d.get("city"):
            choices[d["city"].strip()] = None
    cities = "".join(f'<option value="{escape(c)}">{escape(c)}</option>' for c in choices)
    city_select = (f'<select id="fd-city" aria-label="美食城市">{cities}</select>'
                   if len(choices) > 1 else "")
    total = sum(len(g["stores"]) for g in groups.values())
    badge = f'<span class="fd-number">{total} 家</span>' if total else ""
    route_hidden = "" if any(s["days"] for g in groups.values() for s in g["stores"]) else " hidden"
    footer = "导航到分店 · 搜店看候选" if total else "点菜名在高德搜店，出发前核对营业时间"
    return f"""<div id="guide-tools">{checklist}
<button type="button" id="food-trigger" aria-expanded="false" aria-controls="food-panel">
{icon('noodle')}<strong>本地美食</strong>{badge}<span class="fd-v" aria-hidden="true">⌄</span></button>
<section id="food-panel" aria-label="本地美食" hidden>
 <div class="fd-h"><h2 id="fd-heading">本地美食</h2>{city_select}<span id="fd-count" role="status"></span></div>
 <div class="fd-tools">
 <div class="fd-areas" role="group" aria-label="范围"><button type="button" id="fd-all" aria-pressed="true">全城</button>
 <button type="button" id="fd-day" aria-pressed="false"{route_hidden}>当天沿线</button></div>
 <select id="fd-kind" aria-label="美食类别"><option value="">全部类别</option>{options}</select>
 </div>{sections}
 <p id="fd-empty" hidden>没有符合条件的门店。<button type="button" id="fd-reset">看全城美食</button></p>
 <div class="fd-end"><span>{footer}</span><button type="button" id="fd-close">收起美食 ↑</button></div>
</section></div>"""
