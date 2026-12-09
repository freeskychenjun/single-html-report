# vendor 库清单

全部本地内联，产物零外链。更新时改下表并重跑 `python -m unittest discover -s tests -v`。

| 库 | 版本 | 许可 | 来源 | 下载日期 | 用途 |
|---|---|---|---|---|---|
| Leaflet（leaflet.js / leaflet.css / layers.png / layers-2x.png） | Leaflet 1.9.4 | BSD-2-Clause | https://registry.npmmirror.com/leaflet/1.9.4/files/dist/ | 2026-12-08 | 地图（高德底图 + GeoJSON 矢量，GCJ-02 转换由骨架内置） |
| ECharts（echarts.min.js） | ECharts 5.5.1 | Apache-2.0 | https://registry.npmmirror.com/echarts/5.5.1/files/dist/echarts.min.js | 2026-12-08 | 图表 |

约定：
- 构建时 leaflet.css 内的 `images/*.png` 被替换为 data URI，`marker-icon.png` 用透明 1×1 代替（标记一律用 `circleMarker`/`divIcon`）。
- 不引入 SheetJS（已决定不做 Excel 导出）。
- 两者均为 ES5 发布版，满足安卓老内核的语法基线；业务代码另按 ES2017 约束。
