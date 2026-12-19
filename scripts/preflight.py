#!/usr/bin/env python3
"""检查攻略所需的能力。默认只查本机，--live 才做有限的在线核验。"""
from __future__ import annotations

import argparse
from datetime import datetime
import http.client
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from urllib.error import HTTPError
from urllib.parse import urlencode

import ota
from bulu_access import MESSAGES, notify
from hiking import PLATFORMS, PRIORITY
from process_env import child_env

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
GROUPS = ("amap", "xhs", "ota", "weather", "web", "guide", "pages")
NAMES = dict(fliggy="飞猪", tongcheng="同程", ctrip="携程", meituan="美团酒旅")


WEB = {"official": "官方公告、交通运营方和气象台", "reviews": "酒店分店住客中差评正文", "food": "美团餐饮页面"}


def item(name, status, detail, action=None, *, user=None):
    row = dict(id=name, status=status, detail=detail)
    if action:
        row["action"] = action
    if user:
        row["user_action"] = user
    return row


def run(*args, timeout=15):
    # Never forward a child's stderr, account name, response body or private URLs.
    try:
        env = child_env("node", "browser") if args[0] == "node" else child_env("python", "xhs")
        proc = subprocess.run(args, cwd=ROOT, input=b"{}", env=env, capture_output=True, timeout=timeout)
        if proc.returncode == 0:
            return proc.stdout.decode("utf-8").strip()
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        pass
    return None


def node_version():
    version = run("node", "--version") or ""
    match = re.match(r"v(\d+)\.", version)
    return int(match[1]) if match else 0


def amap(key, live):
    fix = "用宿主高德 MCP 核实同项，或检查 Web 服务权限、额度与网络"

    def failure(code):
        if ota.amap_error(code) == "reauthorize":
            return item("amap", "blocked", f"高德{stage}鉴权未通过", fix + "。必要时用 python3 scripts/ota.py set-key amap 更新")
        if ota.amap_error(code) == "access_denied":
            return item("amap", "blocked", f"高德{stage}访问权限不足", "核实 Web 服务类型、授权范围和宿主高德能力")
        if ota.amap_error(code) == "quota":
            return item("amap", "blocked", f"高德{stage}限额或限流", "检查额度和限流周期，勿反复重试")
        return item("amap", "blocked", f"高德{stage}未验证", fix)

    if not key:
        return item("amap", "blocked", "未找到高德 Web 服务凭据",
                    "先核实宿主高德 MCP，或在终端运行 python3 scripts/ota.py set-key amap")
    if not live:
        return item("amap", "configured", "高德凭据已配置，尚未验证坐标和路线")
    # Two public landmarks, independent of the traveller. No fallback to guessed times.
    stage = "POI 坐标"
    try:
        raw = ota.call("amap", key, {"city": "成都", "name": "天府广场"})
        result = ota.parse("amap", {"kind": "poi"}, raw)
        if result["status"] != "ok":
            return failure(str(raw.get("infocode")))
        if not any(re.fullmatch(r"\d+\.\d+,\d+\.\d+", str(p.get("location"))) for p in result["rows"]):
            return item("amap", "blocked", "高德没有返回坐标", fix)
        stage = "步行路线"
        params = urlencode(dict(key=key, origin="104.0658,30.6574", destination="104.0628,30.6572"))
        data = ota.request("https://restapi.amap.com/v3/direction/walking?" + params, timeout=15)
        if data.get("status") == "1" and any(int(p["duration"]) > 0 for p in data["route"]["paths"]):
            return item("amap", "verified", "高德公开点位坐标、步行路线与耗时已返回")
        return failure(str(data.get("infocode")))
    except HTTPError as exc:
        return failure(str(exc.code))
    except (OSError, http.client.HTTPException):
        return item("amap", "blocked", f"高德{stage}网络异常或超时", "先检查网络，仅复核未通过的查询，勿据此更换凭据")
    except (TypeError, ValueError, KeyError, AttributeError):
        return failure(None)


