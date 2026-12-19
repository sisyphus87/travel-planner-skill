"""A city food index shared by the three guide renderers. No network or budget changes."""
from __future__ import annotations

from html import escape
import re
from urllib.parse import quote

if __package__:
    from .render_guides import check_reading, plain, reading_text
else:
    from render_guides import check_reading, plain, reading_text

SLOTS = {"breakfast": "早餐", "lunch": "午餐", "dinner": "晚餐"}
NON_STORES = {"自理", "酒店早餐", "酒店含早", "打包", "自带干粮", "景区内解决"}
FLAVOR = {"city", "dish", "category", "intro", "tip"}
FIELDS = FLAVOR | {"why", "name", "area", "specialty", "per_person", "hours", "queue"}


def _coords(item):
    x, y = item.get("lng", item.get("lon")), item.get("lat")
    if "location" in item and isinstance(item["location"], (list, tuple)) and len(item["location"]) == 2:
        x, y = item["location"]
    if type(x) in (float, int) and type(y) in (float, int) and 73 <= x <= 136 and 3 <= y <= 54:
        return x, y
    return None


def food_index(trip):
    """Match full branch names within a city. Meal assignments always come from days."""
    groups, stores = {}, {}

    def flavor(item):
        city = item["city"]
        group = groups.setdefault(city, {"dishes": {}, "readings": [], "stores": []})
        card = group["dishes"].setdefault(item["dish"], dict(dish=item["dish"], category=item["category"], stores=[]))
        for k in ("category", "intro", "tip"):
            if k in item and card.setdefault(k, item[k]) != item[k]:
                raise ValueError(f"{city}「{item['dish']}」的 {k} 不一致，请合并同一风味")
        return card

    def add_store(item):
        flavor(item)["stores"].append(item)
        groups[item["city"]]["stores"].append(item)
        stores[item["city"], item["name"]] = item
        return item

    days = trip.get("days") or []
    entries = trip.get("food_guide", [])
    if not isinstance(entries, list):
        raise ValueError("food_guide 应为数组")
    for i, entry in enumerate(entries):
        field = f"food_guide[{i}]"
        if not isinstance(entry, dict) or set(entry) - FIELDS - {"days", "lng", "lat"}:
            raise ValueError(f"{field} 仅接受公开美食字段")
        if not {"city", "category", "dish"} <= entry.keys():
            raise ValueError(f"{field} 需要城市、类别、菜品")
        item = {k: plain(entry[k], f"{field}.{k}") for k in FIELDS & entry.keys()}
        city = item["city"]
        if "name" not in item:
            if set(entry) - FLAVOR:
                raise ValueError(f"{field} 无店风味只填城市、类别、菜品、介绍和吃法")
            flavor(item)
            continue
        if item["name"] in NON_STORES:
            raise ValueError(f"{field} 请填写具体分店名，未选店时只写风味")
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
        add_store(dict(item, coords=coords, slots=[]))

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
                if place.get("area_only") or name in NON_STORES:
                    continue
                key = (city, name)
                # A curated collection is independent. A matching meal can supply a
                # missing point, but never add a restaurant or change the ordering.
                item = stores.get(key)
                if item is None:
                    if entries:
                        continue
                    item = add_store(dict(city=city, name=name, dish=name, slots=[],
                                          category="早餐" if slot == "breakfast" else "正餐", coords=None))
                if coords and item["coords"] and any(abs(a-b) > 1e-5 for a,b in zip(coords,item["coords"])):
                    raise ValueError(f"D{day['day']} 同城同名餐厅坐标冲突，请核对分店")
                item["coords"] = coords or item["coords"]
                if role == "main" and not day.get("variants"):
                    item["slots"].append(f"D{day['day']} {label}")
                if day.get("variants"):
                    continue
                price = place.get("price")
                if isinstance(price, dict) and price.get("unit") == "per_person" and price.get("currency", "CNY") == "CNY":
                    low, high = price.get("min"), price.get("max", price.get("min"))
                    if all(type(v) in (int, float) for v in (low, high)) and 0 <= low <= high:
                        item.setdefault("per_person", f"¥{low:g}" + (f"–{high:g}" if high != low else ""))

    readings = trip.get("food_readings", [])
    if not isinstance(readings, list):
        raise ValueError("food_readings 应为数组")
    seen = set()
    for i, entry in enumerate(readings):
        if not isinstance(entry, dict) or set(entry) != {"city", "reading"}:
            raise ValueError("城市美食选读只接受 city 和 reading")
        city = plain(entry["city"], "food_readings.city")
        r = entry["reading"]
        check_reading(r)
        if city not in groups or (city, r["note_id"]) in seen:
            raise ValueError("请核对美食选读的城市和重复原帖")
        seen.add((city, r["note_id"]))
        groups[city]["readings"].append((i, r))
    return groups


