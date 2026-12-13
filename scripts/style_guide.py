#!/usr/bin/env python3
"""将路书样式及插图内联到本地交互版或静态展开版，保留项目自有组件。"""
from __future__ import annotations

import argparse
import base64
from pathlib import Path
import re

ASSETS = Path(__file__).resolve().parents[1] / "assets"
LINK = '<link rel="stylesheet" href="guide.css">'
OLD_DATE = 'Day ${esc(d.day)} · ${esc(d.date)} (${esc(d.weekday)})'


def style_guide(page: str) -> str:
    head, end, body = page.partition("</head>")
    if not end or "<body" not in body:
        raise ValueError("找不到完整的路书 head/body")
    # 只替换本模板及项目注入的旧版全局调色层。保留清单、地图、部署等其它样式。
    head = re.sub(r'<style id="(?:zx-light|zx-force-light|guide-theme)">.*?</style>\s*',
                  "", head, flags=re.S).replace(LINK, "")
    css = (ASSETS / "guide.css").read_text(encoding="utf-8")
    art = base64.b64encode((ASSETS / "landscape.svg").read_bytes()).decode("ascii")
    css = css.replace('"landscape.svg"', '"data:image/svg+xml;base64,' + art + '"')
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
    args = parser.parse_args()
    if args.source.resolve() == args.output.resolve():
        parser.error("请用新文件名输出，保留旧版原件")
    try:
        result = style_guide(args.source.read_text(encoding="utf-8"))
    except ValueError as exc:
        parser.error(str(exc))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(result, encoding="utf-8")


if __name__ == "__main__":
    main()