def channels(keys, node, kinds, providers):
    today = datetime.now(ota.CHINA).date()
    routes = {kind: [p for p in (providers or ota.PROVIDERS[kind]) if p in ota.PROVIDERS[kind]]
              for kind in kinds}
    available, runtimes = set(), {}
    for p in dict.fromkeys(p for route in routes.values() for p in route):
        runtime = True
        if p == "fliggy":
            try:
                runtime = node >= 18 and ota.fly_ready()
            except OSError:
                runtime = False
            if not runtime:
                yield item("fliggy.runtime", "limited", "飞猪运行环境未就绪",
                           "检查 Node.js 18+ 和 python3 scripts/ota.py install-flyai")
        runtimes[p] = runtime
        if not keys[p]:
            yield item(p, "limited", NAMES[p] + "缺授权",
                       f"{ota.LINKS[p]} → 本机终端 python3 scripts/ota.py set-key {p}")
        elif runtime:
            available.add(p)
            yield item(p, "configured", NAMES[p] + "本机就绪，授权待首次真实查询验证")
    for kind, route in routes.items():
        if not route:
            allowed = "、".join(NAMES[p] for p in ota.PROVIDERS[kind])
            yield item("ota." + kind, "blocked", "指定渠道不支持查询" + ota.KINDS[kind],
                       "请用户调整限定范围，可选 " + allowed)
            continue
        paused = [p for p in route if p in available and ota.daily_limit(p, kind, keys[p], today)]
        ready = [p for p in route if p in available and p not in paused]
        desc = ota.KINDS[kind] + "可尝试 " + ("、".join(NAMES[p] for p in ready) or "无")
        if paused:
            desc += "。今日限额 " + "、".join(NAMES[p] for p in paused)
        if not ready:
            missing = [p for p in route if not keys[p] and runtimes[p]]
            row = item("ota." + kind, "blocked", desc, "仅暂停此品类的询价，核实渠道范围、授权或等额度恢复")
            if missing:
                row["alternatives"] = missing
            yield row
        elif paused:
            yield item("ota." + kind, "limited", desc, "沿用其余渠道，北京时间次日再试受限平台")
        else:
            yield item("ota." + kind, "configured", desc)


def xhs_json(*args):
    try:
        timeout = 45 if args == ("status",) else 160
        data = json.loads(run(sys.executable, SCRIPTS / "xhs.py", *args, timeout=timeout) or "{}")
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def xhs_busy(data):
    if data.get("action") != "busy":
        return None
    if data.get("operation") == "window":
        return item("xhs", "blocked", "小红书专用浏览器资料仍在使用",
                    "核对专用窗口，退出后只复核身份，不删除锁", user="profile")
    if data.get("operation") == "login":
        return item("xhs", "blocked", "小红书专用登录流程尚未结束",
                    "等待现有登录命令自动核对身份，不重复开窗", user="window")
    return item("xhs", "blocked", "小红书共享服务正处理其他任务", "等待已有操作完成，再核此项，不重登")


