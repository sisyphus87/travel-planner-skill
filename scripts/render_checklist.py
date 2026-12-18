"""A daily list for advance purchases/reservations and exceptional gear only."""
from __future__ import annotations

from hashlib import sha256
from html import escape
import json
import re

from render_guides import texts


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:24]


def trip_key(trip):
    if trip.get("trip_id") and trip.get("edition"):
        return "tp3_" + digest(trip["trip_id"])
    identity = [trip.get(k) for k in ("trip_id", "trip_name", "city", "date_range", "party_size")]
    if not trip.get("trip_id"):
        identity.append([(d.get("date"), d.get("region"), [p.get("name") for p in d.get("pois", [])])
                         for d in trip.get("days", [])])
    return "tp2_" + digest(identity)


def day_options(day):
    return [day, *day.get("variants", [])]


def all_days(trip):
    return [opt for d in trip.get("days", []) for opt in day_options(d)]


def variant_suffix(day):
    return "-" + day["variant_id"] if day.get("variant_id") else ""


def booked_groups(trip, day):
    return {b["group"] for b in trip.get("prebook", [])
            if b.get("group") and b.get("status") == "booked"
            and (day.get("choice_id") != b["group"] or day.get("variant_id") == b.get("choice"))
            and b.get("variant_id", day.get("variant_id")) == day.get("variant_id")}


def actions(trip, day):
    items = []
    booked = booked_groups(trip, day)
    links = day.get("reservation_groups",[])
    for field, label in (("reservations", "预订"), ("carry", "随身")):
        for i,item in enumerate(texts(day.get(field), field)):
            if field=="reservations" and i<len(links) and links[i] and set(links[i]) <= booked:
                continue
            items.append(label + " · " + item)
    # Do not infer tasks from a stop, ticket inspection, meals or a journey time.
    if not trip.get("edition"):
        for item in texts(day.get("checklist"), "每日 checklist"):
            if re.match(r"^(?:提前)?(?:预约|预订|预定|买票|购票|抢票|携带|带上|随身带)", item):
                items.append(item)
    # Paired guides use the day's explicit actions and their group IDs only.
    # Legacy prebook text may not have the same wording as a user-written task.
    if trip.get("edition"):
        return list(dict.fromkeys(items))
    for b in trip.get("prebook") or []:
        if (b.get("day") != day["day"] or b.get("status") not in {"not_booked", "pending"}
                or b.get("variant_id", day.get("variant_id")) != day.get("variant_id")):
            continue
        name = b.get("item") or b.get("title")
        if name and (b.get("deadline") or b.get("advance_required")):
            items.append("预订 · "+name+(" · "+b["deadline"] if b.get("deadline") else ""))
    return list(dict.fromkeys(items))


def checklist(trip, *, include_stops=False):
    """Retain the keyword for callers. Stop labels belong only on the timeline."""
    for d in all_days(trip):
        items = actions(trip, d)
        if items:
            yield (f'D{d["day"]}'+variant_suffix(d), d.get("date", ""),
                   d.get("variant_label") or d.get("theme") or d.get("region", ""), items)


def render_checklist(trip):
    cards = []
    by_day = {(str(d["day"]), d.get("variant_id", "")): d for d in all_days(trip)}
    for i, (badge, title, theme, items) in enumerate(checklist(trip)):
        day, _, variant = badge[1:].partition("-")
        date_info = by_day.get((day, variant), {})
        booked = booked_groups(trip, date_info)
        bindings = {"预订 · "+s.strip(): [k for k in keys if k not in booked]
                    for s, keys in zip(date_info.get("reservations", []), date_info.get("reservation_groups", []))}
        entries = "".join(
            f'<label class="zx-item"><input type="checkbox" data-key="{digest([title,variant,s,*bindings.get(s,[])])}" '
            f'data-booking="{escape(" ".join(bindings.get(s, [])))}">'
            f'<span class="zx-tx">{escape(s)}</span></label>' for s in items)
        cards.append(f"""<section class="zx-card" data-day="{escape(day)}" data-variant="{escape(variant)}">
          <button type="button" class="zx-head" aria-expanded="false" aria-controls="zx-body-{i}">
            <span class="zx-badge">{escape(badge)}</span><span class="zx-date">{escape(title)}</span>
            <span class="zx-theme">{escape(theme)}</span><span class="zx-prog"></span><span class="zx-arrow">⌄</span>
          </button><div class="zx-body" id="zx-body-{i}" hidden>{entries}</div></section>""")
    if not cards:
        return ""
    return f"""<section class="zx-wrap" id="zx-checklist">
      <button type="button" class="zx-master" aria-controls="zx-inner" aria-expanded="false">
        <strong>每日行动清单</strong><span class="zx-mbar"><i></i></span>
        <span class="zx-mprog" aria-live="polite"></span><span class="zx-arrow">⌄</span>
      </button><div id="zx-inner" hidden>{''.join(cards)}</div></section>"""
