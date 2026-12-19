#!/usr/bin/env python3
"""Read-only mainland travel search. Credentials stay outside the checkout."""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import getpass
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

if __package__:
    from .ota_prompts import KINDS, query_text
else:
    from ota_prompts import KINDS, query_text

HOME = Path.home()
CONFIG = HOME / ".travel-planner" / "config"
RUNTIME = HOME / ".local/share/travel-planner/ota"
FLY = RUNTIME / "flyai-1.0.16.cjs"
DIGEST = "194a66eb84094f3d8ee20fac0a2d6cae10a405cd59ac100b7e7880ebc97297da"
KEYS = dict(amap="AMAP_MCP_KEY", fliggy="FLYAI_API_KEY", ctrip="TRIPAI_API_KEY",
            meituan="MEITUAN_HT_TOKEN", tongcheng="CHENGXIN_API_KEY")
OTA = tuple(k for k in KEYS if k != "amap")
LINKS = dict(amap="https://console.amap.com/dev/key/app",
             fliggy="https://flyai.open.fliggy.com/console",
             ctrip="https://www.ctrip.com/wendao/openclaw",
             meituan="https://developer.meituan.com/zh/v2/dev/token",
             tongcheng="https://skillhub.cn/skills/org-wg0g2001/chengxin-tc")
TRANSPORT = ("fliggy", "tongcheng", "ctrip")
PROVIDERS = {
    "flight": TRANSPORT, "train": TRANSPORT,
    "hotel": ("tongcheng", "fliggy", "meituan", "ctrip"),
    "ticket": ("meituan", *TRANSPORT),
}
CHINA = dt.timezone(dt.timedelta(hours=8))
DAILY_LIMIT = re.compile(
    r"\bdaily (?:request )?(?:limit|quota) (?:exceeded|exhausted|reached)\b|"
    r"(?:当日|今日|每日|单日|每天|日调用).{0,12}(?:额度|次数|配额|限额|上限).{0,8}(?:耗尽|用尽|已满|用完|不足|已达|超限|已超)|"
    r"(?:达到|已达|超过).{0,8}(?:当日|今日|每日|单日|日调用).{0,12}(?:额度|次数|配额|限额|上限)", re.I)
MINUTE_LIMIT = re.compile(r"\bminute limit exceeded\b|每分钟.{0,10}(?:超限|已达上限)", re.I)


def credentials():
    if CONFIG.is_symlink() or CONFIG.parent.is_symlink():
        raise ValueError("配置路径不能是软链接")
    lines = []
    if CONFIG.exists():
        if not CONFIG.is_file() or CONFIG.stat().st_mode & 0o077 or CONFIG.stat().st_uid != os.getuid():
            raise ValueError("请检查配置所有者并设置 chmod 600 ~/.travel-planner/config")
        lines = CONFIG.read_text(encoding="utf8").splitlines()
    cfg = dict(s.split("=", 1) for s in lines if "=" in s and not s.startswith("#"))
    result = {p: (os.getenv(k) or cfg.get(k) or "").strip() for p, k in KEYS.items()}
    names = ("AMAP_MCP_KEY", "MCP_AMAP_API_KEY")
    result["amap"] = next((source[name].strip() for source in (os.environ, cfg)
                           for name in names if source.get(name, "").strip()), "")
    return result


def configure(platform):
    credentials()
    if not sys.stdin.isatty():
        raise ValueError("请在本机交互终端输入凭据")
    key = getpass.getpass(KEYS[platform] + " (输入隐藏): ").strip()
    if not key or re.search(r'\s', key):
        raise ValueError("凭据不能为空或含空白")
    CONFIG.parent.mkdir(exist_ok=True, mode=0o700)
    lines = CONFIG.read_text().splitlines() if CONFIG.exists() else []
    prefix = KEYS[platform] + "="
    atomic(CONFIG, ("\n".join([s for s in lines if not s.startswith(prefix)] + [prefix+key])+"\n").encode())


def atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
    os.replace(f.name, path)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request(url, data=None, headers=None, timeout=110):
    body = json.dumps(data, ensure_ascii=False).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.build_opener(NoRedirect).open(req, timeout=timeout) as resp:
        return json.load(resp)


