#!/usr/bin/env python3
"""将路书样式及插图内联到本地交互版或静态展开版，保留项目自有组件。"""
from __future__ import annotations

import argparse
import base64
import json
from xml.etree import ElementTree
from pathlib import Path
import re

ASSETS = Path(__file__).resolve().parents[1] / "assets"
LINK = '<link rel="stylesheet" href="guide.css">'
OLD_DATE = 'Day ${esc(d.day)} · ${esc(d.date)} (${esc(d.weekday)})'


def luminance(color: str) -> float:
    if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise ValueError("配色请使用 #RRGGBB")
    channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return sum(w * (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
               for w, c in zip((0.2126, 0.7152, 0.0722), channels))


def trip_design(path, trip, explicit=None):
    """Accept only the matching trip sidecar or an intentionally supplied design."""
    design = explicit or path.with_suffix(".design.json")
    if not explicit and not design.exists():
        return None
    if design.is_symlink():
        raise ValueError("设计文件不能是其他行程的链接")
    theme = json.loads(design.read_text(encoding="utf-8"))
    if not isinstance(theme, dict) or theme.get("trip_id") != trip.get("trip_id"):
        raise ValueError("设计文件与行程 trip_id 不一致，请核对本次封面")
    return design


def design_css(path: Path | None) -> str:
    """Read only the trip's presentation settings, never its booking or user data."""
    theme = json.loads(path.read_text(encoding="utf-8")) if path else {}
    if not isinstance(theme, dict) or theme.keys() - {"trip_id", "art", "ink", "paper", "accent", "highlight", "font", "layout"}:
        raise ValueError("请检查路书设计文件字段")
    paper = theme.get("paper", "#f2f2ef")
    colors = [theme.get(k, v) for k, v in (("ink", "#273640"), ("accent", "#315568"), ("highlight", "#934628"))]
    light = luminance(paper)
    if light < .78 or any((light + .05) / (luminance(c) + .05) < 4.5 for c in colors):
        raise ValueError("请使用浅色底，标题、强调色与底色对比度至少 4.5:1")
    ink, accent, highlight = colors
    font = theme.get("font", "sans")
    layout = theme.get("layout", "split")
    if font not in ("serif", "sans") or layout not in ("split", "band"):
        raise ValueError("font 只能是 serif/sans，layout 只能是 split/band")
    css = (f":root{{--ink:{ink};--fg:{ink};--accent:{accent};--accent-hover:{ink};"
           f"--rust:{highlight};--cover-paper:{paper};--accent-soft:{paper};"
           f"--bg-soft:{paper};--bg:#f8f8f6;--bg-elevated:#fff;--fg-muted:#525c64;"
           "--line:#dedfdd;--line-strong:#c4c8c9;")
    if font == "sans":
        css += '--serif:system-ui,"PingFang SC","Microsoft YaHei",sans-serif;'
    if "art" not in theme:
        return css + "--cover-height:0px;--art:0px;}header.hero,.w>header{--side:var(--inset);--bottom:24px;}"
    name = theme["art"]
    if not isinstance(name, str) or not name or Path(name).name != name:
        raise ValueError("封面必须为设计文件同目录的本地图片")
    art = path.parent / name
    if art.is_symlink() or not art.is_file() or art.stat().st_size > 3_000_000:
        raise ValueError("封面必须是同目录不超过 3 MB 的普通图片文件")
    data = art.read_bytes()
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "png"
    elif data.startswith(b"\xff\xd8\xff"):
        mime = "jpeg"
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        mime = "webp"
    else:
        try:
            root = ElementTree.fromstring(data)
        except ElementTree.ParseError as exc:
            raise ValueError("需要 SVG、PNG、JPEG 或 WebP 图片") from exc
        if root.tag != "{http://www.w3.org/2000/svg}svg":
            raise ValueError("无效的 SVG 封面")
        mime = "svg+xml"
    encoded = base64.b64encode(data).decode("ascii")
    css += f'--cover-art:url("data:image/{mime};base64,{encoded}");}}'
    if layout == "band":
        css += '@media(max-width:760px){header.hero,.w>header{--art:clamp(86px,29vw,210px);}}'
        css += '@media(min-width:761px){header.hero,.w>header{--side:var(--inset);--bottom:160px;--cover-size:100% 148px;}}'
    return css


def style_guide(page: str, design: Path | None = None) -> str:
    head, end, body = page.partition("</head>")
    if not end or "<body" not in body:
        raise ValueError("找不到完整的路书 head/body")
    # 同一份成品追加清单再排版时保留已选样式，老版固定山水没有该标记。
    old = re.search(r'<style id="guide-theme">[^<]*?/\* trip-design \*/\n([^<]*)</style>', head)
    custom = old[1] if old and design is None else design_css(design)
    # 只替换本模板及项目注入的旧版全局调色层。保留清单、地图、部署等其它样式。
    head = re.sub(r'<style id="(?:zx-light|zx-force-light|guide-theme)">.*?</style>\s*',
                  "", head, flags=re.S).replace(LINK, "")
    css = (ASSETS / "guide.css").read_text(encoding="utf-8")
    if 'id="food-panel"' in body or 'class="sec fd-offline"' in body:
        css += (ASSETS / "food.css").read_text(encoding="utf-8")
    css += "/* trip-design */\n" + custom
    head = head.rstrip() + '\n  <style id="guide-theme">\n' + css + '</style>\n'

    # 少数单日展开版没有 header。只包裹相邻的标题和日期，保留原文。
    body = re.sub(r'(<main>\s*)(<h1>[^<]*</h1>\s*<div class="meta">[^<]*</div>)',
                  r'\1<header class="hero">\2</header>', body, count=1)
    body = re.sub(r'(<h1>[^<]+?)(（[^<>（）]{6,}）)(</h1>)',
                  r'\1<span class="guide-subtitle">\2</span>\3', body, count=1)
    # 在多城题头中让城市组整体换行，避免将地名拆到两行。
    body = re.sub(r'(<p class="meta">[^<]*?) (· [^<]*?) · ([^<]{9,})(</p>)',
                  r'\1 <span class="guide-duration">\2</span><span class="guide-area">\3</span>\4', body, count=1)
    if 'id="drawer-toggle"' in body and "button.drawer-toggle" not in head:
        body = body.replace('<header class="hero">', '<header class="hero guide-legacy-drawer">', 1)
    # 旧版单行日期与新模板同排版，缺星期时不显示空括号。
    date = "Day ${esc(d.day)} · ${esc(d.date)}${d.weekday ? ' (' + esc(d.weekday) + ')' : ''}"
    body = body.replace('<h3>' + OLD_DATE + ' · ',
                        '<h3><span class="guide-date">' + date + '</span>', 1)
    return head + end + body


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("-o", "--output", required=True, type=Path)
    parser.add_argument("--design", type=Path, help="按本次行程准备的设计 JSON")
    args = parser.parse_args()
    if args.source.resolve() == args.output.resolve():
        parser.error("请用新文件名输出，保留旧版原件")
    try:
        result = style_guide(args.source.read_text(encoding="utf-8"), args.design)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(result, encoding="utf-8")


if __name__ == "__main__":
    main()
