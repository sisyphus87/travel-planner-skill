"""Validate and draw only the public-facing, north-up geometry of an outdoor route."""
from html import escape
from math import cos, dist, pi, sin

MAIN = {"walk": "实走图概绘", "plan": "步行规划", "ride": "实骑图概绘", "cycle_plan": "骑行规划"}
COLORS = {"ride": "#116757", "cycle_plan": "#206857", "walk": "#116757", "plan": "#206857", "compare": "#66766f", "spur": "#b44c1c"}


def _pair(p, limit=1_000_000):
    return (isinstance(p, list) and len(p) == 2 and
            all(type(n) in (int, float) and -limit <= n <= limit for n in p))


def validate(m, hike, text, *, cycling=False):
    required = {"source", "stops", "basis", "mode", "pins", "lines"}
    optional = {"labels", "offsets", "legend", "ret", "key"}
    if not isinstance(m, dict) or not required <= m.keys() <= required | optional:
        raise ValueError("路线绘图资料字段不完整或含多余信息")
    if any(m[k] != hike[k] for k in ("stops", "basis", "mode")):
        raise ValueError("路线图与本方案节点、方向或依据不符，请复核后重绘")
    text(m["source"], 24)
    for key in ("legend", "ret"):
        if m.get(key) not in ("", None):
            text(m[key], 100)
    pins, lines = m["pins"], m["lines"]
    if (not isinstance(pins, list) or len(pins) != len(hike["stops"]) or
            not all(map(_pair, pins)) or len(set(map(tuple, pins))) < 2):
        raise ValueError("请逐一核对路线编号和北向相对点位")
    for field in ("labels", "offsets"):
        values = m.get(field, {})
        if not isinstance(values, dict) or not values.keys() <= {str(i+1) for i in range(len(pins))}:
            raise ValueError("标注编号须对应节点")
        for value in values.values():
            if field == "labels":
                text(value, 10)
            elif not _pair(value, 60):
                raise ValueError("标注偏移超出范围")
    if not isinstance(lines, list) or len(lines) > 16:
        raise ValueError("路线图只接受有限的独立路段")
    kinds = set()
    for segment in lines:
        if not isinstance(segment, list) or len(segment) != 2:
            raise ValueError("请提供路段类型和相对点位")
        kind, path = segment
        if (not isinstance(kind, str) or kind not in COLORS or not isinstance(path, list)
                or not 2 <= len(path) <= 1000 or not all(map(_pair, path))
                or len(set(map(tuple, path))) < 2):
            raise ValueError("路线类型或折点无效")
        kinds.add(kind)
    main = kinds & MAIN.keys()
    allowed = {"ride", "cycle_plan"} if cycling else {"walk", "plan"}
    if lines and (len(main) != 1 or not main <= allowed):
        raise ValueError("主线须区分实走、步行规划、实骑和骑行规划，不得混用")
    vertices = {tuple(p) for kind, path in lines if kind != "compare" for p in path}
    if lines and (not set(map(tuple, pins)) <= vertices or len(vertices) <= len(set(map(tuple, pins)))):
        raise ValueError("请保留主线或支线的真实折点，标注落在路线上，勿用景点连线")
    if kinds & {"compare", "spur"} and not m.get("legend"):
        raise ValueError("请在图例中说明支线和对照线")
    return MAIN[next(iter(main))] if lines else ("景点方位 · 骑行路段待核" if cycling else "景点方位 · 点间步道待核")


def _place(point, offset, used, height):
    x, y = (v+d for v, d in zip(point, offset))
    for r in range(0, 181, 6):
        for i in range(16):
            a, b = x+r*cos(i*pi/8), y+r*sin(i*pi/8)
            if 16 <= a <= 304 and 47 <= b <= height-16 and all(dist((a,b), p) >= 29 for p in used):
                return round(a, 1), round(b, 1)
    raise ValueError("路线图编号过密，请合并相邻标注")


def diagram(m, direction):
    # x increases eastwards, y southwards. Keep the same scale on both axes.
    raw = m["pins"] + [p for _, line in m["lines"] for p in line]
    xs, ys = zip(*raw)
    dx, dy = max(xs)-min(xs), max(ys)-min(ys)
    if max(dx, dy) < 1e-9:
        raise ValueError("路线图相对点位过近，请确认比例")
    scale = 256 / max(dx, dy)
    height = max(185, round(dy*scale)+95)

    def project(p):
        return (round(160+(p[0]-min(xs)-dx/2)*scale, 1),
                round(height/2+16+(p[1]-min(ys)-dy/2)*scale, 1))

    points = list(map(project, m["pins"]))
    pins = []
    for i, point in enumerate(points, 1):
        pins.append(_place(point, m.get("offsets", {}).get(str(i), [0, 0]), pins, height))
    source = escape(m["source"])
    svg = [f'<svg viewBox="0 0 320 {height}" role="img" aria-label="{source}，北向上，数字对应下方节点" '
           'fill="#214d43" text-anchor="middle" font-size="14" font-weight="650">',
           f'<rect width="320" height="{height}" rx="12" fill="#f3f6ee"/>',
           f'<text x="12" y="22" text-anchor="start" font-size="{min(14, 266/len(m["source"])):.1f}">{source}</text>',
           '<text x="300" y="17">北</text><path d="M300 21l-6 13 6-3 6 3z"/>']
    paths = []
    for kind, line in m["lines"]:
        path = list(map(project, line))
        paths.extend(path)
        d = "M" + " L".join(f"{x} {y}" for x, y in path)
        dash = ' stroke-dasharray="4 5"' if kind == "compare" else ""
        svg.append(f'<path data-leg="{kind}" d="{d}" stroke="{COLORS[kind]}" stroke-width="3.8" '
                   f'fill="none" stroke-linejoin="round" stroke-linecap="round"{dash}/>')
        if kind in MAIN:
            svg.append(direction(path, pins))
    for (a,b), (x,y) in zip(pins, points):
        if (a,b) != (x,y):
            svg.append(f'<path d="M{x} {y}L{a} {b}" stroke="#385b51"/><circle cx="{x}" cy="{y}" r="3"/>')
    labels = []
    for i, (x,y) in enumerate(pins, 1):
        color = "#934022" if i == len(pins) and m["mode"] != "环线" else "#135744"
        svg.append(f'<g transform="translate({x} {y})"><circle r="13" fill="{color}" stroke="white" '
                   f'stroke-width="2"/><text y="5" fill="white">{i}</text></g>')
        name = m.get("labels", {}).get(str(i))
        if not name:
            continue
        half = 7*len(name)+2
        for a,b in ((x+half+17,y), (x-half-17,y), (x,y+25), (x,y-25)):
            if not (half+4 <= a <= 316-half and 43 <= b <= height-12):
                continue
            if (any(abs(a-u)<half+15 and abs(b-v)<24 for u,v in pins)
                    or any(abs(a-u)<half+hw+4 and abs(b-v)<20 for u,v,hw in labels)
                    or any(abs(a-u)<half+2 and abs(b-v)<12 for u,v in paths)):
                continue
            labels.append((a,b,half))
            svg.append(f'<text x="{a}" y="{b+5}">{escape(name)}</text>')
            break
    return "".join(svg) + "</svg>"
