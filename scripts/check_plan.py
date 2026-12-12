#!/usr/bin/env python3
"""Check private decisions, daily dependencies and rendered public data offline."""
from __future__ import annotations

import argparse
from datetime import date, timedelta
import json
from pathlib import Path
import re
import sys


PRIVATE = {"hotel_candidates", "hotel_shortlist", "review_evidence", "negative_reviews",
           "planning_notes", "selection_history", "internal_checks", "decision_log",
           "pending_decisions", "retired_names", "stay_choices", "route_options"}


def public_only(value):
    """Reject private planning data before the whole trip is embedded in HTML."""
    if isinstance(value, dict):
        if PRIVATE.intersection(value) or value.get("kind") == "private_plan":
            raise ValueError("发现内部工作资料，请移到独立的 *.plan.json")
        for child in value.values():
            public_only(child)
    elif isinstance(value, list):
        for child in value:
            public_only(child)


def minutes(value):
    if isinstance(value, str) and re.fullmatch(r"(?:[01]?\d|2[0-3]):[0-5]\d", value):
        h, m = value.split(":")
        return int(h)*60 + int(m)
    return None


def check_stays(trip, plan, dates):
    errors = []
    if plan.get("kind") != "private_plan" or plan.get("pending_decisions") != []:
        errors.append("仍有未确认的路线、偏好或住宿决定")
    hotels = trip.get("hotels") or ([trip["hotel"]] if trip.get("hotel") else [])
    names = {h.get("name") or h.get("primary") for h in hotels}
    if (trip.get("hotel") or {}).get("name"):
        names.add(trip["hotel"]["name"])
    if any(h.get("alternates") or h.get("candidates") for h in hotels):
        errors.append("备选住宿仅留在选店清单")
    selected, covered = set(), set()
    nightly = {}
    for stay in plan.get("stay_choices", []):
        start, end = stay.get("in"), stay.get("out")
        if start not in dates or end not in dates or start >= end:
            errors.append("入住或退房日期与行程不符")
            continue
        nights = {d for d in dates if start <= d < end}
        if covered & nights:
            errors.append("住宿区间重叠，请核对换住日")
        covered.update(nights)
        if stay.get("basis") == "no_hotel" and stay.get("reason"):
            continue
        name = stay.get("name")
        if not name or stay.get("basis") not in {"selected", "booked", "specified", "delegated"}:
            errors.append(f"{start} 住宿未选定")
        else:
            selected.add(name)
            nightly.update(dict.fromkeys(nights, name))
    if covered != set(dates[:-1]):
        errors.append("有夜晚缺住宿决定，夜车、自住等请记明原因")
    if names != selected:
        errors.append("旅客版酒店与已选分店不一致")
    for day in trip["days"][:-1]:
        expected = nightly.get(day["date"])
        if (len(selected) > 1 or day.get("hotel_name")) and day.get("hotel_name") != expected:
            errors.append(f"D{day['day']} 当晚 hotel_name 与所选分店不一致")
    return errors


def check_departure(day, booking):
    """Don't discard an activity just because it runs past departure."""
    departure = minutes(booking.get("depart_time"))
    if departure is None or not re.search("返程|回程|离开", booking.get("item", "")):
        return []
    for poi in day.get("pois", []):
        if poi.get("idx") == booking.get("poi_idx"):
            break
        if poi.get("cat") in {"transport", "station", "airport"}:
            continue
        start = minutes(poi.get("time"))
        if start is not None:
            end = minutes(poi.get("end_time"))
            if (end if end is not None else start + (poi.get("duration_min") or 0)) > departure:
                return [f"D{day['day']} {poi['name']} 在返程发车时仍未结束"]
    return []


