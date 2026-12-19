"""Validate and render a hiking or outdoor cycling route at its starting point."""
from contextlib import contextmanager
from contextvars import ContextVar
from html import escape
import math
import re
from urllib.parse import urlsplit

if __package__:
    from . import terrain
else:
    import terrain

# Only canonical public track pages, including single/double escaped base64.
TRACK_URL = re.compile(r"https://(?:www\.)?2bulu\.com/track/t-(?:[A-Za-z0-9_+=-]|%(?:25)?(?:2[BbFf]|3[Dd]))+\.htm")
# Only a public detail page can be linked. Sixfoot uses its opaque id as the only query.
PLATFORMS = {"bulu": "两步路", "xingzhe": "行者", "sixfoot": "六只脚"}
PRIORITY = {"hike": ("bulu", "sixfoot"), "cycling": ("xingzhe", "sixfoot")}
DETAILS = {
    "bulu": TRACK_URL,
    "xingzhe": re.compile(r"https://www\.imxingzhe\.com/routes/[1-9][0-9]{0,19}"),
    "sixfoot": re.compile(r"https://www\.foooooot\.com/trip\.html\?id=[A-Za-z0-9_-]{16}"),
}
RETURN = {"往返": "末站折返，原路回起点", "环线": "沿环线回到起点", "穿越": "末站结束，另接返程"}


def _text(value, limit):
    if (not isinstance(value, str) or not value.strip() or len(value) > limit or
            re.search(r"://|[<>\x00-\x1f]|(?:cookie|token|signature|session)\s*[:=]", value, re.I)):
        raise ValueError("路线图文字须简短，不含链接、标签或凭据")


def platform(url):
    if isinstance(url, str) and len(url) <= 512:
        return next((p for p, pattern in DETAILS.items() if pattern.fullmatch(url)), None)
    return None


def check_outdoor_link(url):
    host = (urlsplit(url).hostname or "").rstrip(".")
    if any(host == d or host.endswith("."+d) for d in ("2bulu.com", "imxingzhe.com", "foooooot.com")):
        if not platform(url):
            raise ValueError("户外平台仅接受单条公开路线详情，移除分享参数和凭据")


def check_hike(poi):
    cycling = poi.get("type") == "outdoor_ride"
    if (not cycling and "ride" in poi) or (cycling and "hike" in poi):
        raise ValueError("户外骑行请用 outdoor_ride 与 ride，不与徒步路线混填")
    if not cycling and "hike" not in poi and poi.get("type") != "hike":
        return
    field = "ride" if cycling else "hike"
    h = poi.get(field)
    required = {"title", "mode", "stops", "basis"}
    if not isinstance(h, dict) or not required <= h.keys() <= required | {"track", "marks", "bulu", "reference"}:
        raise ValueError(f"徒步或户外骑行起点必须有 {field} 路线图，填写 title、mode、stops、basis")
    _text(h["title"], 60)
    _text(h["basis"], 180)
    mode, stops = h["mode"], h["stops"]
    if not isinstance(mode, str) or mode not in RETURN or not isinstance(stops, list) or not 2 <= len(stops) <= 12:
        raise ValueError("路线图需要往返、环线或穿越及 2–12 个有序节点")
    for name in stops:
        _text(name, 40)
    if (mode == "环线" and len(stops) < 3 or stops[0].strip() == stops[-1].strip() or
            any(a.strip() == b.strip() for a, b in zip(stops, stops[1:]))):
        raise ValueError("路线节点请按去程或环线顺序写，不重复起点或连续节点")
    if "bulu" in h and ("reference" in h or cycling):
        raise ValueError("bulu 仅供旧版徒步稿单独使用")
    if "reference" in h or "bulu" in h:
        ref = h.get("reference", h.get("bulu"))
        if not isinstance(ref, dict) or set(ref) != {"title", "url", "reason"}:
            raise ValueError("户外推荐需含原题、原链和推荐理由")
        _text(ref["title"], 100)
        _text(ref["reason"], 180)
        allowed = ("bulu",) if "bulu" in h else PRIORITY["cycling" if cycling else "hike"]
        if platform(ref["url"]) not in allowed:
            raise ValueError("仅接受" + "或".join(PLATFORMS[p] for p in allowed) + "公开路线详情原链")
    if "track" not in h and "marks" not in h:
        return
    line, marks = h.get("track"), h.get("marks")
    if not isinstance(line, list) or not 5 <= len(line) <= 1000:
        raise ValueError("实测轨迹需提供 5–1000 个公开轨迹点；缺轨迹请只列节点")
    for point in line:
        if not (isinstance(point, list) and len(point) == 2 and
                all(type(v) in (int, float) for v in point) and 73 <= point[0] <= 136 and 3 <= point[1] <= 54):
            raise ValueError("户外轨迹点只接受国内 WGS84 经纬度二元组")
    loop = mode == "环线"
    if (not isinstance(marks, list) or len(marks) != len(stops) or
            any(type(i) is not int or not 0 <= i < len(line) for i in marks) or
            marks[0] != 0 or sorted(set(marks)) != marks or
            (marks[-1] >= len(line)-1 if loop else marks[-1] != len(line)-1)):
        raise ValueError("marks 必须从 0 严格递增并对应各节点，往返只画到折返点，环线末点另回起点")
    if any(a == b for a, b in zip(line, line[1:])):
        raise ValueError("请去除轨迹里连续重复的点")
    if (line[0] == line[-1]) != loop or len({tuple(line[i]) for i in marks}) < (3 if loop else 2):
        raise ValueError("轨迹首尾与走法不符，环线须有真实闭合点，勿补线")


