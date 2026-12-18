"""Place reviewed notes beside the stop they describe, without network requests."""
from __future__ import annotations

from datetime import date
from html import escape
from urllib.parse import urlsplit
import re


if __package__:
    from .hiking import check_hike
else:
    from hiking import check_hike


def texts(value, field):
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(s, str) or not s.strip() for s in value):
        raise ValueError(f"{field} 应为非空文字组成的数组")
    return list(dict.fromkeys(s.strip() for s in value))


def plain(value, field):
    if (not isinstance(value, str) or not value.strip() or
            re.search(r"(?i)://|(?:xsec_token|cookie|signature|session|token)\s*[:=]", value)):
        raise ValueError(f"{field} 只接受不含网址或凭据的非空文字")
    return value.strip()


def check_reading(r):
    required = {"note_id", "title", "label", "reason", "date"}
    if not isinstance(r, dict) or not required <= r.keys() or r.keys() - required - {"likes", "asof"}:
        raise ValueError("reading 需要 note_id、原题 title、短标题 label、要点 reason 和发布日期 date")
    if not isinstance(r["note_id"], str) or not re.fullmatch("[a-f0-9]{24}", r["note_id"]):
        raise ValueError("请核对小红书原帖 ID")
    for key in ("title", "label", "reason"):
        plain(r[key], "reading." + key)
    for key in ("date", "asof"):
        if key in r:
            try:
                if date.fromisoformat(r[key]).isoformat() != r[key]:
                    raise ValueError
            except (ValueError, TypeError):
                raise ValueError(f"reading.{key} 应为 YYYY-MM-DD") from None
    if ("likes" in r) != ("asof" in r) or ("likes" in r and (
            not re.fullmatch(r"0|[1-9][0-9]*", str(r["likes"])) or r["asof"] < r["date"])):
        raise ValueError("点赞数与核实日期须成对填写，核实日期不能早于发帖日")


def comparison_link(trip):
    if "comparison_url" not in trip:
        return ""
    path = trip["comparison_url"]
    if not isinstance(path, str) or not re.fullmatch(
            r"(?:(?:\.\.?/)?[a-zA-Z0-9_-]+/(?:index\.html)?|(?:\.\.?/)?index\.html|\.\./)", path):
        raise ValueError("comparison_url 仅支持本站相对目录或 index.html，最多返回上一级")
    return f'<a class="comparison-back" href="{escape(path)}">‹ 路线对照</a>'


# Legacy day.guide has no per-note summary. Preserve its titles and confirmed
# direct links without presenting keyword searches as selected articles.
def guide_slots(day):
    guide = day.get("guide", {})
    if not isinstance(guide, dict) or not isinstance(guide.get("links", []), list):
        raise ValueError("每日 guide 应为对象，links 应为原帖数组")
    pois = day.get("pois", [])
    slots = {None: []}
    seen = set()
    for p in pois:
        if not isinstance(p, dict):
            raise ValueError("站点应为对象")
        check_hike(p)
        if "xhs_query" in p or "xhs_url" in p:
            raise ValueError("请将旧搜索按钮改成已核实的 reading，缺合适原帖则省略")
        idx = p.get("idx")
        if idx is not None and (type(idx) is not int or idx < 1):
            raise ValueError("站点编号应为正整数")
        slot = slots.setdefault(idx, [])
        if "visit_tip" in p:
            tip = plain(p["visit_tip"], "visit_tip")
            if tip not in (p.get("note"), p.get("why")):
                slot.append((tip, None))
        if "reading" in p:
            r = p["reading"]
            check_reading(r)
            if type(idx) is not int or idx < 1 or r["note_id"] in seen:
                raise ValueError("精选原帖需关联唯一的当日站点，不能重复")
            seen.add(r["note_id"])

    def place(title, url=None, idx=None):
        if idx is None:
            matches = [p.get("idx") for p in pois if p.get("name") and p["name"] in title]
            idx = matches[0] if len(matches) == 1 else None
        if idx is not None and (type(idx) is not int or idx not in slots):
            raise ValueError("guide.links.poi_idx 未对应当天站点")
        if (title, url) not in slots[idx]:
            slots[idx].append((title, url))

    for tip in texts(guide.get("tips"), "guide.tips"):
        place(tip)
    for entry in guide.get("links", []):
        if not isinstance(entry, dict) or entry.keys() - {"title", "url", "poi_idx"}:
            raise ValueError("guide.links 需要 title 和 url，可选 poi_idx")
        title = plain(entry.get("title"), "guide.links.title")
        url = entry.get("url")
        match = isinstance(url, str) and re.fullmatch(
            r"https://(?:(?:www\.)?xiaohongshu\.com/(?:explore|discovery/item)/([a-f0-9]{24})"
            r"|(?:www\.)?xhslink\.com/(?:[a-z]/)?([a-zA-Z0-9_-]+))/?", url)
        if not match:
            raise ValueError("请使用无查询串、无签名且核实可打开的小红书原帖或短链接")
        key = match[1] or match[2]
        if key in seen:
            raise ValueError("请去除当天重复的笔记链接")
        seen.add(key)
        place(title, url, entry.get("poi_idx"))
    return slots


def slot_html(items, *, interactive):
    body = []
    for text, url in items:
        if url and interactive:
            body.append(f'<a class="xhs-link" href="{escape(url)}" target="_blank" rel="noopener noreferrer">{escape(text)} ↗</a>')
        else:
            prefix = "小红书原题 · " if url else ""
            body.append(f'<p class="visit-note">{prefix}{escape(text)}</p>')
    return "".join(body)


def reading_text(r):
    return (f'<aside class="book-tip"><b>小红书选读 · {escape(r["label"])}</b>'
            f'<p>{escape(r["reason"])}</p><small>《{escape(r["title"])}》 · {r["date"]}</small></aside>')


def day_context(day):
    meta = [str(day[k]) for k in ("group_label", "effort") if day.get(k)]
    if day.get("finish"):
        meta.append("收尾 · " + str(day["finish"]))
    line = f'<p class="day-effort">{escape("　".join(meta))}</p>' if meta else ""
    priority = day.get("priority")
    if isinstance(priority, str) and priority.strip():
        line += f'<p class="day-priority">{escape(priority)}</p>'
    return line


def day_sources(day):
    """Optional public notices only. Reading cards have their own verified IDs."""
    links = []
    for entry in day.get("references") or []:
        if not isinstance(entry, dict) or not entry.get("title") or not entry.get("url"):
            continue
        url = entry["url"]
        if not isinstance(url, str) or not url.startswith("https://"):
            continue
        u = urlsplit(url)
        if (u.scheme != "https" or not u.hostname or u.username is not None or
                re.search(r"[\\<>\s]", url) or
                re.search(r"(^|[.])(xiaohongshu|xhslink)[.]com[.]?$", u.hostname)):
            continue
        label = " · ".join(str(entry[k]) for k in ("site", "title", "date") if entry.get(k))
        links.append(f'<a target="_blank" rel="noopener noreferrer" href="{escape(url)}">{escape(label)} ↗</a>')
    if not links:
        return ""
    return '<nav class="day-references" aria-label="当日参考资料">' + "".join(links) + '</nav>'