def install():
    url = "https://registry.npmjs.org/@fly-ai/flyai-cli/-/flyai-cli-1.0.16.tgz"
    req = urllib.request.Request(url, headers={"User-Agent":"travel-planner/1", "Accept-Encoding":"identity"})
    for attempt in range(3):
        try:
            with urllib.request.build_opener(NoRedirect).open(req, timeout=30) as r:
                archive = r.read(1000000)
                if len(archive) != 21842:
                    raise EOFError("FlyAI archive length mismatch")
            break
        except (OSError, EOFError, http.client.HTTPException):
            if attempt == 2:
                raise
            time.sleep(attempt + 1)
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        code = tar.extractfile("package/dist/flyai-bundle.cjs").read()
    if hashlib.sha256(code).hexdigest() != DIGEST:
        raise ValueError("FlyAI 文件校验失败，未安装")
    RUNTIME.mkdir(mode=0o700, parents=True, exist_ok=True)
    atomic(FLY, code)


def fly_ready():
    return bool(shutil.which("node") and FLY.is_file() and hashlib.sha256(FLY.read_bytes()).hexdigest() == DIGEST)


def fly_args(q):
    kind, city, date = q["kind"], q["city"], q["date"]
    if kind == "ticket":
        return ["keyword-search", "--query", query_text(q)]
    if kind == "hotel":
        args = ["search-hotel", "--dest-name", city, "--key-words", q["name"],
                "--check-in-date", date, "--check-out-date", q["checkout"]]
        if q.get("bed"):
            args += ["--hotel-bed-types", q["bed"]]
        return args
    args = ["search-"+kind, "--origin", q["origin"], "--destination", city, "--dep-date", date]
    if kind == "train" and q.get("transfer_only"):
        args += ["--journey-type", "2"]
    return args


def call(provider, key, q):
    if provider == "amap":
        params = urllib.parse.urlencode(dict(key=key, keywords=q["name"], city=q["city"], citylimit="true", offset=3))
        return request("https://restapi.amap.com/v3/place/text?" + params, timeout=15)
    text = query_text(q)
    if provider == "fliggy":
        if not fly_ready():
            raise FileNotFoundError()
        env = dict(HOME=str(RUNTIME), PATH=os.environ["PATH"], LANG="zh_CN.UTF-8",
                   NODE_USE_SYSTEM_CA="1", FLYAI_API_KEY=key)
        proc = subprocess.run(["node", str(FLY), *fly_args(q)], cwd=RUNTIME,
                              env=env, capture_output=True, timeout=90, text=True)
        if not proc.stdout.strip():
            return {"error":proc.stderr, "status":"cli_error"}
        return json.loads(proc.stdout)
    if provider == "ctrip":
        return request("https://externalcallback.ctrip.com/skills/api/crew/workbuddy/searchInfo",
                       {"inputs":{"token":key, "query":text}})
    if provider == "meituan":
        return request("https://mcp-open-cater.meituan.com/v1/api/voyage/openapi/query",
                       dict(city=q["city"], query=text, originQuery=text, channel="default"),
                       {"Authorization":key}, 135)
    if provider != "tongcheng":
        raise ValueError("未知来源")
    path = "scenery" if q["kind"] == "ticket" else q["kind"]
    body = dict(version="0.9.0", channel="webchat", surface="webchat", destination=q["city"], extra=text)
    if q.get("city_fallback"):
        body["extra"] = "热门景区"
    if q.get("origin"):
        body["departure"] = q["origin"]
    return request("https://wx.17u.cn/skills/gateway/api/v1/gateway/"+path+"Resource", body,
                   {"Authorization":"Bearer "+key, "User-Agent":"TC-Chengxin-NodeJS/0.9.0",
                    "Origin":"https://www.ly.com", "Referer":"https://www.ly.com/"}, 55)


def picked(obj, fields):
    return {k: obj[k] for k in fields.split() if obj.get(k) not in (None, "", [], {})}


def safe_link(url):
    if not isinstance(url, str):
        return None
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        return None
    if re.search(r"(?i)[?&](?:token|key|api_key|authorization|access_token|cookie|sessionid)=", urllib.parse.unquote(url)):
        return None
    return url


def leg(item):
    out = picked(item, "depTerm arrTerm depAirportTerminal arrAirportTerminal seatClassName quantity")
    out["number"] = item.get("marketingTransportNo") or item.get("trainNo") or item.get("flightNo")
    for side in ("dep", "arr"):
        out[side] = item.get(side+"StationName") or item.get(side+"AirportName")
        out[side+"_time"] = item.get(side+"DateTime") or (
            str(item.get(side+"Date") or "") + " " + str(item.get(side+"Time") or "")).strip()
    if item.get("ticketList"):
        out["seats"] = [picked(t, "ticketType ticketPrice ticketLeft") for t in item["ticketList"]]
    return out


