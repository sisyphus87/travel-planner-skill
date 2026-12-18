#!/usr/bin/env python3
"""检查攻略所需的能力。默认只查本机，--live 才做有限的在线核验。"""
from __future__ import annotations

import argparse
from datetime import datetime
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from urllib.error import HTTPError
from urllib.parse import urlencode

import ota

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
GROUPS = ("amap", "xhs", "ota", "weather", "web", "guide", "pages")
NAMES = dict(fliggy="飞猪", tongcheng="同程", ctrip="携程", meituan="美团酒旅")


def item(name, status, detail, action=None):
    row = dict(id=name, status=status, detail=detail)
    if action:
        row["action"] = action
    return row


def run(*args, timeout=15):
    # Never forward a child's stderr, account name, response body or private URLs.
    try:
        env = {k: v for k, v in os.environ.items() if k not in ota.KEYS.values()}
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
        if code in ("10001", "10002", "10005", "10006", "10007", "10009", "10012", "401", "403"):
            return item("amap", "blocked", f"高德{stage}授权或权限异常", fix + "。必要时用 python3 scripts/ota.py set-key amap 更新")
        if code in ("10003", "10004", "10010", "10014", "429"):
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
    available = set()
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
            yield item("ota." + kind, "blocked", desc, "核实渠道范围、授权或等额度恢复")
        elif paused:
            yield item("ota." + kind, "limited", desc, "沿用其余渠道，北京时间次日再试受限平台")
        else:
            yield item("ota." + kind, "configured", desc)


def xhs_json(*args):
    try:
        data = json.loads(run(sys.executable, SCRIPTS / "xhs.py", *args, timeout=160) or "{}")
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def xhs(live, local_only):
    setup = "按 references/xhs-shared.md 检查共享服务与账号绑定"
    if not (Path.home() / ".local/share/travel-planner/xhs/state.json").is_file():
        yield item("xhs", "blocked", "未发现小红书共享 MCP", setup)
        return
    if not live:
        yield item("xhs", "configured", "已发现小红书配置，服务与账号待核")
        return
    status = xhs_json("status" if local_only else "preflight")
    tools = status.get("tools") or []
    required = ("check_login_status", "search_feeds", "get_feed_detail")
    if not isinstance(tools, list) or not all(t in tools for t in required):
        yield item("xhs", "blocked", "小红书 MCP、搜索或详情工具未就绪", setup)
        return
    action = status.get("action")
    if action in ("official", "pinned", "build_intel", "check_failed"):
        tag = status.get("latest")
        version = tag if isinstance(tag, str) and re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag) else ""
        yield item("xhs.update", "pending", f"小红书版本检查 {action} {version}", "按共享服务说明处理，不重复登录")
    if "ask_diandian" not in tools:
        yield item("xhs.diandian", "limited", "缺少点点初筛", "检查 MCP 版本，仍须用同一服务核实原帖与评论")
    else:
        yield item("xhs.diandian", "configured", "已发现点点工具，未发送提问")
    result = xhs_json("call", "check_login_status")
    content = result.get("content")
    first = content[0] if isinstance(content, list) and content else None
    message = first.get("text") if isinstance(first, dict) else None
    bound = status.get("account_bound")
    if not isinstance(message, str) or not message.strip():
        yield item("xhs", "blocked", "小红书登录检查未返回有效结果，停止查询", setup)
        return
    if bound is True:
        identity = message.startswith("已登录，小红书号与本机绑定一致：")
    else:
        identity = (bound is False and re.match(r"^(?:✅\s*)?已登录(?:[，,。\s]|$)", message)
                    and not re.search(r"安全验证|验证挑战|未登录|登录失效|访问受限|请.*验证", message))
    if result.get("isError") or not identity:
        yield item("xhs", "blocked", "小红书登录或账号身份未通过，停止查询",
                   "立即弹窗求助，按授权用 python3 scripts/xhs.py login 打开专用窗口，由本人完成登录" if bound else
                   "立即弹窗求助，按 references/xhs-shared.md 用当前版本配套的登录程序由本人完成验证")
        return
    yield item("xhs", "verified", "原帖搜索与详情工具已列出，" + ("绑定账号一致" if bound else "已登录，未启用绑定保护"))