def check_day(day, bookings):
    errors = []
    label = f"D{day['day']}"
    pois = day.get("pois", [])
    by_id = {p.get("idx"):p for p in pois}
    if len(by_id) != len(pois) or 0 in by_id:
        errors.append(f"{label} 站点编号重复或占用酒店编号 0")
    for leg in day.get("transports", []):
        a, b = leg.get("from_idx"), leg.get("to_idx")
        if any(i != 0 and i not in by_id for i in (a,b)):
            errors.append(f"{label} 交通引用已删除站点 {a}→{b}")
    for a, b in zip(pois, pois[1:]):
        start, target = minutes(a.get("time")), minutes(b.get("time"))
        if start is None or target is None:
            continue
        legs = [t for t in day.get("transports", []) if
                (t.get("from_idx"),t.get("to_idx")) == (a.get("idx"), b.get("idx"))]
        duration = sum(t.get("duration_min") or 0 for t in legs)
        end = minutes(a.get("end_time"))
        if end is None:
            end = start + (a.get("duration_min") or 0)
        if end + duration > target:
            errors.append(f"{label} {a['name']} 停留与交通后赶不上 {b['name']}")
    for slot, meal in (day.get("meals") or {}).items():
        if not isinstance(meal, dict):
            continue
        main = meal.get("main") or {}
        if main.get("name") and main["name"] == (meal.get("alt") or {}).get("name"):
            errors.append(f"{label} {slot} 主备餐厅相同")
        if "poi_idx" in main:
            poi = by_id.get(main["poi_idx"]) or {}
            if not main.get("name") or main["name"] not in poi.get("name", ""):
                errors.append(f"{label} {slot} 主餐厅与时间线分店不一致")
    today = [b for b in bookings if b.get("day") == day["day"]]
    for b in today:
        errors.extend(check_departure(day, b))
        if b.get("visit_date") and b["visit_date"] != day["date"]:
            errors.append(f"{label} 票务或班次使用日与行程不一致")
        if "poi_idx" not in b:
            continue
        poi = by_id.get(b["poi_idx"])
        if not poi or (b.get("poi_name") and b["poi_name"] != poi.get("name")):
            errors.append(f"{label} 预订指向已删除或变更的站点")
        elif b.get("service_no") and (b["service_no"] != poi.get("service_no")
                                      or b.get("depart_time") != poi.get("time")):
            errors.append(f"{label} 班次号或出发时刻与时间线不一致")
    for poi in pois:
        if poi.get("requires_booking") and not any(
            (b.get("poi_idx") == poi["idx"] and not b.get("service_no"))
            or ("poi_idx" not in b and poi["name"] in b.get("item", "")) for b in today
        ):
            errors.append(f"{label} {poi['name']} 缺对应日期的预约项")
    return errors


def check(trip, plan):
    public_only(trip)
    days = trip["days"]
    dates = [d["date"] for d in days]
    if not days or any(d.get("day") != i+1 or date.fromisoformat(d["date"]) !=
                       date.fromisoformat(dates[0]) + timedelta(days=i) for i,d in enumerate(days)):
        return ["行程日期或日序不连续"]
    errors = check_stays(trip, plan, dates)
    bookings = trip.get("prebook", [])
    for b in bookings:
        if b.get("day") is None:
            errors.extend(check_departure(days[-1], b))
        if ("poi_idx" in b or b.get("visit_date")) and b.get("day") not in range(1,len(days)+1):
            errors.append("预约或班次的使用日已不在行程内")
    for day in days:
        errors.extend(check_day(day, bookings))
    # Ignore the historical deletion log when finding obsolete active references.
    active = json.dumps({k:v for k,v in trip.items() if k!="deleted"}, ensure_ascii=False)
    if any(name and name in active for name in plan.get("retired_names", [])):
        errors.append("已取消项目仍出现在有效行程中，请复核清单、路线、费用和提醒")
    return errors


def guard(path, trip):
    """Also protect legacy render commands when a decision file exists."""
    public_only(trip)
    work = path.with_suffix(".plan.json")
    if work.exists():
        errors = check(trip, json.loads(work.read_text(encoding="utf-8")))
        if errors:
            raise ValueError("；".join(errors))


def verify_outputs(trip, html=None, markdown=None):
    errors = []
    if html is not None:
        marker = re.search(r"window\.tripData\s*=\s*", html)
        if not marker or json.JSONDecoder().raw_decode(html[marker.end():])[0] != trip:
            errors.append("交互版内嵌数据与 trip.json 不一致")
    if markdown is not None:
        from render_markdown import render_trip_markdown
        if markdown != render_trip_markdown(trip):
            errors.append("对话版与 trip.json 不一致")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trip", type=Path)
    parser.add_argument("--html", type=Path)
    parser.add_argument("--markdown", type=Path)
    args = parser.parse_args()
    work = args.trip.with_suffix(".plan.json")
    if not work.exists():
        parser.error("请按 references/plan-checks.md 在本地建立同名 *.plan.json")
    try:
        trip = json.loads(args.trip.read_text(encoding="utf-8"))
        guard(args.trip, trip)
        errors = verify_outputs(trip, args.html and args.html.read_text(encoding="utf-8"),
                                args.markdown and args.markdown.read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        print(f"内部复核未通过：{exc}", file=sys.stderr)
        return 1
    for message in errors:
        print(message, file=sys.stderr)
    if not errors:
        print("内部复核通过")
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