def _project(line):
    """A local equirectangular projection for a single mountain trail, north up."""
    factor = math.cos(math.radians(sum(y for x, y in line) / len(line)))
    xs, ys = zip(*[(x * factor, -y) for x, y in line])
    west, north = min(xs), min(ys)
    dx, dy = max(xs)-west, max(ys)-north
    scale = 1 / max(dx/246, dy/146, 1e-12)
    return [(146+(x-west-dx/2)*scale, 96+(y-north-dy/2)*scale) for x,y in zip(xs,ys)]


def _pins(points):
    # Keep dense trail junctions attached to their true positions via leader lines.
    used = []
    for x, y in points:
        places = [(x, y)] + [(x+r*math.cos(i*math.pi/8), y+r*math.sin(i*math.pi/8))
                            for r in range(14, 184, 7) for i in range(16)]
        for a,b in places:
            if 13 <= a <= 276 and 13 <= b <= 179 and all(math.dist((a,b), p) >= 26 for p in used):
                used.append((a,b))
                break
        else:
            raise ValueError("路线节点过密，请合并相邻标注")
    return used


def _direction(line, pins):
    """Point along the line without covering a labelled junction."""
    # Even dense polylines with sub-pixel legs need a visible direction.
    for a, b in sorted(zip(line, line[1:]), key=lambda pair: math.dist(*pair), reverse=True):
        if math.dist(a, b) < 0.5:
            break
        x, y = (a[0]+b[0])/2, (a[1]+b[1])/2
        if all(math.dist((x,y), pin) > 21 for pin in pins):
            angle = math.degrees(math.atan2(b[1]-a[1], b[0]-a[0]))
            return (f'<path transform="translate({x:.2f} {y:.2f}) rotate({angle:.2f})" '
                    'd="M-4 -5L3 0L-4 5" fill="none" stroke="#135744" stroke-width="3" '
                    'stroke-linejoin="round"/>')
    return ""


def _diagram(h):
    count = len(h["stops"])
    loop = h["mode"] == "环线"
    line = _project(h["track"])
    stops = [line[i] for i in h["marks"]]
    height = 192
    path = "M" + " L".join(f"{x:.2f} {y:.2f}" for x,y in line)
    extra = '<path fill="#264f47" d="M300 28l-6 10 6-3 6 3z"/><text x="300" y="17">北</text>'
    pins = _pins(stops)
    svg = [f'<svg viewBox="0 0 320 {height}" role="img" aria-label="{escape(h["title"])} · {h["mode"]}" '
           'text-anchor="middle" font-size="15" font-weight="700" fill="#264f47">',
           f'<path d="{path}" fill="none" stroke="#166451" stroke-width="3.5" '
           'stroke-linecap="round" stroke-linejoin="round"/>', extra, _direction(line, pins)]
    for (a,b),(x,y) in zip(pins,stops):
        if (a,b) != (x,y):
            svg.append(f'<path stroke="#385b51" d="M{x:.2f} {y:.2f}L{a:.2f} {b:.2f}"/>'
                       f'<circle cx="{x:.2f}" cy="{y:.2f}" r="3"/>')
    for i,(x,y) in enumerate(pins,1):
        color = "#934022" if i == count and not loop else "#135744"
        svg.append(f'<g transform="translate({x:.2f} {y:.2f})"><circle r="12" fill="{color}" '
                   f'stroke="white" stroke-width="1.5"/><text y="5" fill="white">{i}</text></g>')
    return "".join(svg) + "</svg>"


# Keep custom renderer signatures stable and isolate consecutive and nested builds.
_maps = ContextVar("hiking_maps", default={})


@contextmanager
def route_maps(maps):
    if not isinstance(maps, dict):
        raise ValueError("路线图索引须按路线名组织")
    token = _maps.set(maps)
    try:
        yield
    finally:
        _maps.reset(token)


def _graphic(h, cycling):
    if "track" in h:
        return _diagram(h), ("实骑轨迹简图 · 北向上" if cycling else "轨迹简图 · 北向上"), RETURN[h["mode"]]
    maps = _maps.get()
    title = h["title"]
    key = title if title in maps else title.split(" · ")[-1]
    if key not in maps:
        return "", "路线图待核 · 仅列途经点", RETURN[h["mode"]]
    m = maps[key]
    caption = terrain.validate(m, h, _text, cycling=cycling)
    if m.get("key", key) != key:
        raise ValueError("路线图索引与路线名不一致")
    legend = escape(m["legend"])+"<br>" if m.get("legend") else ""
    return terrain.diagram(m, _direction), legend+caption+" · 北向上", m.get("ret") or RETURN[h["mode"]]


def hike_html(poi, *, online):
    check_hike(poi)
    cycling = "ride" in poi
    h = poi.get("ride") or poi.get("hike")
    if not h:
        return ""
    activity = "骑行" if cycling else "徒步"
    graphic, caption, back = _graphic(h, cycling)
    stops = "".join(f'<li><span>{n}</span>{escape(s)}</li>' for n,s in enumerate(h["stops"],1))
    ref = ""
    if r := h.get("reference") or h.get("bulu"):
        title = PLATFORMS[platform(r["url"])] + " · " + escape(r["title"])
        label = (f'<a href="{escape(r["url"])}" target="_blank" rel="noopener noreferrer">{title} ↗</a>'
                 if online else f'<strong>{title}</strong>')
        ref = f'<div class="hike-ref">{label}<div>{escape(r["reason"])}</div></div>'
    return (f'<figure class="hike"><figcaption>{activity}路线 · {h["mode"]}<strong>{escape(h["title"])}</strong></figcaption>'
            f'<div class="hike-body"><div>{graphic}<small>{caption} · 不作导航</small></div>'
            f'<ol>{stops}</ol></div><div class="hike-return">{escape(back)}</div>'
            f'<div class="hike-basis">{escape(h["basis"])}</div>{ref}</figure>')