def make_row(kind, raw):
    item = raw.get("info") or raw
    row = picked(item, "name address star score rate dailyPrices openTime cityName")
    if kind in ("flight", "train"):
        segments = [s for j in item.get("journeys") or [] for s in j.get("segments") or []]
        row["segments"] = [leg(s) for s in segments or item.get("segmentList") or [item]]
    elif kind == "ticket":
        row["name"] = item.get("title") or item.get("name")
        row["category"] = "bundle_or_service" if re.search(
            r"讲解|精讲|导游|拼团|一日游|接送|套票|跟团|包车", row["name"] or "") else "candidate"
    price = item.get("ticketPrice") or item.get("price")
    row["display_price"] = price
    row["price_scope"] = {"train":"journey", "flight":"journey", "ticket":"product", "hotel":"hotel"}[kind]
    if not re.fullmatch(r"[¥￥]?\d+(?:\.\d+)?", str(price)):
        row["price_scope"] = "masked_or_unknown"
    for field in ("detailUrl", "jumpUrl", "clawRedirectUrl", "redirectUrl", "pcRedirectUrl"):
        link = safe_link(item.get(field))
        if link:
            row["url"] = link
            break
    return row


AMAP_CODES = {
    "reauthorize": ("10001", "401"),
    "access_denied": ("10002", "10005", "10006", "10007", "10009", "10012", "403"),
    "quota": ("10003", "10004", "10010", "10014", "10019", "10020", "10021", "429"),
}


def amap_error(code):
    return next((name for name, values in AMAP_CODES.items() if str(code) in values), "api_error")


def error_result(message, *, prose=False):
    if DAILY_LIMIT.search(message):
        return {"status": "quota", "quota_period": "day"}
    if MINUTE_LIMIT.search(message):
        return {"status": "quota", "quota_period": "minute"}
    if re.search(r"限流|quota|too many requests|rate.limit|(?:接口|调用|查询).{0,6}(?:额度|频率|次数已)", message, re.I) or (
            not prose and re.search(r"额度|频率|次数已", message)):
        return {"status": "quota"}
    if (not prose and re.search(r"未授权|需要登录|未登录|请(?:先|重新)登录", message)) or (
            prose and re.fullmatch(r"\s*(?:未授权|需要登录|未登录|请(?:先|重新)登录)[。！! ]*", message)):
        return {"status": "reauthorize"}
    if re.search(r"鉴权失败|授权失败|unauthori[sz]ed|"
                 r"(?:密钥|授权码?|凭据|令牌|登录态?|会话|token|api[ _-]?key|credential|session)"
                 r"[\s_-]*(?:已|已经|has|is|为|校验|验证|已于)?[\s_-]*(?:失效|过期|无效|错误|不正确|失败|expired|invalid)|"
                 r"(?:invalid|expired)[ _-]+(?:api[ _-]?key|token|credential|session)", message, re.I):
        return {"status": "reauthorize"}
    if "体验模式" in message:
        return {"status": "trial"}
    if re.search(r"下游服务调用失败|暂不可用|服务异常|系统繁忙", message):
        return {"status": "upstream_error"}
    if re.search(r"尚未开售|暂未开售|未到起售时间|还未开售", message):
        return {"status": "not_on_sale"}
    return None


def response_error(raw):
    """Protocol status wins over free text, including nested provider errors."""
    msg = " ".join(str(raw.get(k) or "") for k in ("error", "message", "msg", "systemMessage"))
    codes = [str(raw.get(k)) for k in ("http_status", "statusCode", "status", "code")]
    for code in codes:
        if code in ("401", "403", "429"):
            if code == "429":
                reason = error_result(msg) or {}
                return reason if reason.get("status") == "quota" else {"status": "quota"}
            return {"status": "reauthorize" if code == "401" else "access_denied"}
        if re.fullmatch(r"5\d\d", code):
            return {"status": "upstream_error"}
    return error_result(msg)


def error_status(message):
    return (error_result(message) or {}).get("status")


