#!/usr/bin/env python3
"""Check private decisions, daily dependencies and rendered public data offline."""
from __future__ import annotations

import argparse
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.parse import parse_qsl, urlsplit

if __package__:
    from .rental import check_rentals
    from .public_fields import check_public_fields
    from .render_guides import comparison_link, guide_slots
else:
    from rental import check_rentals
    from public_fields import check_public_fields
    from render_guides import comparison_link, guide_slots


PRIVATE = {"scope_reason", "research_scope", "core_checks", "pending_questions", "unanswered", "hotel_candidates", "hotel_shortlist", "review_evidence", "negative_reviews",
           "planning_notes", "selection_history", "internal_checks", "decision_log",
           "pending_decisions", "retired_names", "stay_choices", "stay_groups", "route_options",
           "rental_choices", "rental_options", "rental_candidates", "ledger", "records", "feedback", "answers"}


# ECMAScript String.trim, including BOM, for an identical Python/Node manifest digest.
JS_SPACE = "\t\n\v\f\r \xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"


def weather_id(day):
    """Match weather.cjs manifest without publishing its points or requiring Node at render time."""
    points = day.get("weather_points")
    if points is None:
        points = [{"label": day.get("region"), "center": day.get("center"), "adcode": day.get("adcode")}]
    if not isinstance(points, list) or not 1 <= len(points) <= 4:
        raise ValueError("每个天气查询日需要 1–4 个代表点")
    rows = []
    for point in points:
        if not isinstance(point, dict):
            raise ValueError("天气代表点应包含地名和坐标")
        label = point.get("label")
        center = point.get("center")
        code = point.get("adcode")
        if isinstance(label, str):
            label = label.strip(JS_SPACE)[:60].rstrip(JS_SPACE)
        if (not isinstance(label, str) or not label or
                not isinstance(center, list) or len(center) != 2 or
                not all(type(v) in (int, float) for v in center) or
                not (73 <= center[0] <= 136 and 3 <= center[1] <= 54) or
                (code is not None and not re.fullmatch("[0-9]{6}", str(code)))):
            raise ValueError("请核对天气代表点的名称、经纬度和六位高德区划码")
        # ECMAScript toFixed uses the binary value and rounds exact ties away from zero.
        coords = [str(Decimal.from_float(float(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
                  for v in center]
        rows.append([label, *coords, str(code or "")])
    raw = json.dumps([day["day"], day["date"], rows], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def page_data(trip):
    """Only the public itinerary and the expected daily forecast identifiers belong in HTML."""
    check_public_fields(trip)
    data = {k: v for k, v in trip.items() if k != "deleted"}
    if "days" in data:
        data["days"] = []
        def clean(day):
            public = {k: v for k, v in day.items() if k not in {"weather_points", "weather_id", "references", "variants"}}
            if trip.get("weather_endpoint"):
                public["weather_id"] = weather_id(day)
            if "variants" in day:
                public["variants"] = [clean(d) for d in day["variants"]]
            return public
        data["days"] = [clean(d) for d in trip["days"]]
    return data


_WEATHER_FIELDS = {
    "qweatherapikey", "qweatherwebkey", "qweatherkey", "qweatherhost", "xqwapikey", "weatherapikey",
    "weatherwebkey", "apikey", "qwapikey", "qweathercredentials", "qweathertoken", "weatherkey",
}


def _weather_field(name):
    return re.sub(r"[-_\s]", "", str(name).lower()) in _WEATHER_FIELDS


def public_only(value):
    """Reject private planning data before the whole trip is embedded in HTML."""
    if isinstance(value, dict):
        if "comparison_url" in value:
            comparison_link(value)
        if "pois" in value and isinstance(value["pois"], list):
            guide_slots(value)
        if "weather_endpoint" in value and not re.fullmatch(
                r"(?:https://[a-z0-9.-]+|http://127[.]0[.]0[.]1:[0-9]{1,5})/weather",
                str(value["weather_endpoint"])):
            raise ValueError("天气接口仅允许公开 HTTPS 地址加 /weather，本机测试可用回环端口，不含密钥、查询串或片段")
        if any(_weather_field(k) for k in value):
            raise ValueError("行程不可包含和风凭据，请在托管站点单独配置天气")
        if any(str(k).lower() in {"qweather", "amap_mcp_key", "mcp_amap_api_key", "amap_web_key", "private_key", "jwt", "authorization"} for k in value):
            raise ValueError("行程不可含天气或地图凭据")
        if any(str(k).lower().replace("_", "") in {
                "memberno", "entno", "priceuniqueflag", "priceidentity", "rentermobile",
                "rentername", "secretkey", "signkey", "encryptionkey", "drivinglicense"
        } for k in value):
            raise ValueError("行程不可含租车身份、报价标识或密钥")
        if PRIVATE.intersection(value) or value.get("kind") == "private_plan":
            raise ValueError("发现内部工作资料，请移到独立的 *.plan.json")
        for child in value.values():
            public_only(child)
    elif isinstance(value, list):
        for child in value:
            public_only(child)
    elif isinstance(value, str):
        if re.search(r"(?i)\bX-QW-Api-Key\s*[:=]\s*\S+", value):
            raise ValueError("行程不可含和风认证请求头")
        for link in re.findall(r"https?://[^\s<>\"']+", value, re.I):
            try:
                parsed = urlsplit(link)
            except ValueError:
                raise ValueError("链接地址格式异常，请核对后使用公开地址") from None
            sensitive = {"key", "access_token", "token", "jwt",
                         "authorization", "xsec_token", "signature", "sign"}
            if parsed.username is not None or any(
                    k.lower() in sensitive or _weather_field(k) for field in (parsed.query, parsed.fragment)
                    for k, _ in parse_qsl(field, keep_blank_values=True)):
                raise ValueError("链接包含身份信息、密钥或签名，请换用不含凭据的公开地址")


def minutes(value):
    if isinstance(value, str) and re.fullmatch(r"(?:[01]?\d|2[0-3]):[0-5]\d", value):
        h, m = value.split(":")
        return int(h)*60 + int(m)
    return None


def grouped_stays(trip, plan, dates, hotel_names):
    """Private in/out ranges avoid treating two groups' rooms as a double booking."""
    errors, expected, booked = [], set(), {}
    groups = set()
    nights = set(dates[:-1])

    def interval(row):
        start, end = row.get("in"), row.get("out")
        if start not in dates or end not in dates or start >= end:
            raise ValueError("分组入住或退房日期与行程不符")
        return {d for d in nights if start <= d < end}

    if trip.get("hotel"):
        errors.append("分组住宿请用 hotels 和每日实际酒店站点，不能同时使用单一 hotel")
    for group in plan["stay_groups"]:
        key = group.get("id")
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", key) or key in groups:
            return ["分组住宿需要唯一且不含个人信息的组别标识"]
        groups.add(key)
        expected.update((d, key) for d in interval(group))
    if not groups or {d for d, _ in expected} != nights:
        errors.append("分组行程有夜晚未指定住宿范围")
    for row in plan.get("stay_choices", []):
        keys = row.get("groups")
        if not isinstance(keys, list) or not keys or not set(keys) <= groups or len(keys) != len(set(keys)):
            errors.append("分组住宿决定缺少有效组别")
            continue
        name = row.get("name")
        if row.get("basis") == "no_hotel":
            if name or not isinstance(row.get("reason"), str) or not row["reason"].strip():
                errors.append("无住宿安排需要原因且不能指定酒店")
        elif row.get("basis") not in {"selected", "booked", "specified", "delegated"} or not name:
            errors.append("分组住宿未选定")
        for d in interval(row):
            for key in keys:
                if (d, key) in booked:
                    errors.append(f"{d} 同组住宿区间重叠")
                booked[d, key] = name
    if booked.keys() != expected:
        errors.append("分组住宿有漏夜或超出同行日期")
    if hotel_names != {n for n in booked.values() if n}:
        errors.append("旅客版酒店与分组所选分店不一致")
    for d in trip["days"]:
        needed = {k: n for (day, k), n in booked.items() if day == d["date"] and n}
        if d.get("hotel_names", {}) != needed or d.get("hotel_name"):
            errors.append(f"D{d['day']} 当晚 hotel_names 与分组选择不符")
    return errors


def party_paths(day):
    """Shared stops are visited by each party. Do not connect unrelated parallel stops."""
    points = day.get("pois", [])
    tagged = [p["group_ids"] for p in points if "group_ids" in p]
    if not tagged:
        return [points]
    if day.get("route_mode") != "separate" or any(
            not isinstance(keys, list) or not keys or not all(
                isinstance(k, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", k) for k in keys)
            or len(set(keys)) != len(keys) for keys in tagged):
        raise ValueError("并行行程需 separate 与有效的 group_ids")
    parties = sorted({k for keys in tagged for k in keys})
    return [[p for p in points if "group_ids" not in p or k in p["group_ids"]] for k in parties]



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
    if "stay_groups" in plan:
        return errors + grouped_stays(trip, plan, dates, names)
    if any(d.get("hotel_names") for d in trip["days"]):
        errors.append("分组住宿须填写私有 stay_groups 和逐组住宿范围")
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
        if stay.get("basis") == "no_hotel" and isinstance(stay.get("reason"), str) and stay["reason"].strip():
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


STATIONS = {"transport", "station", "airport"}


def check_journeys(trip, *, final=False):
    """Check ticket endpoints independently of the route lines drawn on the map."""
    errors = []
    points = [(d.get("day"), p) for d in trip.get("days") or [] for p in d.get("pois") or []]
    positions = {(day, p.get("idx")): i for i, (day, p) in enumerate(points)}
    covered = set()
    for index, ticket in enumerate(trip.get("prebook") or []):
        label = f"prebook[{index}]"
        title = ticket.get("item") or ticket.get("title") or ""
        booked = ticket.get("status") == "booked"
        legs = ticket.get("legs")
        if legs is None and ticket.get("service_no"):
            legs = [ticket]
        if legs is None:
            # Older itineraries kept all the ticket details in prose.
            rail_air = re.search(r"高铁(?!站)|火车(?!站)|动车(?!站)|机票|航班|列车|(?<![A-Z0-9])[GDCZTK]\d{2,5}(?!\d)", title)
            if booked and rail_air and not re.search("酒店|宾馆|接送机|接送站", title):
                day = ticket.get("day")
                if final:
                    errors.append(f"{label} 已订大交通须按票面补齐出发、换乘、抵达各段 legs")
                else:
                    stations = [p for n,p in points if n == day and p.get("cat") in STATIONS]
                    departures = [p for p in stations if p.get("next_mode") in ("train", "flight")]
                    if not departures:
                        errors.append(f"{label} 已订大交通缺出发站或抵达站，请核对时间线")
                    else:
                        # Do not count a later transfer as the missing first train.
                        codes = re.findall(r"(?<![A-Z0-9])[GDCZTK]\d{2,5}(?!\d)", title)
                        text = " ".join(str(p.get(k, "")) for p in departures for k in ("name", "note", "service_no"))
                        if any(not re.search(rf"(?<![A-Z0-9]){code}(?!\d)", text) for code in codes):
                            errors.append(f"{label} 票面车次未列入出发或换乘时间线")
            continue
        if not isinstance(legs, list) or not legs or not all(isinstance(x, dict) for x in legs):
            errors.append(f"{label} 大交通 legs 必须逐段列出")
            continue
        if legs[0] is not ticket and any(k in ticket and ticket[k] != legs[0].get(k)
                                        for k in ("day", "poi_idx", "service_no", "depart_time")):
            errors.append(f"{label} 联程首段与预订日期、出发站或班次不符")
        previous = -1
        for j, leg in enumerate(legs, 1):
            tag = f"{label} 第{j}段"
            day, idx = leg.get("day"), leg.get("poi_idx")
            start = positions.get((day, idx)) if type(day) is int and type(idx) is int else None
            if not day or not idx or start is None:
                errors.append(f"{tag} 缺出发日或时间线出发站 day/poi_idx")
                continue
            p = points[start][1]
            no = leg.get("service_no")
            dep, ready = minutes(leg.get("depart_time")), minutes(p.get("time"))
            if (not no or p.get("cat") not in STATIONS or p.get("service_no") != no or
                    dep is None or ready is None or ready > dep or
                    minutes(p.get("depart_time", p.get("time"))) != dep):
                errors.append(f"{tag} 出发站、班次号或出发时刻与时间线不一致")
                continue
            if start < previous or start in covered:
                errors.append(f"{tag} 换乘顺序错误或重复引用出发站")
            covered.add(start)
            # A legacy reminder can refer to a single point without declaring a route.
            if (leg is ticket and not booked and not leg.get("arrival_idx")
                    and p.get("next_mode") not in ("train", "flight")):
                continue
            end_day = leg.get("arrival_day", day)
            end_idx = leg.get("arrival_idx")
            end = positions.get((end_day, end_idx)) if type(end_day) is int and type(end_idx) is int else None
            if (end != start + 1 or points[end][1].get("cat") not in STATIONS
                    or p.get("next_mode") not in ("train", "flight")):
                errors.append(f"{tag} 出发后缺对应到达或换乘站，核对日期、顺序和 next_mode")
                continue
            previous = end
            dest = points[end][1]
            arr = minutes(leg.get("arrival_time"))
            if (arr is None or arr != minutes(dest.get("time")) or
                    (end_day-day)*1440 + arr <= dep):
                errors.append(f"{tag} 抵达时刻不符或漏记跨日")
            for key, point in (("poi_name", p), ("arrival_name", dest)):
                if not leg.get(key) or leg[key] != point.get("name"):
                    errors.append(f"{tag} {key} 与时间线站名不符")
            buffer = leg.get("buffer_min")
            if buffer is None and not final:
                continue
            if type(buffer) not in (int, float) or buffer <= 0:
                errors.append(f"{tag} 请按站点和接驳条件核定 buffer_min")
            elif dep-ready < buffer:
                errors.append(f"{tag} 进站或换乘余量不足")
    if final:
        for i, (day, point) in enumerate(points):
            if point.get("next_mode") in ("train", "flight") and point.get("service_no") and i not in covered:
                errors.append(f"D{day} 班次缺对应预订段，请核对是否漏了换乘或已取消")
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
    pairs = {(a["idx"], b["idx"]): (a, b) for path in party_paths(day)
             for a, b in zip(path, path[1:])}
    for a, b in pairs.values():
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
        if "anchor_idx" in main and (main["anchor_idx"] not in by_id or
                main.get("poi_idx", main["anchor_idx"]) != main["anchor_idx"]):
            errors.append(f"{label} {slot} 用餐时段未对应有效站点")
        if "poi_idx" in main:
            poi = by_id.get(main["poi_idx"]) or {}
            if not main.get("name") or main["name"] not in poi.get("name", ""):
                errors.append(f"{label} {slot} 主餐厅与时间线分店不一致")
    today = [b for b in bookings if b.get("day") == day["day"]]
    for b in today:
        if not b.get("legs"):
            errors.extend(check_departure(day, b))
        if b.get("visit_date") and b["visit_date"] != day["date"]:
            errors.append(f"{label} 票务或班次使用日与行程不一致")
        if "poi_idx" not in b:
            continue
        poi = by_id.get(b["poi_idx"])
        if not poi or (b.get("poi_name") and b["poi_name"] != poi.get("name")):
            errors.append(f"{label} 预订指向已删除或变更的站点")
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
    errors.extend(check_rentals(trip, plan))
    if "trip_id" in trip and (not isinstance(trip["trip_id"], str) or not trip["trip_id"].strip()):
        errors.append("trip_id 须为本次独立的非空标识")
    if plan.get("trip_id") != trip.get("trip_id"):
        errors.append("工作文件与本次行程 trip_id 不一致")
    errors.extend(check_journeys(trip, final=True))
    bookings = trip.get("prebook", [])
    for b in bookings:
        if b.get("day") is None and not b.get("legs"):
            errors.extend(check_departure(days[-1], b))
        if ("poi_idx" in b or b.get("visit_date")) and b.get("day") not in range(1,len(days)+1):
            errors.append("预约或班次的使用日已不在行程内")
    for day in days:
        errors.extend(check_day(day, bookings))
        if "stay_groups" in plan:
            attending = {g["id"] for g in plan["stay_groups"] if g["in"] <= day["date"] <= g["out"]}
            if any(not set(p.get("group_ids", [])) <= attending for p in day.get("pois", [])):
                errors.append("分组站点引用了不在当天行程内的小组")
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
    else:
        errors = check_journeys(trip)
        errors.extend(check_rentals(trip, {}))
    if errors:
        raise ValueError("；".join(errors))


def verify_outputs(trip, html=None, markdown=None):
    errors = []
    if html is not None:
        marker = re.search(r"window\.tripData\s*=\s*", html)
        if not marker or json.JSONDecoder().raw_decode(html[marker.end():])[0] != page_data(trip):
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
