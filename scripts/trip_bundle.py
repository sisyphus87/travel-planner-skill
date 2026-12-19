"""Paired first/final guides. Private decisions never enter a generated page."""
from __future__ import annotations

from datetime import date, timedelta
from html import escape
from itertools import combinations, product
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from check_plan import party_paths, public_only, weather_id, check_public_fields
from render_checklist import day_options
from hiking import check_outdoor_link
from validate import V10_BAD_SOURCES, _valid_price_field, check_core_research
from style_guide import ASSETS, design_css

CATEGORIES = {"交通", "住宿", "租车", "预约", "玩法"}
EVENTS = {"起售", "预约", "复核", "装备", "天气"}
RESERVED = {"__proto__", "constructor", "prototype"}


def expect(ok, msg):
    if not ok:
        raise ValueError(msg)


def obj(d, required, optional=""):
    need = set(required.split())
    expect(isinstance(d, dict) and need <= d.keys() <= need | set(optional.split()),
           "准备页字段缺失或包含未允许的私有字段，核对 "+required)


def seq(entries, name, allow_empty=True):
    expect(isinstance(entries, list) and (entries or allow_empty), name+" 应为列表")
    return entries


def plain(s, name="文字", limit=1600):
    expect(isinstance(s, str) and s.strip() and len(s) <= limit and "\x00" not in s, name+" 缺失或过长")
    return s


def ident(s):
    expect(re.fullmatch(r"[A-Za-z0-9][a-zA-Z0-9_.-]{0,63}", plain(s, "标识")) and s not in RESERVED,
           "请使用稳定的英数短标识")
    return s


def unique(items):
    expect(all(isinstance(g, dict) and "id" in g for g in items), "项目需要标识")
    ids = [ident(g["id"]) for g in items]
    expect(len(ids) == len(set(ids)), "标识重复")
    return ids


def https(url):
    p = urlsplit(plain(url))
    expect(p.scheme == "https" and p.hostname and not p.username and not p.password and
           not re.search(r'[\s<>"\\]', url), "准备页只接受公开的 HTTPS 入口")
    check_outdoor_link(url)