def xhs(live, local_only):
    setup = "按 references/xhs-shared.md 检查共享服务与账号绑定"
    if not (Path.home() / ".local/share/travel-planner/xhs/state.json").is_file():
        yield item("xhs", "blocked", "未发现小红书共享 MCP", setup)
        return
    if not live:
        yield item("xhs", "configured", "已发现小红书配置，服务与账号待核")
        return
    # Version checks belong to explicit maintenance, even for public trips.
    status = xhs_json("status")
    if busy := xhs_busy(status):
        yield busy
        return
    tools = status.get("tools") or []
    required = ("check_login_status", "search_feeds", "get_feed_detail")
    if not isinstance(tools, list) or not all(t in tools for t in required):
        yield item("xhs", "blocked", "小红书 MCP、搜索或详情工具未就绪", setup)
        return
    if "ask_diandian" not in tools:
        yield item("xhs.diandian", "limited", "缺少点点初筛", "检查 MCP 版本，仍须用同一服务核实原帖与评论")
    else:
        yield item("xhs.diandian", "configured", "已发现点点工具，未发送提问")
    result = xhs_json("call", "check_login_status")
    if busy := xhs_busy(result):
        yield busy
        return
    content = result.get("content")
    message = "\n".join(v["text"] for v in content if isinstance(v, dict)
                        and isinstance(v.get("text"), str)) if isinstance(content, list) else ""
    bound = status.get("account_bound")
    if not message.strip():
        yield item("xhs", "blocked", "小红书登录检查未返回有效结果，停止查询", setup)
        return
    challenge = re.search(r"安全验证|验证挑战|人机验证|验证码|请.*验证|身份核验", message)
    mismatch = re.search(r"与绑定不符|账号不符|与本机绑定不(?:一致|符)|账号不一致", message)
    expired = re.search(r"未登录|登录失效|登录已?过期|请.*登录", message)
    unknown = re.search(r"无法确认小红书身份|登录状态未通过|页面需要验证|无法核实身份", message)
    if challenge or mismatch or expired or unknown or "访问受限" in message:
        if "访问受限" in message and not challenge:
            yield item("xhs", "blocked", "小红书限制访问", "停止请求，保留现场，勿反复登录")
        elif mismatch:
            yield item("xhs", "blocked", "小红书账号与绑定不一致", "核对专用账号，不更改绑定或使用日常账号", user="identity")
        elif challenge or unknown:
            yield item("xhs", "blocked", "小红书身份待核或需要本人验证", "核对专用窗口中的账号和验证提示", user="verify")
        else:
            yield item("xhs", "blocked", "小红书需要登录",
                       "在专用窗口登录后仅退出该实例，等待自动核对身份" if bound else
                       "用当前版本配套的登录程序完成验证", user="login")
        return
    identity = (message.startswith("已登录，小红书号与本机绑定一致：") if bound is True else
                bound is False and re.match(r"^(?:✅\s*)?已登录(?:[，,。\s]|$)", message))
    if result.get("isError") or not identity:
        if re.search(r"网络|timeout|连接|超时|操作繁忙|启动失败", message, re.I):
            yield item("xhs", "blocked", "小红书连接或服务异常", setup)
        else:
            yield item("xhs", "blocked", "小红书身份核对结果不明确，停止查询", setup, user="identity")
        return
    yield item("xhs", "verified", "原帖搜索与详情工具已列出，" + ("绑定账号一致" if bound else "已登录，未启用绑定保护"))


def guide():
    # Exercise the actual renderers in memory, including assets only used by some trips.
    try:
        from build_guide import render, render_preparation
        folder = ROOT / "examples/paired"
        trip, prep = (json.loads((folder / name).read_text(encoding="utf-8")) for name in ("trip.json", "trip.prep.json"))
        for name in ("food.css", "food.js", "reading.html"):
            if not (ROOT / "assets" / name).read_text(encoding="utf-8").strip():
                raise ValueError
        if not all((SCRIPTS / name).is_file() for name in ("rail_sales.py", "review_feedback.py", "check_preparation.cjs")):
            raise ValueError
        render(trip, prep=prep, markdown=False)
        render_preparation(trip, prep)
    except (OSError, ImportError, KeyError, ValueError, TypeError, RuntimeError):
        yield item("guide", "blocked", "路书与准备页离线试渲染失败", "检查 Python、模板、配套样例及 Skill 安装完整性")
    else:
        yield item("guide", "verified", "匿名路书和准备页在本机内存中试渲染通过")
    if run("node", SCRIPTS / "check_guide.cjs", "--probe", timeout=30) is None:
        yield item("guide.qa", "limited", "浏览器自动验收不可用", "检查 Node、Playwright 和 Chrome，或按规范手验")
    else:
        yield item("guide.qa", "verified", "可启动独立验收浏览器，成品仍须逐页验收")


