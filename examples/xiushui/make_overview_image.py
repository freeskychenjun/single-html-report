# -*- coding: utf-8 -*-
"""示例总览里的示意图：河道线 + 测站（合成坐标）→ assets/map_overview.webp。
用法：python examples/xiushui/make_overview_image.py（需 matplotlib、Pillow）"""
import json, pathlib, sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

HERE = pathlib.Path(__file__).resolve().parent   # examples/xiushui
geo = json.load(open(HERE / "data/rivers.geojson", encoding="utf-8"))
pl = json.load(open(HERE / "data/payload.json", encoding="utf-8"))
for f in ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "SimSun"]:
    if any(f == x.name for x in font_manager.fontManager.ttflist):
        plt.rcParams["font.family"] = f; break
plt.rcParams["axes.unicode_minus"] = False

cmap = plt.get_cmap("tab20")
fig, ax = plt.subplots(figsize=(12, 7.5), dpi=140)
for i, ft in enumerate(sorted(geo["features"], key=lambda f: -f["properties"]["len_km"])):
    xs, ys = zip(*ft["geometry"]["coordinates"]); n = ft["properties"]
    lw = 1.0 + 2.2 * (n["len_km"] / 400)
    ax.plot(xs, ys, color=cmap(i % 20), lw=lw, label=f'{n["name"]} {n["len_km"]:.0f} km', solid_capstyle="round")
mk = {"水文": ("^", "#d32f2f", 70), "水位": ("o", "#1565c0", 50), "降水": ("s", "#2e7d32", 36)}
for s in pl["stations"]:
    m, c, sz = mk[s["type"]]
    ax.scatter(s["lon"], s["lat"], marker=m, color=c, s=sz, edgecolor="white", linewidth=0.8, zorder=5)
    ax.annotate(s["name"], (s["lon"], s["lat"]), xytext=(5, 4), textcoords="offset points", fontsize=9, color="#15202e")
ax.set_title("修水水系及测站示意图（合成示意数据）", fontsize=14, pad=10)
ax.set_xlabel("东经"); ax.set_ylabel("北纬"); ax.grid(alpha=.25, ls="--")
ax.set_aspect(1 / 0.885)
ax.legend(fontsize=8, loc="lower left", ncol=2, framealpha=.9)
fig.tight_layout()
fig.savefig(HERE / "assets/map_overview.png", dpi=140)
from PIL import Image
im = Image.open(HERE / "assets/map_overview.png").convert("RGB")
im.save(HERE / "assets/map_overview.webp", "WEBP", quality=80, method=6)
print("map_overview.png", (HERE / "assets/map_overview.png").stat().st_size, "bytes;", "map_overview.webp", (HERE / "assets/map_overview.webp").stat().st_size, "bytes", im.size)