def guide():
    assets = ("template.html", "offline.html", "guide.css", "food.css", "food.js",
              "companion.js", "companion.css", "ledger.js", "ledger.css", "ledger.html",
              "preparation.js", "preparation.css", "reading.js", "weather-web.js",
              "weather-ui.js", "weather.css", "map.js")
    if (run(sys.executable, SCRIPTS / "build_guide.py", "--help") is None or
            not all((ROOT / "assets" / name).is_file() for name in assets) or
            not all((SCRIPTS / name).is_file() for name in ("rail_sales.py", "review_feedback.py", "check_preparation.cjs"))):
        yield item("guide", "blocked", "路书与准备页生成器或资源缺失", "检查 Python 环境与 Skill 安装完整性")
    else:
        yield item("guide", "verified", "路书与准备页生成器、校验模块和模板资源已加载或就绪")
    if run("node", SCRIPTS / "check_guide.cjs", "--probe", timeout=30) is None:
        yield item("guide.qa", "limited", "浏览器自动验收不可用", "检查 Node、Playwright 和 Chrome，或按规范手验")
    else:
        yield item("guide.qa", "verified", "可启动独立验收浏览器，成品仍须逐页验收")


def pages(live):
    import publish_pages
    try:
        if not publish_pages.settings():
            return item("pages", "skipped", "未启用自动同步，默认本地交付")
    except (OSError, ValueError, publish_pages.PublicationError):
        return item("pages", "limited", "发布配置不可用", "检查 pages.json 格式、所有者与权限 600")
    if not all(shutil.which(tool) for tool in ("git", "gh", "curl")):
        return item("pages", "limited", "缺少发布工具", "检查 git、gh、curl")
    if not live:
        return item("pages", "configured", "已启用 Pages，授权待核")
    if run(sys.executable, SCRIPTS / "publish_pages.py", "--check", timeout=45) is None:
        return item("pages", "limited", "未确认 Pages 权限或来源", "检查网络、gh 登录和授权仓库，保留配套本地文件")
    return item("pages", "verified", "Pages 权限及来源已核，未发布")


def check(groups=GROUPS, *, live=False, local_only=False, kinds=None, providers=None):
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
                for code, name in (("official", "官方公告、交通运营方和气象台"),
                                   ("reviews", "酒店分店住客中差评正文"), ("food", "美团餐饮页面")):
                    if kinds and set(groups) <= {"ota", "web"} and (
                            code == "food" or (code == "reviews" and "hotel" not in kinds)):
                        continue
                    rows.append(item("web." + code, "pending", name, "由 Agent 核实网页访问能力，首次实际打开再核正文"))
            elif group == "guide":
                rows.extend(guide())
            elif group == "pages":
                rows.append(item("pages", "skipped", "仅本地交付") if local_only else pages(live))
        except (OSError, ValueError, TypeError, ImportError, RuntimeError):
            rows.append(item(group, "blocked", "预检未完成", "检查对应模块的安装和运行环境"))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="实测高德公开点位与步行，核小红书登录及已开启的 Pages 权限")
    parser.add_argument("--local-only", action="store_true", help="跳过 Pages 及 GitHub 版本检查，仍按 --live 检查其他项")
    parser.add_argument("--only", nargs="+", choices=GROUPS, help="只查本轮涉及的模块，默认查全部")
    parser.add_argument("--kinds", nargs="+", choices=ota.KINDS, help="仅检查所需 OTA 品类")
    parser.add_argument("--providers", nargs="+", choices=ota.OTA, help="仅检查用户指定的渠道")
    args = parser.parse_args()
    rows = check(tuple(dict.fromkeys(args.only or GROUPS)), live=args.live, local_only=args.local_only,
                 kinds=args.kinds, providers=args.providers)
    print(json.dumps(rows, ensure_ascii=False, indent=2))
    flags = {row["status"] for row in rows}
    return 2 if "blocked" in flags else 1 if "limited" in flags else 0


if __name__ == "__main__":
    sys.exit(main())
