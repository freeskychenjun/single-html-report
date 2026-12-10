# -*- coding: utf-8 -*-
"""GeoJSON 几何简化（Douglas-Peucker，纯 Python）+ 坐标精度收敛。

用法：
  python simplify_geojson.py --in a.geojson --out b.geojson [--tolerance 0.0008] [--precision 5]
容差单位为度（0.0008° ≈ 80 m，适合页面最大缩放级 z13）。
"""
import argparse, io, json, math, pathlib, sys



def _perp_dist(p, a, b) -> float:
    (x, y), (x1, y1), (x2, y2) = p, a, b
    dx, dy = x2 - x1, y2 - y1
    if dx == 0 and dy == 0:
        return math.hypot(x - x1, y - y1)
    t = ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy)
    t = 0.0 if t < 0 else 1.0 if t > 1 else t
    return math.hypot(x - (x1 + t * dx), y - (y1 + t * dy))


def simplify_indices(coords, tolerance: float):
    """Douglas-Peucker：返回保留点的索引（升序，含首尾）。"""
    if len(coords) <= 2 or tolerance <= 0:
        return list(range(len(coords)))
    keep = [False] * len(coords)
    keep[0] = keep[-1] = True
    stack = [(0, len(coords) - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        best, bidx = -1.0, -1
        for k in range(i + 1, j):
            d = _perp_dist(coords[k], coords[i], coords[j])
            if d > best:
                best, bidx = d, k
        if best > tolerance:
            keep[bidx] = True
            stack.append((i, bidx)); stack.append((bidx, j))
    return [k for k, flag in enumerate(keep) if flag]


def simplify(coords, tolerance: float):
    """coords: [(x, y), ...] → 保留首尾的 DP 简化结果（新列表）。"""
    idx = simplify_indices(coords, tolerance)
    return [coords[k] for k in idx]


def _is_point(obj):
    return isinstance(obj, list) and len(obj) >= 2 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in obj[:2])


def round_coords(obj, precision: int):
    """递归：坐标点 [lng, lat, ...] 只四舍五入前两位；其他列表继续递归；字典只处理 geometry。"""
    if _is_point(obj):
        return [round(obj[0], precision), round(obj[1], precision)] + obj[2:]
    if isinstance(obj, list):
        return [round_coords(x, precision) for x in obj]
    if isinstance(obj, dict) and obj.get("type") == "Feature":
        return {**obj, "geometry": round_coords(obj.get("geometry"), precision)}
    if isinstance(obj, dict) and "coordinates" in obj:
        return {**obj, "coordinates": round_coords(obj["coordinates"], precision)}
    if isinstance(obj, dict) and obj.get("type") == "FeatureCollection":
        return {**obj, "features": [round_coords(f, precision) for f in obj.get("features", [])]}
    return obj


def _map_lines(coords, fn):
    """对任意嵌套层级的线坐标应用 fn（最内层是点列表）。"""
    if coords and _is_point(coords[0]):
        return fn(coords)
    return [_map_lines(c, fn) for c in coords]


def count_points(obj) -> int:
    if _is_point(obj):
        return 1
    if isinstance(obj, list):
        return sum(count_points(c) for c in obj)
    if isinstance(obj, dict):
        return sum(count_points(obj[k]) for k in ("coordinates", "geometry", "features") if k in obj)
    return 0


def _simplify_line(pts, tolerance, precision):
    """按保留索引取原始点，附加维度（z 等）随点走。"""
    idx = simplify_indices([(p[0], p[1]) for p in pts], tolerance)
    return [[round(pts[k][0], precision), round(pts[k][1], precision)] + list(pts[k][2:]) for k in idx]


def _simplify_ring(ring, tolerance, precision):
    """面环：简化后若少于 4 点或不闭合则回退原环（只做精度收敛）。返回 (新环, 是否回退)。"""
    out = _simplify_line(ring, tolerance, precision)
    if len(out) < 4 or out[0][:2] != out[-1][:2]:
        return [[round(p[0], precision), round(p[1], precision)] + list(p[2:]) for p in ring], True
    return out, False


def do_geom(g, tolerance: float, precision: int):
    """按几何类型分派：点只取整，线/面走 DP，GeometryCollection 递归。"""
    gt = (g or {}).get("type", "")
    if gt == "GeometryCollection":
        return {**g, "geometries": [do_geom(x, tolerance, precision) for x in g.get("geometries", [])]}
    if "coordinates" not in (g or {}):
        return g
    c = g["coordinates"]
    if gt == "Point":
        return {**g, "coordinates": round_coords(c, precision)}
    if gt == "MultiPoint":
        return {**g, "coordinates": [round_coords(p, precision) for p in c]}
    if gt == "LineString":
        return {**g, "coordinates": _simplify_line(c, tolerance, precision)}
    if gt == "MultiLineString":
        return {**g, "coordinates": [_simplify_line(line, tolerance, precision) for line in c]}
    if gt == "Polygon":
        rings = [_simplify_ring(ring, tolerance, precision) for ring in c]
        g = {**g, "coordinates": [r for r, _ in rings]}
        if any(fb for _, fb in rings):
            g = {**g, "_fallback": sum(fb for _, fb in rings)}
        return g
    if gt == "MultiPolygon":
        polys = [[_simplify_ring(ring, tolerance, precision) for ring in poly] for poly in c]
        g = {**g, "coordinates": [[r for r, _ in poly] for poly in polys]}
        if any(fb for poly in polys for _, fb in poly):
            g = {**g, "_fallback": sum(fb for poly in polys for _, fb in poly)}
        return g
    return {**g, "coordinates": _map_lines(c, lambda pts: _simplify_line(pts, tolerance, precision))}


CHINA_LNG, CHINA_LAT = (73.0, 136.0), (3.0, 54.0)


def extent_problems(obj, limit: int = 5):
    """抽查坐标是否在中国范围内：不在范围多半是经纬度顺序颠倒或坐标系不对。返回问题描述列表。"""
    bad = []

    def walk(o):
        if len(bad) >= limit:
            return
        if _is_point(o):
            lng, lat = o[0], o[1]
            if not (CHINA_LNG[0] <= lng <= CHINA_LNG[1] and CHINA_LAT[0] <= lat <= CHINA_LAT[1]):
                bad.append(f"[{lng}, {lat}] 不在中国经纬度范围内（经度 {CHINA_LNG[0]}–{CHINA_LNG[1]}，纬度 {CHINA_LAT[0]}–{CHINA_LAT[1]}）——检查经纬度顺序或坐标系")
            return
        if isinstance(o, list):
            for x in o:
                walk(x)
        elif isinstance(o, dict):
            for k in ("coordinates", "geometry", "features", "geometries"):
                if k in o:
                    walk(o[k])

    walk(obj)
    return bad


def process(obj, tolerance: float, precision: int):
    """对 FeatureCollection / Feature / 几何做 DP 简化 + 精度收敛；返回新对象。"""
    if obj.get("type") == "FeatureCollection":
        return {**obj, "features": [{**f, "geometry": do_geom(f.get("geometry"), tolerance, precision)} if "geometry" in f else f for f in obj.get("features", [])]}
    if obj.get("type") == "Feature":
        return {**obj, "geometry": do_geom(obj.get("geometry"), tolerance, precision)}
    return do_geom(obj, tolerance, precision)


def pop_fallbacks(obj) -> int:
    """统计并剥离 do_geom 写入的 _fallback 内部标记，返回回退的环数。"""
    n = 0
    def walk(o):
        nonlocal n
        if isinstance(o, dict):
            if o.get("_fallback"):
                n += o["_fallback"]; o.pop("_fallback", None)
            for v in o.values(): walk(v)
        elif isinstance(o, list):
            for v in o: walk(v)
    walk(obj); return n


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="GeoJSON 简化 + 坐标精度")
    ap.add_argument("--in", dest="inp", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--tolerance", type=float, default=0.0008); ap.add_argument("--precision", type=int, default=5)
    a = ap.parse_args(argv)
    src = json.loads(pathlib.Path(a.inp).read_text("utf-8"))
    out = process(src, a.tolerance, a.precision)
    fb = pop_fallbacks(out)
    dst = pathlib.Path(a.out); dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), "utf-8", newline="\n")
    for msg in extent_problems(out):
        print(f"  [警告] {msg}")
    print(f"点数 {count_points(src):,} → {count_points(out):,}；字节 {pathlib.Path(a.inp).stat().st_size:,} → {dst.stat().st_size:,}；tolerance={a.tolerance} precision={a.precision}" + (f"；{fb} 个小环过简已回退原环" if fb else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
