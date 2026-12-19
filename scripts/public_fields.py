"""Allow only traveller-facing object fields, including inside lists and alternative days."""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import re

# The documented schema describes normal data. Explicit additions cover fields still
# used by the renderers and old roadbooks. Unlisted objects never inherit root keys.
EXTRA = {
    "trip": "$schema n_days trip_slug trip_center travel_mode travel_advice benchmarks route_code route_summary "
            "hotels draft demo private example deleted",
    "day": "adcode weekday party_size region_flex zoom after_split split_ride rail_window meals weather_emoji weather_areas weather_id",
    "poi": "cat type tags checked_at group_count nav_name place_name next_mode note slot_costs source source_ref "
           "why xhs_query xhs_url amap_uri adcode depart_time arrival_time service_no buffer_min fare links",
    "transport": "description mode_label distance_m distance_km navigation_min window_min path links map_tolls "
                 "taxi_reference note checked_at amap_duration_min group_ids group_id fare_pending",
    "price": "cost_id excluded shared user_editable label",
    "prebook": "group choice use_date category title check_date poi_idx poi_name visit_date variant_id "
               "service_no legs arrival_day arrival_idx arrival_time buffer_min advance_required direction",
    "leg": "day poi_idx poi_name arrival_name service_no depart_time arrival_day arrival_idx arrival_time buffer_min mode source source_ref checked_at",
    "hotel": "name address amap_uri commute lat lng location lon nights price why city in out note checked_at source source_ref",
    "commute": "day duration_min mode region",
    "meals": "breakfast lunch dinner snack brunch supper",
    "meal": "main alt alt1 alt2 note self_arranged",
    "store": "name city lat lng lon location note why source source_ref checked_at price anchor_idx poi_idx area_only "
             "amap_uri dish specialty area hours per_person queue",
    "slot": "attach label price",
    "point": "adcode center label location name",
    "link": "title date site label url amap_navi poi_idx",
    "links": "amap_navi amap_route amap_search",
    "recheck": "alert_status",
    "rail_window": "from_idx label to_idx",
    "split_ride": "allow arrive checked_at depart description dest earliest note site title url",
    "benchmark": "checked_at day group idx note place title",
    "weather_area": "area idx label official",
    "budget": "by_category phase_amounts currency disclaimer max min note per_person_max per_person_min scope source "
              "total_max total_min unit checked_at quantity source_ref",
    "categories": "flights train trains rail food hotel hotels tickets transport_local transport traffic "
                  "meals shopping other optional rental accommodation activities guides equipment transport_crosscity",
    "subtotal": "label min max note nights total_min total_max currency",
}
CHILD = {
    "trip": dict(days="day", prebook="prebook", food_guide="food", food_readings="foodReading", hotel="hotel", hotels="hotel",
                 source_coverage="sourceCoverage", safety_notes="safetyNote", rechecks="recheck",
                 budget_summary="budget", benchmarks="benchmark"),
    "day": dict(variants="day", pois="poi", transports="transport", meals="meals", guide="guide",
                plan_b="planB", safety_notes="safetyNote", weather_points="point", weather_links="link",
                weather_areas="weather_area", references="link", rail_window="rail_window",
                split_ride="split_ride", hotel_names="stays"),
    "foodReading": dict(reading="reading"),
    "hike": dict(bulu="bulu", reference="bulu"),
    "poi": dict(hike="hike", ride="hike", price="price", fare="price", reading="reading", slot_costs="slot", waypoints="point", links="links"),
    "hotel": dict(price="price", commute="commute"),
    "transport": dict(fare="price", links="links"),
    "prebook": dict(price="price", legs="leg"),
    "guide": dict(links="link"),
    "store": dict(price="price"),
    "slot": dict(price="price"),
    "budget": dict(by_category="categories", phase_amounts="phase"),
    "meals": {key:"meal" for key in EXTRA["meals"].split()},
    "meal": {key:"store" for key in ("main","alt","alt1","alt2")},
    "categories": {key:"subtotal" for key in EXTRA["categories"].split()},
}


@lru_cache(maxsize=1)
def fields():
    schema = json.loads((Path(__file__).resolve().parents[1]/"references/trip-schema.json").read_text(encoding="utf-8"))
    types = {"trip":schema, **schema["$defs"]}
    return {kind:set(types.get(kind, {}).get("properties", {})) | set(EXTRA.get(kind, "").split())
            for kind in types.keys() | EXTRA.keys()}


def check_public_fields(trip):
    allowed = fields()

    def walk(value, kind, path):
        if isinstance(value, list):
            for i, child in enumerate(value):
                walk(child, kind, f"{path}[{i}]")
        elif isinstance(value, dict):
            if kind == "phase":
                for k,v in value.items():
                    if not re.fullmatch(r"[一二两三四五六七八九十百0-9]+人",k):
                        raise ValueError(f"{path} 只能按人数分组")
                    walk(v,"subtotal",path+"."+k)
                return
            if kind == "stays":
                if not all(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}", k) and
                           isinstance(v,str) and v in hotels for k,v in value.items()):
                    raise ValueError(f"{path} 须按分组引用本次公开酒店名称")
                return
            if kind not in allowed:
                raise ValueError(f"{path} 不接受额外对象")
            for key, child in value.items():
                if key not in allowed[kind]:
                    raise ValueError(f"{path}.{key} 不在公开字段清单内，请移入本机工作文件或核对字段")
                if kind == "trip" and key == "deleted":
                    continue  # page_data drops the legacy log before embedding it.
                walk(child, CHILD.get(kind, {}).get(key), path+"."+key)

    hotels = {h.get("name") for h in trip.get("hotels", []) if isinstance(h,dict)}
    walk(trip, "trip", "trip")
