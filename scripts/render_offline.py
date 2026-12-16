"""Render an independent script-free itinerary directly from trip data."""
from __future__ import annotations

from html import escape
from string import Template
from urllib.parse import quote
import re

from check_plan import public_only
from render_guides import day_context, guide_slots, reading_text, slot_html
from render_checklist import checklist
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


def render_day(trip, day, actions=()):
    slots = guide_slots(day)
    rows = [day_context(day), slot_html(slots[None], interactive=False)]
    if actions:
        rows.append('<div class="flat-tasks"><strong>今日清单</strong>' + task_list(actions) + '</div>')
    legs = day.get("transports") or []
    def connection(leg):
        mode = MODE_LABELS.get(leg.get("mode"), leg.get("mode", ""))
        detail = leg.get("description") or mode
        duration = leg.get("duration_min")
        suffix = "" if not duration or re.search(r"\d+\s*(?:分钟|分|小时|min)", detail) else f" · {e(duration)} 分钟"
        return f'<p class="flat-leg">{e(detail)}{suffix}</p>'
    meals = {}
    for key, label in (("breakfast","早餐"), ("lunch","午餐"), ("dinner","晚餐")):
        block = (day.get("meals") or {}).get(key)
        if not isinstance(block, dict):
            continue
        main = block.get("main") or {}
        anchor = main.get("poi_idx", main.get("anchor_idx"))
        for place, tag in ((block.get("main"), label), (block.get("alt") or block.get("alt1"),label+"备选")):
            if not place or not place.get("name"):
                continue
            details = " · ".join(str(x) for x in (_price(place.get("price")), place.get("why")) if x)
            meals.setdefault(anchor, []).append(f'<p class="flat-meal"><b>{tag}</b> {e(place["name"])} {e(details)}</p>')
    rows.extend(connection(t) for t in legs if t.get("from_idx") == 0)
    for p in day["pois"]:
        parts = [f'<div class="tl"><span class="t">{e(p["time"])}</span><div class="b">',
                 f'<b>{e(p["name"])}</b>']
        if p.get("duration_min"):
            parts.append(f'<span class="dur">约 {e(p["duration_min"])} 分钟</span>')
        if p.get("service_no"):
            action = "起飞" if p.get("next_mode") == "flight" else "发车"
            parts.append(f'<p>{e(p["service_no"])} · {e(p.get("depart_time") or p["time"])} {action}</p>')
        if p.get("note"):
            parts.append(f'<p>{e(p["note"])}</p>')
        if p.get("why") and p.get("why") != p.get("note"):
            parts.append(f'<p>{e(p["why"])}</p>')
        if p.get("idx"):
            parts.append(slot_html(slots.get(p["idx"], []), interactive=False))
        if p.get("reading"):
            parts.append(reading_text(p["reading"]))
        if price := _price(p.get("price")):
            parts.append(f'<span class="fee">{e(price)}</span>')
        parts.extend(meals.get(p.get("idx"), []))
        parts.extend(connection(t) for t in legs if t.get("from_idx") == p.get("idx"))
        rows.append("".join(parts) + "</div></div>")
    rows.extend(meals.get(None, []))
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
    number = day["day"]
    more = f'<a href="#day-{number+1}">下一天 →</a>' if number < len(trip["days"]) else ""
    rows.append(f'<nav class="flat-switch"><a href="#overview">↑ 日程速查</a>{more}</nav>')
    meta = " · ".join(str(day[k]) for k in ("date","weekday") if day.get(k))
    subtitle = " · ".join(str(day[k]) for k in ("region","theme") if day.get(k))
    return f"""<section class="card day" id="day-{number}"><div class="hd"><span class="bdg">D{number}</span>
      <span class="dt">{e(meta)}</span><div class="chip">{e(subtitle)}</div></div>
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


def task_list(items):
    return '<ul>' + ''.join(f'<li>{e(item)}</li>' for item in items) + '</ul>'


def flat_body(trip):
    days = trip["days"]
    if any(type(d.get("day")) is not int or d["day"] != i for i, d in enumerate(days, 1)):
        raise ValueError("日程速查需要从 1 开始的连续日序")
    meta = " · ".join(str(trip[k]) for k in ("date_range", "n_days", "city") if trip.get(k))
    links = "".join(f'<a href="#day-{d["day"]}"><b>D{d["day"]}</b> {e(d.get("date", "")[5:])} '
                    f'{e(d.get("region"))}</a>' for d in days)
    tasks = list(checklist(trip, include_stops=False))
    before = task_list(tasks[0][3]) if tasks[0][3] else ""
    # The timeline itself already contains the automatically generated stop labels.
    cards = []
    for d, (_, _, _, items) in zip(days, tasks[1:]):
        cards.append(render_day(trip, d, items))
    return (f'<div class="w"><header><h1>{e(trip.get("trip_name"))}</h1><p class="meta">{e(meta)}</p></header>'
            f'<main><section class="sec" id="overview"><h2>日程速查</h2><nav class="flat-index">{links}</nav>'
            f'<h3>出发准备</h3>{before}</section>{"".join(cards)}{food_html(trip)}'
            f'{render_budget(trip.get("budget_summary") or {})}</main></div>')


def render_offline(trip, design=None):
    public_only(trip)
    page = Template((ASSETS/"offline.html").read_text(encoding="utf-8")).substitute(
        title=e(trip["trip_name"]), body=flat_body(trip))
    return style_guide(page, design)