def validate_prep(trip, prep):
    public_only(prep)
    obj(prep, "trip_id revision title as_of intro groups events packing questions", "cost_note")
    expect(prep["trip_id"] == ident(trip["trip_id"]) and prep["revision"] == ident(trip["revision"]),
           "准备页与行程标识或版本不一致")
    for field in ("title", "intro", "cost_note"):
        if field in prep:
            plain(prep[field], field)
    start, end = (date.fromisoformat(trip["days"][i]["date"]) for i in (0, -1))
    date.fromisoformat(prep["as_of"])
    groups = seq(prep["groups"], "groups")
    choices = {}

    def conditions(d):
        rule = d.get("when", {})
        expect(isinstance(rule, dict), "when 应为选择条件")
        for key, options in rule.items():
            valid = [ident(v) for v in seq(options, "when", False)]
            expect(key in choices and len(set(valid)) == len(valid) and set(valid) <= choices[key],
                   "条件引用了未定义或靠后的方案")

    unique(groups)
    by_id = {g["id"]:g for g in groups}
    for g in groups:
        obj(g, "id category title use_date detail options preferred", "when end_date branch")
        conditions(g)
        expect(type(g.get("branch", False)) is bool, "branch 应为布尔值")
        if g.get("branch"):
            expect(not g.get("when") and g["category"] in {"玩法", "交通"}, "可切换方案只用无条件的玩法或交通组")
        expect(g["category"] in CATEGORIES, "请核对准备分类")
        plain(g["title"])
        plain(g["detail"])
        use = date.fromisoformat(g["use_date"])
        expect(start <= use <= end, "准备事项日期超出行程")
        if "end_date" in g:
            expect(use < date.fromisoformat(g["end_date"]) <= end + timedelta(days=1), "结束日须晚于起始日")
        opts = seq(g["options"], "options", False)
        choices[g["id"]] = set(unique(opts))
        expect(g["preferred"] in choices[g["id"]], "试算方案缺失")
        for o in opts:
            obj(o, "id title detail", "source url low high lookup service_no prep_only route")
            if "prep_only" in o:
                expect(g.get("branch") and type(o["prep_only"]) is bool, "prep_only 仅用于分支组，须为布尔值")
                expect(not o["prep_only"] or g["preferred"] != o["id"], "仅准备页的选项不能作为路书默认项")
            if "route" in o:
                stops = seq(o["route"], "route")
                expect(g["category"] == "交通" and len(stops) >= 2 and
                       all(plain(s, "站名", 80) == s.strip() for s in stops), "交通路径至少含起终点")
                expect(plain(o["title"]).split(" · ", 1)[0] == "-".join(stops), "交通标题须按顺序列出路径")
            if "service_no" in o:
                plain(o["service_no"], "班次", 120)
            plain(o["title"])
            plain(o["detail"])
            if "lookup" in o:
                plain(o["lookup"], "核价关键词", 120)
            if "source" in o:
                plain(o["source"])
            if "url" in o:
                https(o["url"])
            if "low" in o or "high" in o:
                lo, hi = o.get("low"), o.get("high", o.get("low"))
                expect(type(lo) is int and type(hi) is int and 0 <= lo <= hi <= 999999999,
                       "报价使用整组人民币分，缺价留空")
                source = o.get("source", "").strip().lower()
                demo = trip.get("example") is True and source == "演示价"
                expect(g["category"] != "租车" and source not in V10_BAD_SOURCES and
                       (demo or not re.search(r"演示|示例价|虚构|模拟价|demo[- ]?estimate|ai-guess|note-derived",source)),
                       "租车不估价，其他报价须有真实来源")
        if g.get("branch"):
            expect(sum(not o.get("prep_only") for o in opts) >= 2, "路书切换至少保留两项")
            if g["category"] == "交通" and any("route" in o or o.get("prep_only") for o in opts):
                expect(all("route" in o for o in opts), "同组交通方案须全部填写路径")
    events = seq(prep["events"], "events")
    unique(events)
    for ev in events:
        obj(ev, "id type date title detail source", "time use_date lead_days url when group leg_index")
        conditions(ev)
        for key in ("title", "source", "detail"):
            plain(ev[key])
        moment = date.fromisoformat(ev["date"])
        expect(moment <= end and ev["type"] in EVENTS, "日期或复核类型无效")
        if "url" in ev:
            https(ev["url"])
        if "time" in ev:
            expect(re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", ev["time"]), "时间请用 24 小时制")
        if "group" in ev:
            expect(ev["group"] in choices, "日历引用不存在的事项")
            group = by_id[ev["group"]]
            for k, values in group.get("when",{}).items():
                expect(set(values).intersection(ev.get("when",{}).get(k,values)),
                       f"提醒 {ev['id']} 与关联事项的适用方案冲突")
        if ev["type"] == "起售":
            expect("group" in ev, "起售提醒须关联准备事项")
        if "leg_index" in ev:
            expect(type(ev["leg_index"]) is int and ev["leg_index"] > 0 and
                   "use_date" in ev and "group" in ev and group["category"] == "交通",
                   "分段提醒需要交通事项、使用日和从 1 开始的段号")
        if "lead_days" in ev or "use_date" in ev or ev["type"] == "起售":
            expect("use_date" in ev and "lead_days" in ev, "放票提醒需要使用日与提前天数")
            use = date.fromisoformat(ev["use_date"])
            expect(start <= use <= end and type(ev.get("lead_days")) is int and
                   ev["lead_days"] == (use-moment).days >= 0, "提前天数和实际使用日不符")
            if "group" in ev:
                g = by_id[ev["group"]]
                expect(g["use_date"] <= ev["use_date"] <= g.get("end_date",g["use_date"]),
                       f"提醒 {ev['id']} 的使用日与关联事项不符")
    for k in ("packing", "questions"):
        unique(seq(prep[k], k))
        for row in prep[k]:
            obj(row, "id title "+("items" if k == "packing" else "detail"),
                "when" if k == "packing" else "when required")
            if "required" in row:
                expect(type(row["required"]) is bool, "问题 required 必须是布尔值")
            conditions(row)
            plain(row["title"])
            if k == "packing":
                items = seq(row["items"], "items", False)
                unique(items)
                for item in items:
                    obj(item, "id text")
                    plain(item["text"])
            else:
                plain(row["detail"])
    check_departures(trip, by_id, events)
    return choices


def check_departures(trip, groups, events):
    """Sales follow actual boarding dates. Drafts without a timetable can keep a group-level reminder."""
    dates = [day["date"] for day in trip["days"]]
    schedules = {}
    for ticket in seq(trip.get("prebook", []), "prebook"):
        expect(isinstance(ticket,dict), "预订须逐项填写")
        key = ticket.get("group")
        if not key or groups.get(key,{}).get("category") != "交通":
            continue
        if "legs" not in ticket and "service_no" not in ticket:
            continue
        group = groups[key]
        times = []
        arrival = 1
        legs = seq(ticket.get("legs", [ticket]), "legs", False)
        for leg in legs:
            expect(isinstance(leg,dict), "交通分段须为对象")
            day = leg.get("day")
            end = leg.get("arrival_day",day)
            expect(type(day) is int and type(end) is int and arrival <= day <= end <= len(dates),
                   f"交通 {key} 分段日期越界或顺序错误")
            use = dates[day-1]
            expect(group["use_date"] <= use <= group.get("end_date",group["use_date"]),
                   f"交通 {key} 分段乘车日与准备事项不符")
            arrival = end
            times.append(use)
        expect(ticket.get("day", legs[0]["day"]) == legs[0]["day"],
               f"交通 {key} 首段与预订日期不符")
        schedules.setdefault(key,[]).append((ticket.get("choice"),times))

    for event in events:
        if event["type"] != "起售" and "leg_index" not in event:
            continue
        key = event["group"]
        scope = event.get("when",{}).get(key)
        candidates = [days for choice,days in schedules.get(key,[]) if not scope or choice is None or choice in scope]
        leg = event.get("leg_index")
        if leg is not None:
            expect(candidates and all(leg <= len(ds) and ds[leg-1] == event["use_date"] for ds in candidates),
                   f"提醒 {event['id']} 的段号或乘车日不符，请核对适用方案")
        elif candidates:
            expect(all(event["use_date"] in ds for ds in candidates),
                   f"提醒 {event['id']} 的使用日与实际分段不符，请核对适用方案")


def check_bookings(trip, groups, plan):
    """Tie claims to private evidence, without including the evidence in either page."""
    proofs = plan.get("bookings") or []
    seen = set()
    for b in seq(trip.get("prebook", []), "prebook"):
        expect(isinstance(b,dict), "预订须逐项填写")
        key = b.get("group")
        booked = b.get("status") == "booked"
        if not booked and key is None:
            continue  # Unlinked legacy reminders confer no booking state.
        g = groups.get(key)
        expect(g and g["category"] != "玩法", "预订缺少有效的准备事项编号 group")
        ids = {o["id"] for o in g["options"]}
        if booked or "choice" in b:
            expect(b.get("choice") in ids, f"预订 {key} 的选择不匹配")
        legs = seq(b["legs"], "legs", False) if "legs" in b else [b]
        expect(all(isinstance(leg,dict) for leg in legs), "请逐段填写预订信息")
        first = legs[0]
        day = first.get("day", b.get("day"))
        if day is not None:
            expect(type(day) is int and 1 <= day <= len(trip["days"]), "预订日序越界")
        use = trip["days"][day-1]["date"] if day else b.get("visit_date") or b.get("use_date") or g["use_date"]
        expect(g["use_date"] <= use <= g.get("end_date",g["use_date"]) and
               all(b.get(k,use)==use for k in ("visit_date","use_date")), f"预订 {key} 使用日不符")
        if not booked:
            continue
        identity = (key,b["choice"],use)
        matches = [r for r in seq(proofs,"bookings") if isinstance(r,dict) and
                   (r.get("group"),r.get("choice"),r.get("use_date")) == identity]
        expect(identity not in seen and len(matches)==1, f"已订 {key} 须逐笔匹配唯一的本机预订依据")
        seen.add(identity)
        proof = matches[0]
        plain(proof.get("evidence"), "核对依据")
        option = next(o for o in g["options"] if o["id"] == b["choice"])
        expect(not option.get("prep_only"), "仅准备页的预订须先补齐路书行程")
        if option.get("service_no"):
            expect(first.get("service_no")==option["service_no"], f"已订 {key} 与选择的班次不一致")
        if b.get("legs") or b.get("service_no"):
            services = [leg.get("service_no") for leg in legs]
            expect(all(services) and proof.get("service_nos")==services, f"已订 {key} 的分段班次与凭据不符")


def validate_bundle(trip, prep, plan):
    """Check both editions. Final still requires the original decision and route guards."""
    public_only(trip)
    check_public_fields(trip)
    expect(trip.get("edition") in ("initial", "final"), "配套行程必须明确 initial 或 final")
    expect(plan.get("kind") == "private_plan" and plan.get("trip_id") == trip["trip_id"],
           "工作文件与本次行程不符")
    expect(not trip.get("checklist"), "行前不再使用全局 checklist")
    for key in ("trip_name", "city", "date_range"):
        plain(trip.get(key), key)
    expect(type(trip.get("party_size")) is int and trip["party_size"] > 0, "出行人数须为正整数")
    days = seq(trip["days"], "days", False)
    choices = validate_prep(trip, prep)
    check_core_research(trip, plan)
    start = date.fromisoformat(days[0]["date"])
    groups = {g["id"]: g for g in prep["groups"]}
    used_branches = set()
    for i, day in enumerate(days, 1):
        d = (start + timedelta(days=i-1)).isoformat()
        if "variants" in day:
            seq(day["variants"], "variants", False)
        options = day_options(day)
        if len(options) > 1:
            group = groups.get(day.get("choice_id"))
            expect(group and group.get("branch") is True and group["category"] in {"玩法", "交通"} and not group.get("when"),
                   "单日方案需要关联稳定的准备页选择组")
            expect(group["use_date"] <= d <= group.get("end_date", group["use_date"]),
                   "单日切换方案不在对应选择日期内")
            used_branches.add(group["id"])
            visible = {o["id"]: o for o in group["options"] if not o.get("prep_only")}
            keys = [ident(opt.get("variant_id")) for opt in options]
            expect(len(keys) == len(set(keys)) and set(keys) == set(visible) and
                   keys[0] == group["preferred"], "日方案与准备页选项或默认顺序不符")
            for opt in options:
                plain(opt["variant_label"])
                item = visible[opt["variant_id"]]
                if "route" in item:
                    expect(opt["variant_label"] == item["title"], "路书与准备页的交通路径标题不一致")
                expect(opt["choice_id"] == group["id"] and (opt is day or "variants" not in opt),
                       "日方案分组不一致或有嵌套")
                if trip.get("weather_endpoint"):
                    expect(weather_id(day) == weather_id(opt), "代理天气需覆盖所有方案且代表点一致")
        else:
            expect("variant_id" not in day and "choice_id" not in day, "孤立的单日方案标识")
        for opt in options:
            expect(type(opt["day"]) is int and opt["day"] == i and opt["date"] == d, "日序、日期或方案不连续")
            plain(opt["region"])
            if "theme" in opt:
                plain(opt["theme"])
            weather_id(opt)
            for station in seq(opt.get("weather_links", []), "weather_links"):
                obj(station, "label url")
                plain(station["label"])
                expect(re.fullmatch(r"https://www\.nmc\.cn/publish/forecast/[A-Z]{3}/[a-z0-9_-]+\.html",
                                    station["url"]), "城市预报使用中央气象台已核实的公开页面")
            expect(not opt.get("checklist"), "请把预约和特殊随身物品分别填入 reservations 和 carry")
            for k in ("reservations", "carry"):
                items = seq(opt.get(k, []), k)
                for item in items:
                    plain(item, k, 134)
                    expect(not re.search(r"打卡|到车站|到达车站|游览|吃午餐|参观完|发车|集合出发", item),
                           "日常行动只保留预约购票及特别携带物")
            if "reservation_groups" in opt:
                links = seq(opt["reservation_groups"], "reservation_groups")
                expect(len(links)==len(opt.get("reservations", [])), "每日预订与准备页关联数不符")
                for link in links:
                    expect(all(k in choices and groups[k]["category"] != "玩法" for k in seq(link, "预订关联")),
                           "每日预订没有对应准备项")
            pois = seq(opt["pois"], "pois", False)
            for n, p in enumerate(pois, 1):
                plain(p["name"])
                plain(p["time"])
                expect(type(p["idx"]) is int and p["idx"] == n, "站点编号必须连续")
                point = p.get("location")
                if any(coord in p for coord in ("lng", "lon", "lat")):
                    pair = [p.get("lng", p.get("lon")), p.get("lat")]
                    expect(point is None or point == pair, "同一站点的两组坐标不一致")
                    point = pair
                expect((p.get("site_only") is True and point is None) or
                       (not p.get("site_only") and isinstance(point, list) and len(point) == 2
                        and all(type(v) in (int, float) for v in point)
                        and 73 <= point[0] <= 136 and 3 <= point[1] <= 54),
                       "请核对地图坐标或标明仅现场引导")
                for v in seq(p.get("waypoints", []), "waypoints"):
                    obj(v, "name location", "adcode")
                    plain(v["name"])
                    loc = v["location"]
                    expect(point and isinstance(loc,list) and len(loc)==2 and
                           all(type(x) in (int,float) for x in loc) and 73 <= loc[0] <= 136 and
                           3 <= loc[1] <= 54, "附加站点坐标无效")
            party_paths(opt)
            for leg in opt.get("transports", []):
                expect(all(type(leg[k]) is int and 0 <= leg[k] <= len(pois) for k in ("from_idx", "to_idx"))
                       and leg["from_idx"] != leg["to_idx"], "行程分段引用越界")
    expect(used_branches == {k for k, g in groups.items() if g.get("branch")}, "准备页有未关联的行程切换项")
    check_bookings(trip,groups,plan)
    if trip["edition"] == "final":
        # Only the current itinerary and confirmed bookings identify a branch. Never treat
        # a suggested option as consent or let an unused alternative demand an answer.
        current = {d["choice_id"]: d["variant_id"] for d in days if d.get("choice_id")}
        current.update({b["group"]: b["choice"] for b in trip.get("prebook", [])
                        if b.get("status") == "booked" and b.get("group")})

        def applies(record):
            return all(current.get(key) in valid and applies(groups[key])
                       for key,valid in record.get("when", {}).items())

        expect(not any(q.get("required") and applies(q) for q in prep["questions"]),
               "终版须处理或移除当前方案尚待决定的关键问题")
    if trip["edition"] == "initial":
        def check_prices(value):
            if isinstance(value, list):
                for item in value:
                    check_prices(item)
            elif isinstance(value, dict):
                for k,v in value.items():
                    if k in ("price","fare") and v is not None:
                        error = _valid_price_field(v,k)
                        expect(not error,error)
                    elif k != "deleted":
                        check_prices(v)
        check_prices(trip)
    active = json.dumps([trip, prep], ensure_ascii=False)
    expect(not any(s and s in active for s in plan.get("retired_names", [])), "取消项目仍在生效")
    return choices


def other_routes(trip, prep=None):
    """Vary linked dates together. Also test pairs that can affect one another."""
    options, dates, resources = {}, {}, {}
    for d in trip["days"]:
        if not d.get("variants"):
            continue
        key = d["choice_id"]
        options[key] = [o["variant_id"] for o in d["variants"]]
        dates.setdefault(key,set()).add(d["day"])
        shared = resources.setdefault(key,set())
        for opt in day_options(d):
            shared.update(("hotel", v) for v in opt.get("hotel_names",{}).values())
            shared.update(("rental", t["rental_id"]) for t in opt.get("transports",[]) if t.get("rental_id"))
            shared.update(("booking", g) for links in opt.get("reservation_groups",[]) for g in links)
    related = set()
    depends = {}
    for section in ("groups","events","packing","questions"):
        for item in (prep or {}).get(section, []):
            keys = {item["id"]} if section=="groups" and item["id"] in options else set()
            for k in [*item.get("when",{}),item.get("group")]:
                keys.update(depends.get(k,()))
            if section=="groups":
                depends[item["id"]]=keys
            related.update(combinations(sorted(keys),2))

    def apply(selection):
        days = [next(o for o in day_options(d) if o["variant_id"] == selection[d["choice_id"]])
                if d.get("choice_id") in selection else d for d in trip["days"]]
        return dict(trip,days=days)

    for key in sorted(options):
        for option in options[key]:
            yield key, option, apply({key:option})
    for a,b in combinations(sorted(options),2):
        if ((a,b) in related or resources[a] & resources[b] or
                any(abs(i-j)==1 for i in dates[a] for j in dates[b])):
            for x,y in product(options[a],options[b]):
                yield a+"+"+b, x+"+"+y, apply({a:x,b:y})


def schema(prep):
    """Minimal shared contract, deliberately excluding quotes, reviews and notes."""
    return {k: prep[k] for k in ("trip_id", "revision")} | {
        "groups": [{**{k: g[k] for k in ("id", "title", "category", "use_date", "preferred")},
                    "options": [o["id"] for o in g["options"]], "when": g.get("when", {})}
                   for g in prep["groups"]],
        "branch_ids": [g["id"] for g in prep["groups"] if g.get("branch")],
        "events": [e["id"] for e in prep["events"]],
        "packing": [s["id"]+"/"+i["id"] for s in prep["packing"] for i in s["items"]],
        "questions": [q["id"] for q in prep["questions"]]}


def js_data(data):
    return (json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
            .replace(">", "\\u003e").replace("&", "\\u0026").replace("\u2028", "\\u2028")
            .replace("\u2029", "\\u2029"))


def asset(name):
    return (ASSETS / name).read_text(encoding="utf-8")


def price(o):
    if "low" not in o:
        return ""
    return "¥"+format(o["low"]/100, ",.2f").rstrip("0").rstrip(".")+("–"+format(o["high"]/100, ",.2f").rstrip("0").rstrip(".")
                                         if o.get("high", o["low"]) != o["low"] else "")


def offline_body(prep):
    e = escape

    labels = {g["id"]:g["title"] for g in prep["groups"]}

    def when(v):
        return f' · {e(v["use_date"])} 使用，提前 {v["lead_days"]} 天' if v.get("use_date") else ""

    def cond(x):
        return " · ".join(f'{e(labels[key])} 选 {" / ".join(map(e,opts))}' for key,opts in x.get("when", {}).items())

    blocks = []
    for cat in ("交通", "租车", "住宿", "预约", "玩法"):
        rows = []
        for g in prep["groups"]:
            if g["category"] != cat:
                continue
            options = "".join(f'<li data-option="{e(o["id"])}"><b>{e(o["id"])}　{e(o["title"])} '
                              f'{"仅行前准备 · " if o.get("prep_only") else ""}{price(o)}</b><p>{e(o["detail"])}</p><small>{e(o.get("lookup", ""))}　{e(o.get("source", ""))}</small></li>'
                              for o in g["options"])
            rows.append(f'<article data-prep="{e(g["id"])}"><small>{e(g["use_date"])}　{cond(g)}</small>'
                        f'<h3>{e(g["title"])}</h3><p>{e(g["detail"])}</p><ul>{options}</ul></article>')
        if rows:
            blocks.append(f'<section><h2>{cat}</h2>{"".join(rows)}</section>')
    calendar = "".join(f'<article data-event="{e(v["id"])}"><small>{e(v["date"])} {e(v.get("time", ""))}'
                       f' · {e(v["type"])}　{cond(v)}{when(v)}</small><h3>{e(v["title"])}</h3>'
                       f'<p>{e(v["detail"])}</p><small>{e(v["source"])}</small></article>'
                       for v in sorted(prep["events"], key=lambda x: (x["date"], x.get("time", ""))))
    packing = ""
    for s in prep["packing"]:
        items = "".join(f'<li data-pack="{e(s["id"])}/{e(i["id"])}">{e(i["text"])}</li>' for i in s["items"])
        packing += f'<section data-kit="{e(s["id"])}"><h3>{e(s["title"])}</h3><small>{cond(s)}</small><ul>{items}</ul></section>'
    qs = "".join(f'<article data-question="{e(q["id"])}"><h3>{e(q["title"])}</h3>'
                 f'<small>{("定稿前确认　" if q.get("required") else "")}{cond(q)}</small><p>{e(q["detail"])}</p></article>'
                 for q in prep["questions"])
    return (f'<div class="prep-flat"><header><small>行前准备　/　{e(prep["as_of"])} 核对</small>'
            f'<h1>{e(prep["title"])}</h1><p>{e(prep["intro"])}</p>'
            f'<p>{e(prep.get("cost_note", ""))}</p><p>离线参考 · 选项与报价不代表已订。请在网页版修改后重新保存。</p>'
            f'</header><section><h2>复核日历</h2>{calendar}</section>{"".join(blocks)}'
            f'<section><h2>行李</h2>{packing}</section><section><h2>待确认</h2>{qs}</section></div>')


def render_preparation(trip, prep, design=None, guide="trip.html"):
    validate_prep(trip, prep)
    title = escape(prep["title"]) + " · 行前准备"
    body = offline_body(prep)
    head = ('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
            '<meta name="referrer" content="no-referrer"><title>'+title+'</title><style>'+
            design_css(design)+asset("companion.css")+asset("preparation.css")+'</style></head>')
    flat = head + '<body class="tp-prep">'+body+'</body></html>'
    page = (head + '<body class="tp-prep"><main id="prep" class="tp" data-guide="'+escape(guide)+'"></main>'
            '<noscript>'+body+'</noscript><template id="prep-static">'+body+'</template>'
            '<script>window.prepData='+js_data(prep)+';\nwindow.travelSchema='+js_data(schema(prep))+';\n'
            +asset("companion.js")+'\n'+asset("amap-app.js")+'\n'+asset("progress.js")+'\n'+asset("preparation.js")+'</script></body></html>')
    return page, flat
