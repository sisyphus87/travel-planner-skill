"""Derive public checklist entries only from the current trip."""
from __future__ import annotations

from hashlib import sha256
from html import escape
import json

from render_guides import texts


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:24]


def trip_key(trip):
    identity = [trip.get(k) for k in ("trip_id", "trip_name", "city", "date_range", "party_size")]
    if not trip.get("trip_id"):
        identity.append([(d.get("date"), d.get("region"), [p.get("name") for p in d.get("pois", [])])
                         for d in trip.get("days", [])])
    return "tp2_" + digest(identity)


def checklist(trip, *, include_stops=True):
    before = texts(trip.get("checklist"), "checklist")
    days = trip.get("days") or []
    actions = {d["day"]: texts(d.get("checklist"), "每日 checklist") for d in days}
    for b in trip.get("prebook") or []:
        name = b.get("item") or b.get("title")
        if not name or b.get("status") == "not_required":
            continue
        deadline = b.get("deadline", "")
        when = f" · {deadline}" if deadline else ""
        if b.get("status") != "booked":
            before.append(f"确认办理 · {name}{when}")
        elif b.get("id_required"):
            before.append(f"核对乘车或入场证件 · {name}")
        if b.get("day") in actions and ("⏰" in deadline or not b.get("legs")):
            actions[b["day"]].append(f"{name}{when}" if "⏰" in deadline else f"核对安排 · {name}")
    for r in trip.get("rechecks") or []:
        if r.get("item") and r.get("recheck_at"):
            before.append(f'{str(r["recheck_at"])[:10]} 复核 · {r["item"]}')
    if not before and days:
        before.append("核对出发安排 · " + str(days[0].get("date", "")))
    yield "行前", "出发准备", "", list(dict.fromkeys(before))
    for d in days:
        items = list(actions[d["day"]])
        for p in d.get("pois", []) if include_stops else []:
            label = f'{p.get("time","")}  {p.get("name","")}'.strip()
            if p.get("service_no"):
                verb = "起飞" if p.get("next_mode") == "flight" else "发车"
                label += f' · {p["service_no"]} {p.get("depart_time") or p.get("time")} {verb}'
            if label:
                items.append(label)
        yield f'D{d["day"]}', d.get("date", ""), d.get("theme") or d.get("region", ""), list(dict.fromkeys(items))


def render_checklist(trip):
    if not trip.get("days"):
        return ""
    cards = []
    for i, (badge, title, theme, items) in enumerate(checklist(trip)):
        entries = "".join(
            f'<label class="zx-item"><input type="checkbox" data-key="{digest([badge,title,s])}">'
            f'<span class="zx-tx">{escape(s)}</span></label>' for s in items)
        cards.append(f"""<section class="zx-card">
          <button type="button" class="zx-head" aria-expanded="false" aria-controls="zx-body-{i}">
            <span class="zx-badge">{badge}</span><span class="zx-date">{escape(title)}</span>
            <span class="zx-theme">{escape(theme)}</span><span class="zx-prog"></span><span class="zx-arrow">⌄</span>
          </button><div class="zx-body" id="zx-body-{i}" hidden>{entries}</div></section>""")
    return f"""<section class="zx-wrap" id="zx-checklist">
      <button type="button" class="zx-master" aria-controls="zx-inner" aria-expanded="false">
        <strong>每日行动清单</strong><span class="zx-mbar"><i></i></span>
        <span class="zx-mprog" aria-live="polite"></span><span class="zx-arrow">⌄</span>
      </button><div id="zx-inner" hidden>{''.join(cards)}</div></section>"""