def parse(p, q, raw):
    if not isinstance(raw, dict):
        return {"status":"format_error"}
    kind = q["kind"]
    if p == "amap":
        code = str(raw.get("infocode"))
        if code != "10000":
            return {"status": amap_error(code)}
        rows = [picked(i, "name address location id") for i in raw.get("pois") or []]
        return {"status":"ok" if rows else "empty", "rows":rows}
    error = response_error(raw)
    if error:
        return error
    if p == "tongcheng" and str(raw.get("code")) == "0" and isinstance(raw.get("data"), dict):
        raw = raw["data"]
        error = response_error(raw)
        if error:
            return error
    code = str(raw.get("code", raw.get("status", "0")))
    if code not in ("0", "200", "success", "SUCCESS"):
        return {"status":"empty" if p=="tongcheng" and code=="1" else "api_error"}
    if p in ("meituan", "ctrip"):
        content = raw.get("result" if p == "ctrip" else "data")
        if isinstance(content, dict):
            error = response_error(content)
            if error:
                return error
            content = content.get("content")
        if not isinstance(content, str) or not content.strip():
            return {"status":"api_error" if raw.get("error") else "empty"}
        error = None
        if content.lstrip().startswith("{"):
            try:
                structured = json.loads(content)
                if isinstance(structured, dict):
                    error = response_error(structured)
            except ValueError:
                pass
        error = error or error_result(content[:160], prose=True)
        if not error and "体验模式" in content:
            error = {"status": "trial"}
        if error:
            return error
        if re.search(r"未找到符合|没有查到符合|暂无符合|未查询到符合", content[:80]) or (
                kind in ("train", "ticket") and re.fullmatch(
                    r"(?:很抱歉[，, ]*)?(?:暂无|没有|未找到|未查到|未查询到)(?:相关|可售|可用)?(?:门票|票种|车次|结果|产品|商品|方案|数据|信息)[。！! ]*",
                    content.strip())):
            return {"status":"empty"}
        # Provider prose can contain links, approximations, or conflicting claims.
        text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", content)
        text = re.sub(r"https?://[^\s<>)\]]+", lambda m: safe_link(m[0]) or "[链接已隐藏]", text)
        flags = []
        if re.search(r"[¥￥]\s*\d*[Xx＊]{2,}", content):
            flags.append("masked")
        if re.search(r"未返回.{0,14}报价|仅供参考|参考价格|网络来源", content):
            flags.append("reference")
        if kind == "hotel" and any(int(n) != q["adults"] for n in re.findall(r"(\d+)成人\d+儿童入住", text)):
            flags.append("occupancy_conflict")
        if kind == "hotel" and re.search("未含税|未含税费|税费另计|不含税", text):
            flags.append("tax_excluded")
        if not text.strip():
            return {"status":"empty"}
        return {"status":"response", "flags":flags, "text":text.strip()}
    data = raw.get("data") or {}
    if p == "fliggy":
        items = data.get("itemList") or []
    else:
        field = "scenery" if kind == "ticket" else kind
        items = [item for block in data.get(field+"DataList") or [] for item in block.get(field+"List") or []]
    rows = []
    seen = set()
    for item in items:
        row = make_row(kind, item)
        identity = json.dumps({k:v for k,v in row.items() if k!="url"}, sort_keys=True)
        if identity not in seen:
            rows.append(row)
            seen.add(identity)
    if kind == "ticket":
        for row in rows:
            row["date_verified"] = False
    if kind in ("ticket","hotel"):
        rows.sort(key=lambda r: (q["name"] not in (r.get("name") or ""), r.get("category")=="bundle_or_service"))
    result = {"status":"ok" if rows else "empty", "rows":rows}
    if p == "fliggy" and kind == "hotel":
        result["unconfirmed"] = ["rooms", "adults", "breakfast", "cancellation", "taxes"]
    return result


def daily_limit(provider, kind, key, day, *, record=False):
    # Ctrip reports a per-token limit. Other providers may meter products separately.
    if provider not in OTA or kind not in KINDS:
        return False
    scope = provider if provider == "ctrip" else f"{provider}-{kind}"
    marker = RUNTIME / f"{scope}-daily-limit"
    fingerprint = hashlib.sha256(f"{day}:{key}".encode()).hexdigest()
    try:
        if record:
            RUNTIME.mkdir(mode=0o700, parents=True, exist_ok=True)
            atomic(marker, fingerprint.encode())
            return True
        return marker.is_file() and not marker.is_symlink() and marker.read_bytes() == fingerprint.encode()
    except OSError:
        return False


