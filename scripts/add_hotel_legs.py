#!/usr/bin/env python3
"""为 trip JSON 补酒店早晚通勤段（from_idx/to_idx=0），高德 REST 拉 polyline。"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import urllib.parse
import http.client
from urllib.error import HTTPError

if __package__:
    from . import ota
else:
    import ota
from pathlib import Path
from typing import Any

_DEPARTURE_RE = re.compile(r"机场|火车站|高铁站|(?:汽车)?车站|码头|港口")


def load_amap_key() -> str:
    try:
        key = ota.credentials()["amap"]
    except (OSError, ValueError):
        raise SystemExit("高德配置不可读，请核对文件、所有者和权限 600") from None
    if not key:
        raise SystemExit("未找到高德 Web 服务凭据")
    return key


class NoRoute(RuntimeError):
    """Only an explicit empty route can trigger a different mode."""


def _service_error(code):
    return RuntimeError({
        "reauthorize": "高德凭据未通过",
        "access_denied": "高德接口权限不足",
        "quota": "高德限额或限流",
    }.get(ota.amap_error(code), "高德接口调用失败"))


def _route_data(url, cycling=False):
    try:
        rest = ota.request(url, timeout=20)
    except HTTPError as exc:
        raise _service_error(exc.code) from None
    except (OSError, http.client.HTTPException):
        raise RuntimeError("高德网络异常或超时") from None
    except (ValueError, TypeError):
        raise RuntimeError("高德响应格式异常") from None
    if not isinstance(rest, dict):
        raise RuntimeError("高德响应格式异常")
    if cycling and "errcode" in rest:
        if str(rest["errcode"]) != "0":
            raise _service_error(rest["errcode"])
        rest = {"route": rest.get("data")}
    elif str(rest.get("status")) != "1" or str(rest.get("infocode", "10000")) != "10000":
        raise _service_error(rest.get("infocode"))
    if not isinstance(rest.get("route"), dict):
        raise RuntimeError("高德响应缺少路线")
    return rest


def _first(rest, field):
    routes = rest["route"].get(field)
    if routes == [] or (routes is None and str(rest.get("count")) == "0"):
        raise NoRoute("高德未返回此方式的路线")
    if not isinstance(routes, list) or not routes or not isinstance(routes[0], dict):
        raise RuntimeError("高德响应缺少路线明细")
    return routes[0]


def _duration(route):
    seconds = int(route["duration"])
    if seconds <= 0:
        raise RuntimeError("高德缺少有效时长")
    return math.ceil(seconds / 60)


def get_loc(obj: dict[str, Any] | None) -> tuple[float, float] | None:
    if not obj:
        return None
    if obj.get("lng") is not None and obj.get("lat") is not None:
        return float(obj["lng"]), float(obj["lat"])
    loc = obj.get("location")
    if isinstance(loc, list) and len(loc) >= 2:
        return float(loc[0]), float(loc[1])
    return None


def haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    r = 6371000.0
    lat1, lon1 = math.radians(a[1]), math.radians(a[0])
    lat2, lon2 = math.radians(b[1]), math.radians(b[0])
    dlat, dlng = lat2 - lat1, lon2 - lon1
    x = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2) ** 2
    return 2 * r * math.asin(math.sqrt(x))


def parse_polyline_str(s: str) -> list[list[float]]:
    out: list[list[float]] = []
    for pair in (s or "").split(";"):
        pair = pair.strip()
        if not pair or "," not in pair:
            continue
        lng, lat = pair.split(",", 1)
        out.append([float(lng), float(lat)])
    return out


def extract_walking_polyline(route_json: dict) -> list[list[float]]:
    points: list[list[float]] = []
    for step in route_json.get("route", {}).get("paths", [{}])[0].get("steps", []):
        raw = step.get("polyline") or step.get("path") or ""
        points.extend(parse_polyline_str(raw))
    return points


def extract_transit_polyline(route_json: dict) -> list[list[float]]:
    points: list[list[float]] = []
    segs = route_json.get("route", {}).get("transits", [{}])[0].get("segments", [])
    for seg in segs:
        taxi = seg.get("taxi") or {}
        raw_taxi = taxi.get("polyline") or ""
        points.extend(parse_polyline_str(raw_taxi))
        for key in ("walking", "bus", "railway"):
            block = seg.get(key) or {}
            raw = block.get("polyline") or block.get("path") or ""
            points.extend(parse_polyline_str(raw))
        for bl in (seg.get("bus") or {}).get("buslines") or []:
            points.extend(parse_polyline_str(bl.get("polyline") or ""))
    return points


def summarize_transit_segments(route_json: dict) -> tuple[str, str]:
    """从公交综合方案提取人读描述与更细的 mode（subway/transit）。"""
    segs = route_json.get("route", {}).get("transits", [{}])[0].get("segments", [])
    parts: list[str] = []
    has_subway = has_bus = has_taxi = False
    for seg in segs:
        taxi = seg.get("taxi") or {}
        if taxi and int(taxi.get("distance") or 0) > 0:
            has_taxi = True
            parts.append("打车")
        walk = seg.get("walking") or {}
        if int(walk.get("distance") or 0) > 80:
            parts.append("步行")
        for bl in (seg.get("bus") or {}).get("buslines") or []:
            name = (bl.get("name") or "").strip()
            if not name:
                continue
            short = name.split("(")[0].strip()
            if "地铁" in name or bl.get("type") == "地铁线路":
                has_subway = True
                parts.append(short)
            else:
                has_bus = True
                parts.append(short)
        railway = seg.get("railway") or {}
        if railway.get("name"):
            parts.append(str(railway["name"]).split("(")[0].strip())
    desc = " → ".join(parts) if parts else "公交/地铁"
    if has_taxi and (has_subway or has_bus):
        mode = "transit"
        if has_subway:
            desc = f"打车接驳 + {desc}" if "打车" not in desc else desc
    elif has_subway and not has_bus:
        mode = "subway"
    else:
        mode = "transit"
    return desc, mode


def pick_mode(dist_m: float, hint: str, *, prefer_transit: bool = False) -> str:
    if dist_m < 1500 and not prefer_transit:
        return "walking"
    h = (hint or "").lower()
    if "步行" in hint or "walk" in h:
        return "walking"
    if "骑行" in hint or "bike" in h or "bicycling" in h or "ride" in h:
        return "biking"
    if not prefer_transit and ("打车" in hint or "驾车" in hint or "taxi" in h or "drive" in h):
        return "driving"
    if "地铁" in hint or "公交" in hint or "transit" in h or prefer_transit:
        return "transit"
    if dist_m < 4000 and not prefer_transit:
        return "biking"
    if prefer_transit or dist_m < 80000:
        return "transit"
    return "driving"


def amap_direction(
    key: str,
    mode: str,
    origin: tuple[float, float],
    dest: tuple[float, float],
    city: str,
) -> dict[str, Any]:
    # Only compare plausible alternatives when the provider confirms no route.
    distance = haversine_m(origin, dest)
    alternatives = [m for m, limit in (("walking", 1500), ("biking", 4000),
                                        ("transit", 80000), ("driving", math.inf)) if distance < limit]
    for candidate in dict.fromkeys([mode, *alternatives]):
        try:
            return _fetch_direction(key, candidate, origin, dest, city)
        except NoRoute:
            continue
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError, IndexError):
            raise RuntimeError("高德路线字段无效") from None
    raise NoRoute("高德未返回适用的酒店接驳路线")


def _fetch_direction(
    key: str,
    mode: str,
    origin: tuple[float, float],
    dest: tuple[float, float],
    city: str,
) -> dict[str, Any]:
    o = f"{origin[0]},{origin[1]}"
    d = f"{dest[0]},{dest[1]}"
    params = dict(key=key, origin=o, destination=d)
    if mode == "transit":
        url = "https://restapi.amap.com/v3/direction/transit/integrated?" + urllib.parse.urlencode(dict(params, city=city))
        rest = _route_data(url)
        t0 = _first(rest, "transits")
        duration_min = _duration(t0)
        distance_m = int(t0.get("distance", 0))
        path = extract_transit_polyline(rest)
        cost = float(t0.get("cost", 0) or 0)
        transit_desc, transit_mode = summarize_transit_segments(rest)
        return {
            "mode": transit_mode,
            "duration_min": duration_min,
            "distance_m": distance_m,
            "path": path,
            "source": "amap-rest-api",
            "fare_per_person": cost if cost > 0 else None,
            "transit_summary": transit_desc,
        }
    endpoint = {"walking": "v3/direction/walking", "driving": "v3/direction/driving",
                "biking": "v4/direction/bicycling"}[mode]
    url = f"https://restapi.amap.com/{endpoint}?" + urllib.parse.urlencode(params)
    rest = _route_data(url, cycling=mode == "biking")
    p0 = _first(rest, "paths")
    duration_min = _duration(p0)
    distance_m = int(p0.get("distance", 0))
    path = extract_walking_polyline(rest)
    taxi = p0.get("taxi_cost") or rest.get("route", {}).get("taxi_cost")
    fare_fixed = float(taxi) if taxi else 0.0
    return {
        "mode": mode,
        "duration_min": duration_min,
        "distance_m": distance_m,
        "path": path,
        "source": "amap-rest-api",
        "fare_per_person": 0.0,
        "fare_fixed": fare_fixed,
    }


def build_fare(mode: str, party: int, route: dict[str, Any]) -> dict[str, Any] | None:
    if mode == "walking":
        return {
            "min": 0.0, "max": 0.0, "currency": "CNY", "unit": "free", "quantity": 1,
            "total_min": 0.0, "total_max": 0.0, "label": "步行",
            "source": "computed", "source_ref": "零元交通",
        }
    transit = mode in ("transit", "subway", "bus", "metro")
    value = route.get("fare_per_person" if transit else "fare_fixed")
    if (not transit and mode not in ("driving", "taxi") or type(value) not in (int, float)
            or not math.isfinite(value) or value <= 0):
        return None
    count = party if transit else 1
    return dict(min=value, max=value, currency="CNY", unit="per_person" if transit else "fixed",
                quantity=count, total_min=value*count, total_max=value*count,
                label="公交/地铁" if transit else "打车", source="amap-rest-api",
                source_ref="direction/transit cost" if transit else "direction/driving taxi_cost")


def fare_fields(route, party):
    quote = build_fare(route["mode"], party, route)
    return {"fare": quote} if quote else {"fare_pending": True}


def first_skips_morning(pois: list[Any], trip: dict[str, Any], day_num: int) -> bool:
    if not pois:
        return True
    first = pois[0]
    hotel_name = (trip.get("hotel") or {}).get("name")
    if first.get("cat") == "hotel" or (hotel_name and first.get("name") == hotel_name):
        return True
    if day_num != 1:
        return False
    if first.get("cat") == "transport":
        return True
    return bool(_DEPARTURE_RE.search(first.get("name") or ""))


def last_skips_evening(last: dict[str, Any]) -> bool:
    if last.get("cat") == "transport":
        return True
    return bool(_DEPARTURE_RE.search(last.get("name") or ""))


def commute_hint(trip: dict[str, Any], day_num: int) -> str:
    for c in (trip.get("hotel") or {}).get("commute") or []:
        if c.get("day") == day_num:
            return c.get("mode") or ""
    return ""


def leg_description(
    kind: str,
    mode: str,
    duration: int,
    from_name: str,
    to_name: str,
    route: dict[str, Any] | None = None,
) -> str:
    if route and build_fare(mode, 1, route) is None:
        to_name += " · 车费待核，未计入预算"
    summary = (route or {}).get("transit_summary")
    if summary:
        if kind == "morning":
            return f"{summary} 酒店 → {to_name}（约 {duration} 分钟）"
        if kind == "arrival":
            return f"{summary} {from_name} → {to_name}（约 {duration} 分钟）"
        return f"{summary} {from_name} → {to_name}（约 {duration} 分钟）"
    mode_zh = {
        "walking": "步行",
        "transit": "公交/地铁",
        "subway": "地铁",
        "bus": "公交",
        "driving": "打车",
        "biking": "骑行",
    }.get(mode, mode)
    if kind == "morning":
        return f"{mode_zh} 酒店 → {to_name}（约 {duration} 分钟）"
    if kind == "arrival":
        return f"{mode_zh} {from_name} → {to_name}（约 {duration} 分钟）"
    return f"{mode_zh} {from_name} → {to_name}（约 {duration} 分钟）"


def first_is_arrival(pois: list[Any], day_num: int) -> bool:
    if day_num != 1 or not pois:
        return False
    first = pois[0]
    if first.get("cat") == "transport":
        return True
    return bool(_DEPARTURE_RE.search(first.get("name") or ""))


def has_leg(transports: list[Any], from_idx: int, to_idx: int) -> bool:
    return any(
        isinstance(t, dict) and t.get("from_idx") == from_idx and t.get("to_idx") == to_idx
        for t in transports
    )


def finalize_route(
    key: str,
    route: dict[str, Any],
    origin: tuple[float, float],
    dest: tuple[float, float],
    city: str,
) -> dict[str, Any]:
    """Never fill geometry from another travel mode or suppress a service error."""
    if route.get("mode") == "walking" and route.get("duration_min", 0) > 25:
        distance = haversine_m(origin, dest)
        options = ["biking", "transit"] if distance < 4000 else ["transit"]
        for mode in options:
            try:
                return _fetch_direction(key, mode, origin, dest, city)
            except NoRoute:
                continue
            except (ValueError, TypeError, KeyError, AttributeError, OverflowError, IndexError):
                raise RuntimeError("高德路线字段无效") from None
    return route


def repair_hotel_legs(trip: dict[str, Any], key: str) -> int:
    hotel_loc = get_loc(trip.get("hotel"))
    if not hotel_loc:
        return 0
    city = trip.get("city") or ""
    party = trip.get("party_size")
    if type(party) is not int or party < 1:
        raise ValueError("须先确认本次 party_size，无法按默认人数计费")
    fixed = 0
    for day in trip.get("days") or []:
        poi_by_idx_map: dict[int, dict] = {}
        for p in day.get("pois") or []:
            if p.get("idx") is not None:
                poi_by_idx_map[p["idx"]] = p

        for t in day.get("transports") or []:
            if not isinstance(t, dict):
                continue
            if t.get("from_idx") != 0 and t.get("to_idx") != 0:
                continue
            fi, ti = t.get("from_idx"), t.get("to_idx")
            if fi == 0:
                dest_p = poi_by_idx_map.get(ti)
                origin, dest = hotel_loc, get_loc(dest_p)
                kind = "morning"
                to_name = (dest_p or {}).get("name", "")
                from_name = "酒店"
            else:
                src_p = poi_by_idx_map.get(fi)
                origin, dest = get_loc(src_p), hotel_loc
                kind = "evening"
                from_name = (src_p or {}).get("name", "")
                to_name = "酒店"
            if not origin or not dest:
                continue
            bad = (
                not t.get("duration_min")
                or t.get("source") not in ("amap-mcp", "amap-rest-api")
                or (t.get("mode") == "walking" and t.get("duration_min", 0) > 30)
            )
            if not bad:
                continue
            dist = haversine_m(origin, dest)
            hint = commute_hint(trip, day.get("day", 0))
            mode = pick_mode(dist, hint)
            route = finalize_route(key, amap_direction(key, mode, origin, dest, city), origin, dest, city)
            t.pop("fare", None)
            t.pop("fare_pending", None)
            t.update({
                "mode": route["mode"],
                "duration_min": route["duration_min"],
                "description": leg_description(kind, route["mode"], route["duration_min"], from_name, to_name, route),
                "distance_m": route["distance_m"],
                "path": route["path"],
                "source": route["source"],
                **fare_fields(route, party),
            })
            fixed += 1
    return fixed


def add_legs(trip: dict[str, Any], key: str) -> int:
    hotel = trip.get("hotel") or {}
    hotel_loc = get_loc(hotel)
    if not hotel_loc:
        raise SystemExit("trip.hotel 缺坐标")
    city = trip.get("city") or ""
    party = trip.get("party_size")
    if type(party) is not int or party < 1:
        raise ValueError("须先确认本次 party_size，无法按默认人数计费")
    added = 0

    for day in trip.get("days") or []:
        pois = day.get("pois") or []
        if not pois:
            continue
        day_num = day.get("day", 0)
        transports: list[Any] = list(day.get("transports") or [])
        first, last = pois[0], pois[-1]
        fi, li = first.get("idx"), last.get("idx")
        first_loc = get_loc(first)
        last_loc = get_loc(last)
        hint = commute_hint(trip, day_num)

        if first_is_arrival(pois, day_num) and fi is not None and first_loc and not has_leg(transports, fi, 0):
            dist = haversine_m(first_loc, hotel_loc)
            mode = pick_mode(dist, hint, prefer_transit=True)
            route = finalize_route(key, amap_direction(key, mode, first_loc, hotel_loc, city), first_loc, hotel_loc, city)
            transports.insert(0, {
                "from_idx": fi,
                "to_idx": 0,
                "mode": route["mode"],
                "duration_min": route["duration_min"],
                "description": leg_description(
                    "arrival", route["mode"], route["duration_min"], first.get("name", ""), "酒店", route,
                ),
                "distance_m": route["distance_m"],
                "path": route["path"],
                "source": route["source"],
                **fare_fields(route, party),
            })
            added += 1

        if not first_skips_morning(pois, trip, day_num) and fi is not None and first_loc and not has_leg(transports, 0, fi):
            dist = haversine_m(hotel_loc, first_loc)
            mode = pick_mode(dist, hint)
            route = finalize_route(key, amap_direction(key, mode, hotel_loc, first_loc, city), hotel_loc, first_loc, city)
            transports.insert(0, {
                "from_idx": 0,
                "to_idx": fi,
                "mode": route["mode"],
                "duration_min": route["duration_min"],
                "description": leg_description("morning", route["mode"], route["duration_min"], "酒店", first.get("name", ""), route),
                "distance_m": route["distance_m"],
                "path": route["path"],
                "source": route["source"],
                **fare_fields(route, party),
            })
            added += 1

        if not last_skips_evening(last) and li is not None and last_loc and not has_leg(transports, li, 0):
            dist = haversine_m(last_loc, hotel_loc)
            mode = pick_mode(dist, hint)
            route = finalize_route(key, amap_direction(key, mode, last_loc, hotel_loc, city), last_loc, hotel_loc, city)
            transports.append({
                "from_idx": li,
                "to_idx": 0,
                "mode": route["mode"],
                "duration_min": route["duration_min"],
                "description": leg_description("evening", route["mode"], route["duration_min"], last.get("name", ""), "酒店", route),
                "distance_m": route["distance_m"],
                "path": route["path"],
                "source": route["source"],
                **fare_fields(route, party),
            })
            added += 1

        day["transports"] = transports

    return added


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("trip_json", type=Path)
    ap.add_argument("--in-place", action="store_true")
    ap.add_argument("-o", "--output", type=Path)
    ap.add_argument("--repair", action="store_true", help="修复已有酒店段 path/时长")
    args = ap.parse_args()
    if args.in_place and args.output:
        ap.error("--in-place 与 --output 不能同时使用")
    if not args.in_place and not args.output:
        ap.error("请明确指定 --in-place 或 --output；脚本不会默认覆盖输入文件")
    key = load_amap_key()
    trip = json.loads(args.trip_json.read_text(encoding="utf-8"))
    try:
        n = add_legs(trip, key)
        if args.repair:
            n += repair_hotel_legs(trip, key)
    except (RuntimeError, ValueError) as exc:
        ap.error(str(exc) if isinstance(exc, RuntimeError) else "请核对人数、坐标与接驳字段")
    out = args.trip_json if args.in_place else args.output
    assert out is not None
    out.write_text(json.dumps(trip, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"✅ {args.trip_json.name}: 新增 {n} 段酒店通勤 → {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
