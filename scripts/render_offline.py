"""Render an independent script-free itinerary directly from trip data."""
from __future__ import annotations

from html import escape
from string import Template
from urllib.parse import quote
import re

from check_plan import public_only
from render_guides import guide_html
from food_guide import food_html
from render_markdown import _plan_b_items, _price, MODE_LABELS
from style_guide import ASSETS, style_guide
from validate import get_loc


def e(value):
    return escape(str(value)) if value is not None else ""


def nav(point, *, required=False):
    loc = get_loc(point)
    if loc is None:
        if required:
            raise ValueError("时间线节点缺导航坐标")
        return ""
    lng, lat = loc
    if not (-180 <= lng <= 180 and -90 <= lat <= 90) or (lng == lat == 0):
        raise ValueError("无效导航坐标")
    name = point.get("nav_name") or point.get("place_name") or point["name"]
    name = re.sub(r"（(?:已订|已购|入住|退房|到达|出发|换乘)[^）]*）$", "", name)
    url = f"https://uri.amap.com/navigation?to={lng},{lat},{quote(name,safe='')}&mode=car&coordinate=gaode&callnative=1"
    return f'<a class="flat-nav" href="{escape(url)}">📍导航</a>'


def render_day(trip, day):
    rows = []
    legs = day.get("transports") or []
    def connection(leg):
        mode = MODE_LABELS.get(leg.get("mode"), leg.get("mode", ""))
        detail = leg.get("description") or mode
        duration = leg.get("duration_min")
        suffix = "" if not duration or re.search(r"\d+\s*(?:分钟|分|小时|min)", detail) else f" · {e(duration)} 分钟"
        return f'<p class="flat-leg">{e(detail)}{suffix}</p>'
    rows.extend(connection(t) for t in legs if t.get("from_idx") == 0)
    for p in day["pois"]:
        parts = [f'<div class="tl"><span class="t">{e(p["time"])}</span><div class="b">',
                 f'<b>{e(p["name"])}</b> {nav(p,required=True)}']
        if p.get("duration_min"):
            parts.append(f'<span class="dur">约 {e(p["duration_min"])} 分钟</span>')
        if p.get("service_no"):
            action = "起飞" if p.get("next_mode") == "flight" else "发车"
            parts.append(f'<p>{e(p["service_no"])} · {e(p.get("depart_time") or p["time"])} {action}</p>')
        if p.get("note"):
            parts.append(f'<p>{e(p["note"])}</p>')
        if price := _price(p.get("price")):
            parts.append(f'<span class="fee">{e(price)}</span>')
        parts.extend(connection(t) for t in legs if t.get("from_idx") == p.get("idx"))
        rows.append("".join(parts) + "</div></div>")
    for key, label in (("breakfast","早餐"), ("lunch","午餐"), ("dinner","晚餐")):
        block = (day.get("meals") or {}).get(key)
        if not isinstance(block, dict):
            continue
        for place, tag in ((block.get("main"), label), (block.get("alt") or block.get("alt1"),label+"备选")):
            if not place or not place.get("name"):
                continue
            details = " · ".join(str(x) for x in (_price(place.get("price")), place.get("why")) if x)
            rows.append(f'<p class="flat-meal"><b>{tag}</b> {e(place["name"])} {nav(place)} {e(details)}</p>')
    if day.get("weather_decision"):
        rows.append(f'<p>{e(day["weather_decision"])}</p>')
    for plan in _plan_b_items(day.get("plan_b")):
        parts = "".join(f'<p>{label} · {e(plan[k])}</p>' for k,label in
                        (("alternative","替代安排"),("impact","调整影响"),("route_note","路线")) if plan.get(k))
        rows.append(f'<div class="planb"><b>Plan B · {e(plan.get("trigger"))}</b>{parts}</div>')
    notes = list(day.get("safety_notes") or [])
    notes.extend(n for n in trip.get("safety_notes", []) if n.get("day") == day["day"] or
                 (not n.get("day") and day["day"] == 1))
    for note in notes:
        if isinstance(note, dict):
            note = " · ".join(filter(None, [note.get("risk"), note.get("action")]))
        rows.append(f'<div class="safety-card"><p>{e(note)}</p></div>')
    rows.append(guide_html(day,interactive=False))
    meta = " · ".join(str(day[k]) for k in ("date","weekday") if day.get(k))
    region_name = e(day.get("region"))
    subtitle = " · ".join(str(day[k]) for k in ("theme","weather") if day.get(k))
    return f"""<section class="card day"><div class="hd"><span class="bdg">D{day['day']}</span>
      <span class="dt">{e(meta)}</span><div class="chip">{region_name} · {e(subtitle)}</div></div>
      <div class="bd2">{''.join(rows)}</div></section>"""


def render_budget(budget):
    labels = dict(transport_local="市内交通",transport_crosscity="跨城交通",trains="铁路",
                  food="餐饮",tickets="门票及活动",hotel="住宿",flights="航班",other="其他")
    rows = []
    for k,c in (budget.get("by_category") or {}).items():
        amount = _price({"currency":budget.get("currency","CNY"), **c})
        rows.append(f'<p>{e(c.get("label") or labels.get(k,k))} · {e(amount)} {e(c.get("note"))}</p>')
    total = _price(budget) or "待核实"
    note = budget.get("disclaimer") or budget.get("note") or ""
    return f'<section class="sec"><h2>全程预算</h2><strong>{e(total)}</strong>{"".join(rows)}<p>{e(note)}</p></section>'


def render_offline(trip, design=None):
    public_only(trip)
    page = Template((ASSETS/"offline.html").read_text(encoding="utf-8")).substitute(
        title=e(trip["trip_name"]), meta=e(" · ".join(str(x) for x in (trip.get("date_range"),trip.get("n_days"),trip.get("city")) if x)),
        days="".join(render_day(trip,d) for d in trip["days"]),
        food=food_html(trip),
        budget=render_budget(trip.get("budget_summary") or {}))
    return style_guide(page,design)