def pages(live):
    import publish_pages
    try:
        if not (cfg := publish_pages.settings()):
            return item("pages", "skipped", "未启用自动同步，默认本地交付")
    except (OSError, ValueError, publish_pages.PublicationError):
        return item("pages", "limited", "发布配置不可用", "检查 pages.json 格式、所有者与权限 600")
    if not all(shutil.which(tool) for tool in ("git", "gh", "curl")):
        return item("pages", "limited", "缺少发布工具", "检查 git、gh、curl")
    if not live:
        return item("pages", "configured", "已启用 Pages，授权待核")
    try:
        status = publish_pages.check_deployment(cfg)
    except (OSError, ValueError, TypeError, KeyError, publish_pages.PublicationError):
        return item("pages", "limited", "未确认 Pages 权限或来源", "检查网络、gh 登录和授权仓库，保留配套本地文件")
    if status not in ("private", "built"):
        detail = {"errored": "失败", "building": "尚未完成", "unknown": "状态未知"}[status]
        return item("pages", "limited", "Pages 权限与来源已核，最近部署" + detail,
                    "检查部署记录并核对线上内容，保留本地四件，无需重新登录")
    if cfg.get("cloudflare"):
        source = "GitHub 私有仓库" if status == "private" else "GitHub Pages"
        import cloudflare_pages as mirror
        try:
            mirror.check(cfg["cloudflare"])
        except (OSError, mirror.MirrorError):
            return item("pages", "limited", source+" 已核，Cloudflare 登录或项目待核",
                        "请核对 Wrangler 登录和项目，必要时导出备用站上传包")
        return item("pages", "verified", source+" 已核，Cloudflare 项目可读，未试写")
    return item("pages", "verified", "Pages 权限、来源和上次部署成功已核，未发布")


def check(groups=GROUPS, *, live=False, local_only=False, kinds=None, providers=None,
          web=None, outdoor=()):
    rows = []
    node = node_version() if {"ota", "weather"}.intersection(groups) else 0
    keys = None
    if {"amap", "ota", "weather"}.intersection(groups):
        try:
            keys = ota.credentials()
        except (ValueError, OSError):
            if {"ota", "amap"}.intersection(groups):
                rows.append(item("config", "blocked", "高德与 OTA 的本机配置不可读",
                                 "检查 ~/.travel-planner/config 文件、所有者、权限 600 与软链接"))
    for group in groups:
        try:
            if group == "amap" and keys:
                rows.append(amap(keys["amap"], live))
            elif group == "ota" and keys:
                rows.extend(channels(keys, node, kinds or ota.KINDS, providers))
            elif group == "xhs":
                rows.extend(xhs(live, local_only))
            elif group == "weather":
                if node < 20 or run("node", SCRIPTS / "weather.cjs", "status") is None:
                    rows.append(item("weather.qweather", "limited", "和风预报与预警未就绪",
                                     "检查 Node.js 20+、和风配置、文件权限与签名密钥"))
                else:
                    rows.append(item("weather.qweather", "configured", "和风本机签名和验签通过，预报与预警权限待实查"))
                if keys and keys["amap"] and node >= 20:
                    rows.append(item("weather.amap", "configured", "高德区县天气已配置，数据待实查"))
                else:
                    rows.append(item("weather.amap", "limited", "高德区县天气未就绪",
                                     "检查 Node.js 20+ 与高德 Web 服务凭据，勿使用地图 JS Key"))
            elif group == "web":
                purposes = web if web is not None else (
                    WEB if not kinds else ["official"] + (["reviews"] if "hotel" in kinds else []))
                for code in dict.fromkeys(purposes):
                    rows.append(item("web." + code, "pending", WEB[code], "首次实际打开再核正文"))
            elif group == "guide":
                rows.extend(guide())
            elif group == "pages":
                rows.append(item("pages", "skipped", "仅本地交付") if local_only else pages(live))
        except (OSError, ValueError, TypeError, ImportError, RuntimeError):
            rows.append(item(group, "blocked", "预检未完成", "检查对应模块的安装和运行环境"))
    for kind in dict.fromkeys(outdoor):
        first, second = PRIORITY[kind]
        activity = "徒步、登山或穿越" if kind == "hike" else "户外骑行"
        row = item("outdoor." + kind, "pending", activity + "优先查" + PLATFORMS[first],
                   "先核一条匹配路线的正文和节点，资料不足再用" + PLATFORMS[second] + "，不预先登录备选站")
        row.update(primary=first, fallback=second)
        rows.append(row)
    return rows


