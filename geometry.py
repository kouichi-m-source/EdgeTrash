"""画面と帯の計算、設定の読み書き(OSに依存しない部分)。"""
import json
import os
from collections import namedtuple

Monitor = namedtuple("Monitor", "name x y w h primary")
EDGES = ("left", "right", "top", "bottom")
STYLES = ("glow", "hole", "text")
DWELLS = (0.3, 0.5, 1.0, 2.0)
DEFAULT_TEXT = "ごみ箱"
MAX_TEXT = 40
MIN_LEN = 0.03
STRENGTHS = ("weak", "mid", "strong")
HOLE_SIZES = ("small", "mid", "large")
FONT_SIZES = (10, 40)


def edge_span(m, edge):
    """辺に沿った方向の開始座標と長さ。"""
    return (m.y, m.h) if edge in ("left", "right") else (m.x, m.w)


def allowed_segments(monitors, m, edge):
    """その辺のうち、隣の画面に接していない範囲 [(開始, 終了), ...]。"""
    start, length = edge_span(m, edge)
    segs = [(start, start + length)]
    for o in monitors:
        if o.name == m.name:
            continue
        touching = {
            "left": o.x + o.w == m.x,
            "right": o.x == m.x + m.w,
            "top": o.y + o.h == m.y,
            "bottom": o.y == m.y + m.h,
        }[edge]
        if not touching:
            continue
        a, n = edge_span(o, edge)
        b = a + n
        rest = []
        for lo, hi in segs:
            if b <= lo or a >= hi:
                rest.append((lo, hi))
                continue
            if lo < a:
                rest.append((lo, a))
            if b < hi:
                rest.append((b, hi))
        segs = rest
    return segs


def rect_on_edge(m, edge, lo, hi, depth):
    """辺の lo-hi 区間を、内側へ depth だけ広げた矩形 (x, y, w, h)。"""
    if edge == "left":
        return (m.x, lo, depth, hi - lo)
    if edge == "right":
        return (m.x + m.w - depth, lo, depth, hi - lo)
    if edge == "top":
        return (lo, m.y, hi - lo, depth)
    return (lo, m.y + m.h - depth, hi - lo, depth)


def active_segments(monitors, zones):
    """実際に反応する区間 [(monitor, edge, lo, hi), ...]。"""
    by_name = {m.name: m for m in monitors}
    out = []
    for z in zones:
        m = by_name.get(z["monitor"])
        if m is None:
            continue
        start, length = edge_span(m, z["edge"])
        zlo = start + round(z["start"] * length)
        zhi = start + round(z["end"] * length)
        for lo, hi in allowed_segments(monitors, m, z["edge"]):
            a, b = max(lo, zlo), min(hi, zhi)
            if b - a >= 4:
                out.append((m, z["edge"], a, b))
    return out


def contains(rect, px, py):
    x, y, w, h = rect
    return x <= px < x + w and y <= py < y + h


def default_zones(monitors):
    """初期の帯:メイン画面の左辺の下1/4。左辺が全部ふさがる配置なら一番左の画面。"""
    if not monitors:
        return []
    m = next((m for m in monitors if m.primary), monitors[0])
    zone = {"monitor": m.name, "edge": "left", "start": 0.75, "end": 1.0}
    if active_segments(monitors, [zone]):
        return [zone]
    left = min(monitors, key=lambda o: (o.x, -o.y))
    return [dict(zone, monitor=left.name)]


def default_config(monitors):
    return {"zones": default_zones(monitors), "dwell": 0.5, "width": 3,
            "styles": list(STYLES), "color": "#ff3b30", "text": DEFAULT_TEXT,
            "strength": "mid", "hole_size": "large", "hole_follow": False,
            "font": "", "font_size": 20,
            "glow_follow": True, "text_color": "#ffffff", "outline": True}


def clean_config(data, monitors):
    """壊れた値や想定外の値は初期値に置き換える。"""
    cfg = default_config(monitors)
    if not isinstance(data, dict):
        return cfg
    if data.get("dwell") in DWELLS:
        cfg["dwell"] = data["dwell"]
    if isinstance(data.get("width"), int):
        cfg["width"] = min(20, max(1, data["width"]))
    styles = data.get("styles")
    if isinstance(styles, list):
        cfg["styles"] = [s for s in STYLES if s in styles] or ["glow"]
    for key in ("color", "text_color"):
        color = data.get(key)
        if (isinstance(color, str) and len(color) == 7 and color[0] == "#"
                and all(c in "0123456789abcdefABCDEF" for c in color[1:])):
            cfg[key] = color
    for key in ("glow_follow", "outline"):
        if isinstance(data.get(key), bool):
            cfg[key] = data[key]
    text = data.get("text")
    if isinstance(text, str):
        text = "".join(c for c in text if c.isprintable()).strip()[:MAX_TEXT]
        cfg["text"] = text or DEFAULT_TEXT
    if data.get("strength") in STRENGTHS:
        cfg["strength"] = data["strength"]
    if data.get("hole_size") in HOLE_SIZES:
        cfg["hole_size"] = data["hole_size"]
    if isinstance(data.get("hole_follow"), bool):
        cfg["hole_follow"] = data["hole_follow"]
    if isinstance(data.get("font"), str):
        cfg["font"] = data["font"][:200]      # 一覧にない名前は標準の字体で表示する
    if isinstance(data.get("font_size"), int):
        cfg["font_size"] = min(FONT_SIZES[1], max(FONT_SIZES[0], data["font_size"]))
    zones = data.get("zones")
    if isinstance(zones, list):
        good = []
        for z in zones:
            try:
                s, e = float(z["start"]), float(z["end"])
                if z["edge"] in EDGES and 0 <= s < e <= 1:
                    good.append({"monitor": str(z["monitor"]), "edge": z["edge"],
                                 "start": s, "end": e})
            except (KeyError, TypeError, ValueError):
                pass
        cfg["zones"] = good
    return cfg


def load_config(path, monitors):
    try:
        with open(path, encoding="utf-8") as f:
            return clean_config(json.load(f), monitors)
    except (OSError, ValueError):
        return default_config(monitors)


def save_config(path, cfg):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
