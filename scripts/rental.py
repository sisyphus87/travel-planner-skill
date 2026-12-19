#!/usr/bin/env python3
"""Search nearby car rental locations using AMap and verify selected itinerary stops."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta
import http.client
import json
import math
import re
from urllib.parse import quote, urlencode
from urllib.error import HTTPError

if __package__:
    from . import ota
else:
    import ota

BRANDS = ("神州租车", "一嗨租车", "哈啰租车")
EXCLUDED = re.compile("自行车|单车|电动车租赁|助力车|换电|维修|充电站|已关闭|暂停营业|歇业|已搬迁|已停业")


def point(value):
    lng, lat = map(float, value.split(","))
    if not (73 <= lng <= 136 and 3 <= lat <= 54):
        raise ValueError("请使用高德经度,纬度")
    return f"{lng:.6f},{lat:.6f}"


def distance_m(origin, dest):
    x, y = map(math.radians, map(float, origin.split(",")))
    u, v = map(math.radians, map(float, dest.split(",")))
    h = math.sin((v-y)/2)**2 + math.cos(y)*math.cos(v)*math.sin((u-x)/2)**2
    return round(12742000 * math.asin(math.sqrt(h)))


def candidates(pois, brand, origin, radius):
    rows, seen = [], set()
    for poi in pois:
        if not isinstance(poi, dict):
            continue
        name = poi.get("name")
        if not isinstance(name, str) or brand not in name or EXCLUDED.search(name):
            continue
        try:
            location = point(poi["location"])
        except (ValueError, TypeError, AttributeError, KeyError):
            continue
        distance = distance_m(origin, location)
        key = (name, location)
        pid = poi.get("id")
        if distance > radius or key in seen or (isinstance(pid, str) and pid in seen):
            continue
        seen.add(key)
        row = dict(name=name, location=location, straight_line_m=distance,
                   navigation=f"https://uri.amap.com/navigation?to={location},{quote(name,safe='')}&mode=car&coordinate=gaode&callnative=1")
        if isinstance(pid, str) and pid:
            row["id"] = pid
            seen.add(pid)
        for field in ("cityname", "adname", "address"):
            if isinstance(poi.get(field), str) and poi[field]:
                row[field] = poi[field]
        rows.append(row)
    return sorted(rows, key=lambda r: r["straight_line_m"])


def _api_status(code):
    reason = ota.amap_error(code)
    return "authorization" if reason in ("reauthorize", "access_denied") else reason


def nearby(key, location, radius=5000, brands=BRANDS, limit=3):
    origin = point(location)
    if not key or not 1 <= radius <= 50000 or not 1 <= limit <= 20:
        raise ValueError("请检查高德凭据、半径或数量")
    report = dict(source="amap-rest-api", checked_at=datetime.now(ota.CHINA).isoformat(timespec="seconds"),
                  origin=origin, radius_m=radius, results=[],
                  note="仅列高德首批附近候选。直线距离仅供初筛，需核实交车地点、营业时间、接驳和还车规则。")
    stop = False
    for brand in dict.fromkeys(brands):
        if brand not in BRANDS:
            raise ValueError("未知品牌")
        entry = dict(brand=brand, status="skipped", rows=[])
        report["results"].append(entry)
        if stop:
            continue
        params = urlencode(dict(key=key, location=origin, keywords=brand, radius=radius,
                                sortrule="distance", offset=20))
        try:
            raw = ota.request("https://restapi.amap.com/v3/place/around?" + params, timeout=15)
            code = str(raw.get("infocode"))
            if raw.get("status") != "1" or code != "10000":
                entry["status"] = _api_status(code)
                stop = True
                continue
            if not isinstance(raw.get("pois"), list):
                raise ValueError()
            rows = candidates(raw["pois"], brand, origin, radius)
            entry.update(status="ok" if rows else "empty", rows=rows[:limit])
        except HTTPError as exc:
            entry["status"] = _api_status(exc.code)
            stop = True
        except (OSError, http.client.HTTPException, ValueError, AttributeError, TypeError):
            entry["status"] = "request_failed"
            stop = True
    return report


def check_rentals(trip, plan):
    try:
        return _check(trip, plan)
    except (KeyError, TypeError, AttributeError, ValueError, OverflowError):
        return ["请核对租车段编号、时刻、网点名称、坐标和驾驶区间"]


def _check(trip, plan):
    choices = plan.get("rental_choices", [])
    events, drives = {}, []
    for day in trip.get("days", []):
        for poi in day.get("pois", []):
            if "rental_id" not in poi and "rental_event" not in poi:
                continue
            key = (poi["rental_id"], poi["rental_event"])
            if key in events or key[1] not in ("pickup", "return") or poi.get("price") is not None:
                return ["取还车节点重复、类型错误或仍带租车费用"]
            events[key] = (day["date"]+" "+poi["time"], poi)
        for leg in day.get("transports", []):
            if "rental_id" in leg:
                drives.append((day, leg))
    budget = trip.get("budget_summary") or {}
    if "rental" in (budget.get("by_category") or {}):
        return ["请从预算移除旧租车费用并重新汇总"]
    if not choices and not events and not drives:
        return []
    if not choices or not isinstance(choices, list):
        return ["请先确认取还网点，或清理已取消的租车安排"]
    if (budget.get("total_min") is None or
            not re.search("不含.{0,12}租车|租车.{0,12}未计", str(budget.get("disclaimer", "")))):
        return ["预算须注明不含租车及自驾费用"]
    extras = list(trip.get("prebook") or [])
    for day in trip["days"]:
        for poi in day["pois"]:
            extras.extend(poi.get("slot_costs") or [])
    for line in extras:
        price = line.get("price")
        if price is None:
            continue
        label = " ".join(str(v or "") for v in (line.get("item"), line.get("label"), price.get("label")))
        if line.get("rental_id") or price.get("rental_id") or re.search("(?<!出)租车|自驾租金|车辆租赁", label):
            return ["请移除清单或分段费用中的租车价格"]
    windows = {}
    for s in choices:
        rid = s["id"]
        if not isinstance(rid, str) or not rid.strip() or rid in windows:
            return ["租车段编号无效或重复"]
        if s.get("basis") not in ("selected", "specified", "delegated", "booked"):
            return ["租车方案尚未确认"]
        brands = [next((brand for brand in BRANDS if name.startswith(brand)), None)
                  for name in (s["pickup_store"], s["return_store"])]
        if all(brands) and brands[0] != brands[1]:
            return ["取还网点品牌不一致，请核实同一租车公司的可还门店"]
        for action, field in (("pickup","pickup"), ("return","dropoff")):
            moment, poi = events.pop((rid, action))
            name = s[action+"_store"]
            if (not name.strip() or name not in poi["name"] or moment != s[field] or
                    point(s[action+"_location"]) != point(f'{poi["lng"]},{poi["lat"]}')):
                return ["取还时刻或网点有变，请更新选择并重查路线和接驳"]
        start, end = (datetime.strptime(s[k], "%Y-%m-%d %H:%M") for k in ("pickup", "dropoff"))
        if start >= end or any(start < b and a < end for a,b in windows.values()):
            return ["租车时段倒置或重叠"]
        windows[rid] = (start, end)
    if events or {leg["rental_id"] for _,leg in drives} != set(windows):
        return ["取还节点、驾驶路段和已选租车段不一致"]
    for day, leg in drives:
        start, end = windows[leg["rental_id"]]
        points = {p["idx"]:p for p in day["pois"]}
        def when(idx, leaving):
            if idx == 0:
                return datetime.strptime(day["date"]+(" 00:00" if leaving else " 23:59"), "%Y-%m-%d %H:%M")
            p = points[idx]
            t = datetime.strptime(day["date"]+" "+p["time"], "%Y-%m-%d %H:%M")
            return t + timedelta(minutes=p["duration_min"]) if leaving else t
        left, right = when(leg["from_idx"], True), when(leg["to_idx"], False)
        if (leg.get("mode") != "driving" or leg.get("fare") is not None or
                not start <= left < left+timedelta(minutes=leg["duration_min"]) <= right <= end):
            return ["请核对驾驶区间和取还缓冲，自驾段不填车费"]
    return []


def main():
    parser = argparse.ArgumentParser(description="按高德坐标查附近汽车租赁网点，距离仅供初筛")
    parser.add_argument("--location", required=True, help="高德经度,纬度")
    parser.add_argument("--radius", type=int, default=5000, help="半径，单位米，最大 50000")
    parser.add_argument("--limit", type=int, default=3, help="每品牌最多列出多少处，1 至 20")
    parser.add_argument("--brand", action="append", choices=BRANDS, help="可重复指定，默认查三家")
    args = parser.parse_args()
    try:
        result = nearby(ota.credentials()["amap"], args.location, args.radius, args.brand or BRANDS, args.limit)
    except (ValueError, OSError):
        parser.error("检查经纬度、搜索范围和高德授权。可运行 python3 scripts/preflight.py --only amap")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(any(r["status"] not in ("ok","empty") for r in result["results"]))


if __name__ == "__main__":
    raise SystemExit(main())