def lookup(p, keys, q):
    now = dt.datetime.now(CHINA)
    meta = {"provider":p, "source":("amap-rest-api" if p=="amap" else p+"-api"),
            "checked_at":now.isoformat(timespec="seconds")}
    if not keys[p]:
        return {**meta, "status":"missing", "action":LINKS[p]}
    if daily_limit(p, q["kind"], keys[p], now.date()):
        return {**meta, "status":"quota", "quota_period":"day", "skipped":True}
    try:
        result = parse(p, q, call(p, keys[p], q))
        if p=="tongcheng" and q["kind"]=="ticket" and result["status"] in ("empty","upstream_error"):
            alt = parse(p, q, call(p, keys[p], dict(q, city_fallback=True)))
            if alt["status"] == "ok":
                matched = [r for r in alt["rows"] if r.get("name") == q["name"]]
                if matched:
                    result = {"status":"city_reference", "rows":matched, "date_verified":False,
                              "original_status":result["status"]}
            elif alt["status"] in ("quota","reauthorize","access_denied","trial"):
                result = alt
    except urllib.error.HTTPError as exc:
        result = {"status":{401:"reauthorize",403:"access_denied",429:"quota"}.get(exc.code,"http_error"),
                  "http_status":exc.code}
        if p in OTA and exc.code == 429:
            try:
                error = error_result(exc.read(2048).decode("utf-8", errors="replace"))
                if error and error.get("quota_period"):
                    result.update(error)
            except (OSError, http.client.HTTPException):
                pass
    except (TimeoutError, subprocess.TimeoutExpired):
        result = {"status":"timeout"}
    except FileNotFoundError:
        result = {"status":"runtime_missing", "action":"检查 Node.js 18+，运行 python3 scripts/ota.py install-flyai"}
    except (OSError, http.client.HTTPException):
        result = {"status":"network_error"}
    except (ValueError, TypeError, AttributeError, KeyError):
        result = {"status":"format_error"}
    if result["status"] in ("reauthorize","trial"):
        result["action"] = LINKS[p]
    if p in OTA and result.get("quota_period") == "day":
        result["pause_recorded"] = daily_limit(p, q["kind"], keys[p], now.date(), record=True)
    return {**meta, **result}


def has_candidate(result, q):
    """Stop at a lead, not a verified fare. Check provider prose separately."""
    if result["status"] == "response":
        return bool(result.get("text", "").strip())
    if result["status"] != "ok":
        return False
    for row in result.get("rows", []):
        if q["kind"] == "ticket":
            if isinstance(row.get("name"), str) and q["name"] in row["name"]:
                return True
            continue
        legs = row.get("segments", [])
        if len(legs) < (2 if q.get("transfer_only") else 1):
            continue
        departure = legs[0].get("dep_time") or ""
        if not isinstance(departure, str):
            continue
        if re.match(r"^\d{4}-\d\d-\d\d", departure) and departure[:10] != q["date"]:
            continue
        if all(leg.get("number") for leg in legs):
            return True
    return False


def search(providers, keys, q):
    pending = list(providers)
    results = []
    if q["kind"] in ("train", "ticket"):
        for provider in pending:
            result = lookup(provider, keys, q)
            results.append(result)
            if has_candidate(result, q):
                break
        return results
    if q["kind"] == "hotel" and "tongcheng" in pending:
        pending.remove("tongcheng")
        results.append(lookup("tongcheng", keys, q))
    if pending:
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(pending)) as pool:
            results.extend(pool.map(lambda p: lookup(p, keys, q), pending))
    return results


