# -*- coding: utf-8 -*-
"""生成示例用的合成数据（替代真实水文资料，公开仓库不得包含实测数据）。

规则：保留测站名、河流名、站码、河道几何（公开基础地理信息）与数据结构；
      数值按真实量级参数化生成 + 固定随机种子的噪声，测站坐标沿所在河道线平移 3–6 km。
用法：python examples/xiushui/make_synthetic_data.py   → 覆盖 data/payload.json
"""
import json, math, pathlib, random

HERE = pathlib.Path(__file__).resolve().parent
random.seed(20241210)
P = json.loads((HERE / "data" / "payload.json").read_text("utf-8"))
G = json.loads((HERE / "data" / "rivers.geojson").read_text("utf-8"))
LINES = {f["properties"]["name"]: f["geometry"]["coordinates"] for f in G["features"]}


def nearest_on_line(name, lon, lat):
    pts = LINES.get(name) or next(iter(LINES.values()))
    return min(range(len(pts)), key=lambda i: (pts[i][0] - lon) ** 2 + (pts[i][1] - lat) ** 2), pts


RIVER_ALIAS = {"南潦水": "潦河", "南河": "北潦河", "修水": "修水", "北潦河": "北潦河"}   # 站表的河流名 → 河道线数据的名字


def shift_station(s):
    river = RIVER_ALIAS.get((P["info"].get(s["name"]) or {}).get("river") or "", "修水")
    i, pts = nearest_on_line(river, s["lon"], s["lat"])
    j = min(max(i + random.choice([-60, -40, -25, 25, 40, 60]), 0), len(pts) - 1)
    return {**s, "lon": round(pts[j][0], 5), "lat": round(pts[j][1], 5)}


def curve(days, pts):
    """分段线性插值 + 平滑（用于水位/流量过程线）。pts: [(day_index, value)]"""
    out, n = [], len(days)
    for d in range(n):
        for (d0, v0), (d1, v1) in zip(pts, pts[1:]):
            if d0 <= d <= d1:
                t = (d - d0) / (d1 - d0); t = t * t * (3 - 2 * t)
                out.append(v0 + (v1 - v0) * t); break
    return out


def synth_series():
    days = [f"2024-06-{d:02d}" for d in range(1, 31)] + [f"2024-07-{d:02d}" for d in range(1, 32)]
    wl = curve(range(61), [(0, 15.6), (18, 15.9), (21, 16.4), (24, 19.8), (27, 17.6), (30, 19.5), (32, 24.6), (36, 21.0), (41, 18.3), (46, 17.4), (60, 17.1)])
    q = curve(range(61), [(0, 78), (18, 95), (21, 260), (24, 1850), (27, 780), (30, 1400), (32, 3860), (36, 2450), (41, 1100), (46, 620), (60, 540)])
    wl = [round(v + random.uniform(-0.04, 0.04), 2) for v in wl]
    q = [round(v * random.uniform(0.97, 1.03), 1) for v in q]
    rain_days = sorted(random.sample(range(3, 58), 29))
    rain = [{"d": days[d], "v": round(random.choice([0.5, 1.2, 3.5, 8, 15, 28, 45, 60, 75]) * random.uniform(0.9, 1.1), 1)} for d in rain_days]
    flood = []
    for (m0, d0, peak_wl, peak_q, hours) in [(6, 15, 59.4, 310, 70), (6, 24, 60.1, 480, 66), (7, 1, 60.5, 560, 96)]:
        base_wl, base_q = 58.2, 32
        for h in range(hours):
            x = h / (hours - 1); shape = math.sin(math.pi * x) ** 2.2
            t = f"2024-{m0:02d}-{d0 + h // 24:02d} {h % 24:02d}:00"
            flood.append({"t": t, "wl": round(base_wl + (peak_wl - base_wl) * shape + random.uniform(-0.03, 0.03), 2), "q": round(base_q + (peak_q - base_q) * shape + random.uniform(-2, 2), 1)})
    return {"虬津": {"wl": [{"d": d, "v": v} for d, v in zip(days, wl)], "q": [{"d": d, "v": v} for d, v in zip(days, q)]},
            "永修雨": {"rain": rain}, "靖安": {"flood": flood}}, days


if __name__ == "__main__":
    series, days = synth_series()
    out = {"stations": [shift_station(s) for s in P["stations"]], "series": series, "info": P["info"], "period": [days[0], days[-1]],
           "_note": "合成示意数据：站点、河流、站码为真实公开信息，坐标已沿河道平移，数值为参数化生成，不代表任何实测资料。生成脚本 make_synthetic_data.py（seed=20241210）。"}
    (HERE / "data" / "payload.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), "utf-8", newline="\n")
    print("payload.json 已生成（合成）:", len(out["stations"]), "站；虬津 61 天；靖安洪水要素", len(series["靖安"]["flood"]), "条；永修雨日", len(series["永修雨"]["rain"]))