# Only fixed action ids can enter a dialog. No page text, account, URL or token is accepted.
ACTIONS = {
    "xhs.login": "请在小红书专用窗口登录，完成后只退出该实例。",
    "xhs.window": "小红书已有登录流程。如已完成，请仅退出专用窗口，原命令会核对账号。",
    "xhs.profile": "请核对小红书专用窗口，如已完成请仅退出该实例，不要删除锁。",
    "xhs.identity": "请核对小红书专用窗口使用的账号是否符合本机绑定。",
    "xhs.verify": "请在小红书原专用窗口完成本人验证。",
    "amap.configure": "高德宿主工具也不可用时，请在本机终端用 python3 scripts/ota.py set-key amap 配置 Web 服务凭据。",
    "pages.login": "请在本机终端完成 GitHub 登录，核对授权仓库。",
    **{p+".configure": f"请在本机终端用 python3 scripts/ota.py set-key {p} 更新{n}授权。" for p,n in NAMES.items()},
    **{p+"."+kind: MESSAGES[kind].replace("两步路", name) for p,name in PLATFORMS.items()
       for kind in ("login", "verify", "debug", "limited")},
    **{"web."+k: "请在原窗口完成登录或验证，以便查看"+name+"。" for k,name in WEB.items()},
}


def summarize(rows, *, needs=(), notified=()):
    """Ephemeral report for a single planning round. Only the host can confirm manual actions."""
    actions, assistant, first_use, paused, checked = {}, {}, {}, [], {}
    priority = {"debug": 5, "limited": 4, "verify": 3, "identity": 2, "profile": 2, "window": 1}

    def add(key):
        # One instruction per platform. A new challenge supersedes a generic login request.
        platform, reason = key.split(".", 1)
        if (key in notified or (key == "xhs.window" and "xhs.login" in notified)
                or platform+".debug" in notified or platform+".limited" in notified):
            return
        if platform in PLATFORMS or platform == "xhs":
            previous = next((k for k in actions if k.startswith(platform+".")), None)
            if previous:
                if priority.get(reason, 0) <= priority.get(previous.split(".", 1)[1], 0):
                    return
                actions.pop(previous)
        actions[key] = ACTIONS[key]

    for key in needs:
        add(key)
    # Start with the narrowest eligible provider set, so one login can serve several products.
    missing = [r["alternatives"] for r in rows if r.get("alternatives")]
    for choices in sorted(missing, key=len):
        if not any(p+".configure" in actions or p+".configure" in notified for p in choices):
            provider = max(choices, key=lambda p: sum(p in group for group in missing))
            add(provider+".configure")
    for row in rows:
        name, status = row["id"], row["status"]
        if status == "blocked":
            paused.append(name)
        if row.get("user_action"):
            add(name+"."+row["user_action"])
        elif row.get("alternatives"):
            continue
        elif name in NAMES and status == "limited":
            if name+".configure" not in actions:
                assistant[name] = row["detail"] + "，有可用渠道时继续查询"
        elif status in ("blocked", "limited"):
            assistant[name] = row["detail"] + "。" + row.get("action", "")
        elif status == "pending" or (status == "configured" and not name.startswith("ota.") and name != "xhs.diandian"):
            first_use[name] = row["detail"] + ("。" + row["action"] if "action" in row else "")
        else:
            checked[name] = row["detail"]
    # Explicit handoffs describe the actual target, even when the popup was already shown.
    # Pause the affected site only. Keep an independent outdoor fallback available.
    for key in needs:
        name = key if key.startswith("web.") else key.split(".", 1)[0]
        if name not in paused:
            paused.append(name)
        first_use.pop(name, None)
        checked.pop(name, None)
        assistant.pop(name, None)
    for row in rows:
        if row.get("primary") in paused:
            backup = row["fallback"]
            first_use[row["id"]] = ("首选与备选均已暂停，核对已有路线资料" if backup in paused else
                                     "首选暂停，按允许范围核对" + PLATFORMS[backup] + "的匹配路线")
    for name in NAMES:
        if name+".configure" in actions or name+".configure" in notified:
            assistant.pop(name, None)
    if "xhs" in checked:
        first_use["xhs.content"] = "确认首篇匹配的原帖和评论可读，不额外发送点点提问"
    if "pages" in checked and any(r["id"] == "pages" and r["status"] == "verified" for r in rows):
        first_use["pages.site"] = "在实际托管域分别验收地图和天气，回退不代表主服务成功"
    return dict(needs_user=actions, assistant=assistant, first_use=first_use, paused=paused, checked=checked)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="实测高德公开点位与步行，核小红书登录及已开启的 Pages 权限")
    parser.add_argument("--local-only", action="store_true", help="跳过 Pages 核验，仍按 --live 检查其他项")
    parser.add_argument("--only", nargs="+", choices=(*GROUPS, "outdoor"), help="只查本轮涉及的模块，默认查全部")
    parser.add_argument("--kinds", nargs="+", choices=ota.KINDS, help="仅检查所需 OTA 品类")
    parser.add_argument("--providers", nargs="+", choices=ota.OTA, help="仅检查用户指定的渠道")
    parser.add_argument("--web", nargs="+", choices=WEB, help="只核这些网页用途")
    parser.add_argument("--outdoor", nargs="+", choices=PRIORITY, help="徒步或户外骑行的目标页，按需启用")
    parser.add_argument("--summary", action="store_true", help="将本人动作、助手处理、首次实查和暂停范围分列")
    parser.add_argument("--need", nargs="+", choices=ACTIONS, default=[], help="合并已在实际目标上确认的本人动作")
    parser.add_argument("--notified", nargs="+", choices=ACTIONS, default=[], help="同一轮已提示的相同阻断，不重复通知")
    parser.add_argument("--popup", action="store_true", help="仅在宿主无弹窗时用 macOS 显示一次待办")
    args = parser.parse_args()
    if args.only and "outdoor" in args.only and not args.outdoor:
        parser.error("请以 --outdoor hike 或 cycling 指定活动")
    if args.only and args.web and "web" not in args.only:
        parser.error("--web 需要在 --only 中包含 web")
    if args.local_only and "pages.login" in args.need:
        parser.error("仅本地交付无需 Pages 登录")
    rows = check(tuple(dict.fromkeys(args.only or GROUPS)), live=args.live, local_only=args.local_only,
                 kinds=args.kinds, providers=args.providers, web=args.web, outdoor=args.outdoor or ())
    output = rows
    if args.summary or args.popup or args.need or args.notified:
        output = summarize(rows, needs=args.need, notified=args.notified)
        if args.popup:
            actions = output["needs_user"].values()
            output["popup_acknowledged"] = bool(actions and notify("\n".join(actions)))
    print(json.dumps(output, ensure_ascii=False, indent=2))
    flags = {row["status"] for row in rows}
    return 2 if "blocked" in flags or args.need else 1 if "limited" in flags else 0


if __name__ == "__main__":
    sys.exit(main())