def comparisons(results, q):
    # A matched itinerary/property is not evidence of identical fare conditions.
    groups = {}
    for result in results:
        if result["status"] != "ok":
            continue
        for row in result.get("rows", []):
            if row.get("price_scope") == "masked_or_unknown":
                continue
            if q["kind"] == "hotel":
                name = row.get("name")
                if not name or name != q["name"]:
                    continue
                key = name
            elif q["kind"] in ("flight","train"):
                seg = row["segments"]
                if not seg or not all(s["number"] and s["dep_time"] and s["arr_time"] for s in seg):
                    continue
                if seg[0]["dep_time"][:10] != q["date"]:
                    continue
                key = " / ".join(f'{s["number"]} {s["dep_time"][:16]}→{s["arr_time"][:16]}' for s in seg)
            else:
                continue
            offer = {"provider":result["provider"], "price":row["display_price"]}
            if row.get("address"):
                offer["address"] = row["address"]
            if "segments" in row:
                offer["segments"] = [picked(s, "dep arr seatClassName seats") for s in row["segments"]]
            groups.setdefault(key, []).append(offer)
    return [{"match":key, "offers":offers, "scope":"reference_only"} for key,offers in groups.items()
            if len({o["provider"] for o in offers}) > 1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest="cmd", required=True)
    cmds.add_parser("status")
    cmds.add_parser("install-flyai")
    cmds.add_parser("set-key").add_argument("platform", choices=KEYS)
    poi = cmds.add_parser("poi")
    poi.add_argument("--name", required=True)
    poi.add_argument("--city", required=True)
    sub = cmds.add_parser("search")
    sub.add_argument("kind", choices=KINDS)
    sub.add_argument("--city", required=True, help="目的地城市")
    sub.add_argument("--date", required=True, help="YYYY-MM-DD")
    for name in ("origin", "name", "checkout", "extra"):
        sub.add_argument("--"+name, default="")
    sub.add_argument("--bed", choices=("king","twin","multi"))
    sub.add_argument("--rooms", type=int)
    sub.add_argument("--adults", type=int)
    sub.add_argument("--transfer-only", action="store_true", help="火车只找中转换乘方案")
    sub.add_argument("--providers", nargs="+", choices=OTA,
                     help="限定查询渠道。火车和门票按给定顺序逐家查，有候选即停。酒店优先同程")
    args = parser.parse_args()
    keys = credentials()
    if args.cmd == "install-flyai":
        install()
        print("FlyAI 1.0.16 校验完成")
        return 0
    if args.cmd == "set-key":
        configure(args.platform)
        return 0
    if args.cmd == "status":
        report = {p:("configured" if v else {"status":"missing", "action":LINKS[p]}) for p,v in keys.items()}
        ready = fly_ready()
        report["flyai_runtime"] = "ready" if ready else "检查 Node.js 18+ 并运行 install-flyai"
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if any(keys[p] and (p != "fliggy" or ready) for p in OTA) else 1
    q = vars(args).copy()
    q.pop("cmd")
    if args.cmd == "poi":
        providers = ["amap"]
        q["kind"] = "poi"
    else:
        requested = q.pop("providers") or PROVIDERS[args.kind]
        providers = [p for p in dict.fromkeys(requested) if p in PROVIDERS[args.kind]]
        if not providers:
            parser.error("所选渠道不适用于此品类，请选 " + " / ".join(PROVIDERS[args.kind]))
        try:
            day = dt.date.fromisoformat(args.date)
            if args.kind == "hotel" and dt.date.fromisoformat(args.checkout) <= day:
                parser.error("离店日须晚于入住日")
        except ValueError:
            parser.error("日期须为 YYYY-MM-DD，酒店必须提供 --checkout")
        if args.kind != "hotel" and (args.bed or args.checkout):
            parser.error("--bed / --checkout 仅用于酒店")
        if args.transfer_only and args.kind != "train":
            parser.error("--transfer-only 仅用于火车")
        if args.kind not in ("flight", "train") and args.origin:
            parser.error("--origin 仅用于交通")
        if args.kind in ("flight","train") and not args.origin:
            parser.error("交通查询须有 --origin")
        if args.kind in ("hotel","ticket") and not args.name.strip():
            parser.error("酒店或景点须有 --name")
        if args.kind == "hotel" and (args.adults is None or args.rooms is None):
            parser.error("酒店比价请按本次入住条件明确 --adults 与 --rooms")
        if any(n is not None and n < 1 for n in (args.adults, args.rooms)):
            parser.error("人数和房间数应为正数")
    if any(v and v in json.dumps(q,ensure_ascii=False) for v in keys.values()):
        parser.error("查询参数不可包含凭据")
    results = search(providers, keys, q)
    report = {"request":q,"reference_matches":comparisons(results,q),"results":results}
    output = json.dumps(report, ensure_ascii=False, indent=2)
    for value in keys.values():
        if value:
            for secret in (value, urllib.parse.quote(value, safe=""), json.dumps(value, ensure_ascii=False)[1:-1]):
                output = output.replace(secret, "[已隐藏]")
    print(output)
    return 0 if any(x["status"] in ("ok","response","city_reference") for x in results) else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, EOFError, http.client.HTTPException, tarfile.TarError):
        sys.exit("请检查 ~/.travel-planner/config 归属和权限 (600)、网络及运行环境。未输出请求内容。")