def destination(item):
    if not item.get("name") or not item.get("coords"):
        return None
    x, y = item["coords"]
    target = f"{x},{y}," + quote(item["name"], safe="")
    return "导航", f"https://uri.amap.com/navigation?to={target}&mode=walk&coordinate=gaode&callnative=1"


def detail_parts(item):
    parts = [item.get("area"), item.get("why")]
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
        for _, r in group["readings"]:
            lines.append(f'- 小红书选读《{text(r["title"])}》 · {r["date"]} · {text(r["reason"])}')
        for card in group["dishes"].values():
            lines.append(f'\n#### {text(card["dish"])} · {text(card["category"])}')
            for key in ("intro", "tip"):
                if card.get(key):
                    lines.append("- " + text(card[key]))
            for item in card["stores"]:
                values = [item["name"], *item["slots"], *detail_parts(item)]
                desc = " · ".join(text(x) for x in dict.fromkeys(values) if x)
                nav = destination(item)
                lines.append(f"- {desc}" + (f" [{nav[0]}]({nav[1]})" if nav else ""))
    return ["", "## 本地美食", *lines] if lines else []


ICONS = {
 'fruit':'<path d="M15 11C4 4 1 20 10 28c2 2 4-1 6-1s4 3 6 1c9-8 6-24-7-17zM16 11Q16 4 11 3M17 8Q18 2 25 3Q24 9 17 8M10 15q-2 2-1 5"/>',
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


def _store(item, interactive):
    name = escape(item["name"])
    tags = "".join(f'<span class="when">{s}</span>' for s in item["slots"])
    info = "".join(f'<span>{escape(part)}</span>' for part in detail_parts(item))
    link = ""
    if interactive and (nav := destination(item)):
        link = (f'<a class="fd-link" href="{escape(nav[1])}" target="_blank" rel="noopener noreferrer" '
                f'aria-label="高德导航 {name}">{ARROW}导航</a>')
    return (f'<li class="fd-store"><div><div class="fd-title"><strong class="fd-name">{name}</strong>{tags}</div>'
            f'<div class="fd-zone">{info}</div></div>{link}</li>')


def _row(card, interactive):
    label = card["dish"]
    art = next((k for key, k in (("火锅", "pot"), ("茶", "tea"), ("面", "noodle"), ("串", "sticks"),
                                ("菜", "plate")) if key in label), "bowl")
    if card["category"] in {"鲜果", "水果", "时令水果"}:
        art = "fruit"
    body = "".join(f'<p class="fd-{k}">{escape(card[k])}</p>' for k in ("intro", "tip") if k in card)
    stores = "".join(_store(item, interactive) for item in card["stores"])
    if stores:
        body += f'<ul class="fd-stores">{stores}</ul>'
    kind = escape(card["category"])
    return (f'<li class="fd-row" data-kind="{kind}"><div class="fd-title"><span class="fd-ill">{icon(art)}</span>'
            f'<b>{escape(label)}</b><span class="fd-tag">{kind}</span></div>{body}</li>')


def _city(city, group, interactive):
    rows = "".join(_row(card, interactive) for card in group["dishes"].values())
    links = "".join(
        f'<a href="xhsdiscover://item/{r["note_id"]}" data-food-note="{i}" aria-haspopup="dialog" target="_blank" rel="noopener noreferrer" '
        f'title="{escape(r["title"])}">{escape(r["label"])} ↗</a>' if interactive else reading_text(r)
        for i, r in group["readings"])
    if links and interactive:
        links = f'<div class="fd-notes"><strong>小红书选读</strong>{links}</div>'
    return (f'<section class="fd-city" data-city="{escape(city)}"><h3>{escape(city)}吃什么</h3>'
            f'{links}<ul class="fd-list">{rows}</ul></section>')


def food_html(trip, checklist=None):
    groups = food_index(trip)
    if not groups:
        return checklist or ""
    sections = "".join(_city(city, group, checklist is not None) for city, group in groups.items())
    if checklist is None:
        return f'<section class="sec fd-offline"><h2>本地美食</h2>{sections}</section>'
    cities = "".join(f'<option value="{escape(c)}">{escape(c)}</option>' for c in groups)
    city_select = (f'<select id="fd-city" aria-label="美食城市">{cities}</select>'
                   if len(groups) > 1 else "")
    return f"""<div id="guide-tools">{checklist}
<button type="button" id="food-trigger" aria-expanded="false" aria-controls="food-panel">
{icon('noodle')}<strong>本地美食</strong><span class="fd-v" aria-hidden="true">⌄</span></button>
<section id="food-panel" aria-label="本地美食" hidden>
 <div class="fd-h"><h2 id="fd-heading">本地美食</h2><span id="fd-count" role="status"></span>
 {city_select}<select id="fd-kind" aria-label="美食类别" hidden></select></div>
 {sections}
 <div class="fd-end"><button type="button" id="fd-close">收起美食 ↑</button></div>
</section></div>"""
