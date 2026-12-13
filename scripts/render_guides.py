"""Daily notes shared by interactive, static and text guides. Never fetch or infer links."""
from __future__ import annotations

from html import escape
from urllib.parse import urlsplit, parse_qsl


def texts(value, field):
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(s, str) or not s.strip() for s in value):
        raise ValueError(f"{field} 应为非空文字组成的数组")
    return list(dict.fromkeys(s.strip() for s in value))


def daily_guide(day):
    guide = day.get("guide", {})
    if not isinstance(guide, dict):
        raise ValueError("每日 guide 应为对象")
    tips = texts(guide.get("tips"), "guide.tips")
    links = []
    if not isinstance(guide.get("links", []), list):
        raise ValueError("guide.links 应为原帖数组")
    for entry in guide.get("links", []):
        if not isinstance(entry, dict):
            raise ValueError("guide.links 需要 title 和 url")
        title, url = entry.get("title"), entry.get("url")
        if not all(isinstance(x, str) and x.strip() for x in (title, url)):
            raise ValueError("请填写笔记标题和对应原帖链接")
        u = urlsplit(url)
        if (u.scheme != "https" or not u.hostname or u.username is not None or u.port is not None
                or not (u.hostname in {"xhslink.com", "xiaohongshu.com"} or
                        u.hostname.endswith((".xiaohongshu.com", ".xhslink.com")))
                or not u.path.strip("/") or any(c.isspace() or c in '<>\\()' for c in url)):
            raise ValueError("每日笔记需要有效的小红书 HTTPS 原帖或短链接")
        if any(k.lower() in {"xsec_token", "token", "access_token", "cookie", "signature", "session"}
               for k,_ in parse_qsl(u.query, keep_blank_values=True)):
            raise ValueError("请使用无签名或凭据的公开笔记链接")
        if url in [pair[1] for pair in links]:
            raise ValueError("请去除当天重复的笔记链接")
        links.append((title.strip(), url))
    # Old trips may have practical notes but no verified, day-specific sources.
    if not tips and not links:
        tips = [f"{p['name']} · {p['why']}" for p in day.get("pois", [])
                if p.get("why") and p.get("name") and p.get("why") != p.get("note")][:3]
    return tips, links


def guide_html(day, *, interactive):
    tips, links = daily_guide(day)
    if not tips and not links:
        return ""
    heading = "小红书攻略与原帖" if links else "游览提示"
    body = "".join(f"<p>{escape(s)}</p>" for s in tips)
    if links:
        notes = "".join(f'<a href="{escape(url)}" target="_blank" rel="noopener noreferrer">{escape(name)} ↗</a>'
                        for name, url in links)
        body += f'<div class="zx-xhs-links">{notes}</div>'
    body = f'<div class="zx-xhs-body">{body}</div>'
    if interactive:
        return f'<details class="zx-xhs"><summary>{heading}</summary>{body}</details>'
    return f'<section class="zx-xhs"><h3>{heading}</h3>{body}</section>'
