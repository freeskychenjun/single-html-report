---
name: single-html-report
description: 把一份成果（方案、统计、调研、图册、少量计算）做成一个零外链、离线可用、电脑手机都能开的单文件 HTML。当用户说"做成单文件 / 单 HTML / 一个 HTML 文件 / 成果可视化 / 交互式方案 / 离线网页 / 发给同事或手机上看 / 把 XX 成果做成网页"时使用。内含骨架模板、组装/更新/静态自检/浏览器自动化验证脚本、本地库与回归样例。不适用于需要后端、数据库、持续更新的应用。
---

# single-html-report —— 单文件交互式成果

一个 HTML 文件 = 数据 + 代码 + 库 + 图片/音视频。电脑双击即开；手机浏览器、微信/QQ 发链接可完整交互；微信/QQ 里直接点文件则显示"请用浏览器打开"提醒（文件预览不运行脚本）。

## 工作流

1. **理解成果**：明确给谁看、装什么（数据、地图、图表、图片、视频、计算）、最重的资源是什么。
1b. **视图按需求裁剪**：用户没提到的能力不做——没提图表就不建 `chart` 视图、删掉 `{{ECHARTS_JS}}`；没提地图就不建 `map`、删掉 `{{LEAFLET_JS}}`；没提计算就不建 `calc`。顶栏与底部 tab 由 `VIEWS` 数组决定，登记了才出现。示例有六个视图是为了演示全部能力，**不是模板要求**。

2. **盘点数据与媒体**：数据整理为一个 JSON（`payload.json`），地理数据为 GeoJSON（先 `scripts/simplify_geojson.py` 简化），图片转 WebP、视频压到 H.264 720p（见"媒体规则"）。
3. **复制骨架**：`templates/skeleton.html` → 成果目录下的 `template.html`。只改三处：`<!-- VIEWS:START/END -->` 之间的视图 HTML、`/* BUSINESS:START/END */` 之间的业务配置与逻辑、页脚数据来源文字。外壳（页头、抽屉、底部导航、提示条、预览提醒、CSP）不要动。
4. **填 PAYLOAD**：数据不放模板，构建时由 `--payload` 注入；页面里用 `P = JSON.parse(document.getElementById('payload').textContent)` 读取（骨架已读好，直接用 `P`）。
5. **写视图**：每个视图一个 `<section class="view" id="view-<id>">`，在 `VIEWS` 里登记 `{id, label}`（没登记的 section 不会出现在导航里，等于没做）（图标用外壳内置的 `ICON[id]`：overview/map/chart/data/media/calc，新图标在业务区 `ICON.<id> = '<path …/>'` 追加）。**不用图表就删掉模板里 `<script>{{ECHARTS_JS}}</script>` 那一行**（省 1 MB；check 会校验“引用了 echarts 却没注入”）。地图、图表、媒体**不要在启动时初始化**，写在 `HOOKS.<id> = function(){...}` 里，首次切到该视图时才执行（隐藏容器尺寸为 0，提前初始化地图会缩到全球、图表会建 0×0 画布）。骨架里示范的 `HOOKS.overview` **整段替换**成自己的渲染逻辑。非 media 视图里要放图片：直接在对应 `HOOKS` 里 `$('#img').src = b64blob('img-x', 'image/webp')`（`b64blob`、`$`、`esc`、`fmt`、`openDrawer` 等工具与业务区在同一闭包，直接调用）。
6. **组装 + 自检 + 验证（一条命令）**：
   ```
   python scripts/ship_report.py --template template.html --payload payload.json \
       [--geo rivers.geojson] [--media id=路径 ...] --title 标题 --version 0.1 --author 作者 --out dist
   ```
   它依次做完 build → check → verify，只启动一次浏览器，最后输出一段中文报告：体积构成、ERROR/WARN、**每个失败项对应的修复建议**、拼图路径、耗时分解。退出码 0 通过 / 1 有问题 / 2 缺 Edge。常用开关：`--fast`（只跑桌面 + 手机，迭代微调时用）、`--no-verify`（只要文件）、`--json`（机器可读）、`--update 旧.html`（换数据）。
6b. **反复微调时开常驻验证**（省掉每次 ~2.5 s 的 Edge 冷启 + ~2.5 s 的首次解析）：先 `python scripts/ship_report.py --serve 8791` 起一次（后台跑），之后每条命令加 `--use 8791`，单轮从 ~8 s 降到 **3.6 s**（只跑桌面+手机则 3.1 s）；收工 `--stop 8791`。
6c. **分步排查**（需要单看某一步时）：`build_single_html.py` / `check_single_html.py` / `verify_single_html.py` 三个脚本仍可单独调用，参数不变（verify 另有 `--fast`、`--json`、`--shots`）。
6d. **声明式规格（可选，业务代码 0 行）**：视图改写进 `views.json`——九种块 `kpi / table / chart / map / figure / notes / steps / calc / raw`，每个块只声明「读 payload 的哪个路径 + 怎么显示」，`gen_views.py` 在生成期就把所有路径对着 payload 解析一遍（字段拼错当场报「第几个视图第几个块」，不会等到浏览器里变红卡），然后：
   ```
   python scripts/ship_report.py --spec views.json --payload payload.json --title 标题 --version 0.1 --author 作者 --out dist
   ```
   用规格模式时**跳过上面 3–5 步**（骨架、视图 HTML、业务 JS 都由 `gen_views.py` 生成到 `<out>/_spec/`）。示例：`examples/spec/`（5 视图 10 块、0 行业务代码、端到端 ~8 s）。需要逐站抽屉、双网格自定义图这类手写交互时仍走 3–5 步，两者可混用（`raw` 块里放原样 HTML/JS）。
7. **看拼图**：`shots/contact-sheet.jpg` 把全部上下文截图拼成一张（桌面 3 列、手机 6 列，带文件名标签）——**先看这一张**，需要细节再读单张。verify 已断言的东西（画布尺寸、表格非空、触控 ≥44、横向溢出、外链、红卡、打印展开）**不要再用眼睛复核**；它另外会把「KPI 溢出、图表全透明、图例压页头、文本被裁」列为 WARN，这些才是需要人看的。
   没有视觉能力的 agent：不要跳过核对，用 playwright 读 DOM 做功能级自检（KPI 数量、表格行数、抽屉开关、标签数量）。
8. **视觉核对与止损**：只看**阻断性问题**——空白/未渲染、文字重叠到不可读、内容被裁掉看不见、地图缩放明显不对。**美观类微调（颜色、间距、字号、图例位置、标签措辞）最多 2 轮**，每轮 = 改 → ship_report.py `--fast --use` → 看拼图；2 轮后仍不满意的点写进交付说明的"可继续优化项"直接交付。**交付前必须去掉 `--fast` 跑一次完整模式**（7 个上下文 + 无脚本）。
8b. **打印**：文件要归档打印时，在浏览器里按一次 Ctrl+P 看预览——`beforeprint` 会先强制显示全部视图并初始化，地图与图表应当有内容（骨架已处理；这是以前会空白的地方；verify 已断言"打印时视图全展开且画布有尺寸"）。
9. **实机**：手机 Chrome/Safari 开一次；要发微信就同时确认"发链接"能开。
10. **命名与发布**：产物自动命名 `<标题>_v<主.次>_<YYYYMMDD>.html`。**发文件 = 只读版（显示提醒）；发链接 = 完整版**——放到内网/网盘/OSS 后发链接或二维码。

## 外壳规范（骨架已实现，不要改）

- 顶栏 + 视图切换：桌面横向 tab，手机底部 tab bar（`≤ 768px`）
- 详情抽屉：桌面右侧滑出，手机全屏；打开时 `pushState`，返回键先关抽屉；抽屉内必须有"返回"按钮（iOS 微信左上角返回会直接关文件）
- 页脚必填：标题 · 版本 · 日期 · 作者 · 数据来源；用 `data-meta="version|date|author"` 标记，自检脚本据此检查
- 深色模式跟随系统（CSS 变量），打印展开全部视图
- **预览模式**：页头/main/页脚/tab bar/抽屉带 HTML `hidden`，head 一行脚本给 `<html>` 打 `js` 标记后由 CSS 显示；`#fallback` 提醒默认可见、脚本启动后隐藏。微信/QQ 文件预览会**剥离脚本且不应用样式**，所以 `#fallback` 只放提醒（纯 HTML + 内联样式），不放数据
- 零外链：CSP `connect-src 'none'`，`img-src` 只放行高德瓦片域名 `https://*.is.autonavi.com`

## 数据层规范

- 所有数据在一个 `payload.json`，构建时注入 `<!--PAYLOAD_START-->…<!--PAYLOAD_END-->`，与代码分离
- 数据里的 `<` 构建时自动转为 `\u003c`，不必手工处理
- GeoJSON：坐标 5 位小数；线/面用 `simplify_geojson.py` 简化，**tolerance 按比例尺定**（见上节：z13 用 0.0008，小流域/水库 0.0002，单库/场地 0.00005）；点要素用 `circleMarker`/`divIcon`，不用图片标记
- 预算（统一口径，base64 膨胀 33% 后不超限）：**单段视频 ≤ 15 MB、媒体合计原始 ≤ 20 MB、数据 ≤ 1 MB、整文件 ≤ 30 MB**（check 的默认上限）。数据更大先简化几何；仍超则需 gzip（当前版本未内置，记为后续）

## 浏览器支持范围

- **任何现代浏览器都能打开**：Chrome、Edge、Firefox、Safari，以及 QQ 浏览器、UC、360、华为/小米/OPPO/vivo 自带浏览器、三星 Internet 等（内核均为 2017 年后的 Chromium/WebKit，满足 ES2017 语法与 Blob 媒体）。提醒文案写"任意浏览器"，不要列成几个指定品牌
- **打不开的只有两类**：不运行脚本的预览器（微信/QQ 文件预览、办公软件内嵌预览——会看到提醒）；ES2017 以下的老内核（Android 4.4 时代 WebView，基本绝迹）
- 实机矩阵（下表第 12 项）里的国产系统浏览器就是为这个范围兜底

## 手机适配清单（硬性，逐项核对）

| # | 项目 | 要求 |
|---|---|---|
| 1 | 视口 | `viewport-fit=cover`；高度 `100vh` 与 `100dvh` **成对写**（老 XWeb 不支持 dvh） |
| 2 | 布局 | 单列；≥ 768px 才多列；无横向溢出（verify 会查） |
| 3 | 触控 | 目标 ≥ 44×44 px；不依赖 hover；地图/按钮禁长按菜单（骨架已设） |
| 4 | 地图 | Leaflet `preferCanvas`；标记外叠透明大圆作热区；`fitBounds` 加 padding；容器 `isolation:isolate` 防盖住抽屉/顶栏 |
| 5 | 图表 | ECharts `resize`；手机 legend 置顶居中、grid top ≥ 64、轴名 10px、`hideOverlap` |
| 6 | 表格 | `.tblwrap` 横向滚动 + 首列 sticky |
| 7 | 视频 | `playsinline webkit-playsinline x5-video-player-type="h5" x5-video-player-fullscreen="true"`，Blob URL（**禁止** `<video src="data:">`） |
| 8 | 图片 | `max-width:100%`、`loading="lazy"` |
| 9 | 输入 | `inputmode="decimal"`、字号 ≥ 16px |
| 10 | 字体 | 系统字体栈（骨架已含 HarmonyOS/MiSans 回退） |
| 11 | 语法 | 业务 JS 只用 ES2017：不用 `?.`、`??`、class 私有字段、顶层 await、RegExp lookbehind（check 会报） |
| 12 | 实机 | iOS Safari、iOS 微信、安卓 Chrome、安卓微信、一款国产系统浏览器（华为/小米/三星）各开一次 |

## 媒体规则

| 类型 | 处理 | 嵌法 | 上限 |
|---|---|---|---|
| 图片 | WebP q80，按显示尺寸 2× | `--media img-x=a.webp`；放进 `MEDIA_SRC` 后在目标元素所在视图自动解码，或在 `HOOKS` 里 `b64blob('img-x','image/webp')` 直接赋 | 单张 ≤ 3 MB |
| 视频 | `ffmpeg -i in.mp4 -vf scale=-2:720 -c:v libx264 -profile:v main -level 4.0 -crf 26 -preset slow -pix_fmt yuv420p -c:a aac -b:a 96k -movflags +faststart out.mp4`（8 bit，不用 HEVC） | `--media v-x=out.mp4`，`MEDIA_SRC['v-x'] = {sel:'#v-x', type:'video/mp4'}`，**目标元素所在视图首次显示时**才解码，解码后释放 base64 文本 | 单段 ≤ 15 MB；媒体合计原始 ≤ 20 MB |
| 音频 | MP3/AAC 96–128 kbps | 同视频 | 单段 ≤ 10 MB |
| 字体 | 默认系统字体；需一致排版时 `pyftsubset` 子集化 WOFF2 | base64 `@font-face` | ≤ 500 KB |

## 地图规范

- **底图只有高德**（2026-12-09 用户决定，Esri 已移除）：两种样式——「高德卫星」= 卫星影像 + 路网标注层，「高德街道」= 矢量街道图。中文地名到乡镇级、道路编号齐全
- 高德是 **GCJ-02 坐标系**：矢量与站点必须经 `toGCJ(P.geo)` / `wgs2gcj(lng, lat)` 转换后再叠到地图上，**固定转一次**；**数据本身、经纬度显示、导出一律保持 WGS84 原值**，转换只发生在渲染层
- 瓦片 URL（均 `subdomains: '1234'`，maxZoom 18）：
  - 卫星影像 `https://webst0{s}.is.autonavi.com/appmaptile?style=6&x={x}&y={y}&z={z}`
  - 路网标注（透明层，叠在影像上）`https://webst0{s}.is.autonavi.com/appmaptile?style=8&x={x}&y={y}&z={z}`
  - 街道图 `https://webrd0{s}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x={x}&y={y}&z={z}`
- 高德瓦片接口不是官方带 key 的 API，有变动风险；监听 `tileerror` 显示 `#offline` 提示
- **河名、站名、乡镇名一律用自己的数据标**（`L.divIcon` 标签或 `bindTooltip(…, {permanent: true})`）
- CSP `img-src` 放行 `https://*.is.autonavi.com`（骨架已含）
- 署名用纯文字"底图 © 高德"放图例，不用外链；图层用 `L.control.layers`，默认折叠；地图容器 `isolation:isolate`；标记外叠透明大圆作触控热区

## 坐标系与坐标来源（数据链路最容易出错的一步）

叠到高德底图上的东西必须是 **GCJ-02**，而成果数据通常是 WGS84/CGCS2000。转换只发生在渲染层。开工前先确认**手上这份数据本来是什么坐标系**：

| 来源 | 坐标系 | 处理 |
|---|---|---|
| 本地水文/设计成果的经纬度、工程测量、KML、Shapefile、OSM | WGS84 / CGCS2000（两者在成果图上等价） | 渲染时 `toGCJ` / `wgs2gcj` |
| 从高德/腾讯地图上取的点、POI 搜索结果、高德瓦片截图量测 | 已是 **GCJ-02** | **不要再转**（再转会偏约 500 m）；建议先转回 WGS84 存成 payload，渲染时统一转，避免双重标准 |
| 百度地图取的点 | **BD-09** | 先 BD-09 → GCJ-02，再按上面处理 |

判断与校验：
- 拿不准就做**叠加抽查**：把线/点画在高德卫星影像上，看是否与河道、坝体吻合；吻合 = 坐标系对，整体平移 500–700 m = 差一次纠偏
- 数值抽查：取一条线的首点，与 `wgs2gcj(原首点)` 比对，应完全一致
- `check_single_html.py` 对 `L.geoJSON(` / `L.polygon(` / `L.polyline(` 的实参未经过 `toGCJ`/`wgs2gcj` 报 **WARN `GCJ_RAW_GEOMETRY`**；`simplify_geojson.py` 会抽查坐标是否落在中国的经纬度范围内（越界通常是经纬度顺序颠倒或坐标系不对）

## 几何简化（simplify_geojson.py）的容差怎么定

`--tolerance` 单位是**度**，要跟成果最终显示的比例尺匹配，否则小范围成果会出现“河道削角、测站脱离河道”：

| 成果范围 / 显示层级 | tolerance | 说明 |
|---|---|---|
| 市/县级、z13 上下 | `0.0008`（≈80 m） | 骨架默认，够用 |
| 单一流域、小水库群，z14–z16 | `0.0002`（≈20 m） | 河道形态要保留 |
| 单个水库、场地、堤段 | `0.00005`（≈5 m） | 坝体、溢洪道轮廓要留住 |

`fitBounds` 按数据范围自动定级，所以“范围小 → 缩放级高”。简化后用 check + verify 的拼图看一眼河道与测点是否还贴合。

**地图易错点（实测踩过）**
- 钩子抛错时外壳会在视图里插一张红色错误卡片（带 `data-hook-error`），verify 判失败——**不要为了让 verify 变绿而去掉这个标记**
- `getBounds()` 只在 `L.featureGroup()` 上，`L.layerGroup()` 没有——矢量容器用 `featureGroup`，否则 `fitBounds` 抛错、整图空白（check 会 WARN）。图层为空时 `getBounds()` 也无效（`Bounds are not valid`）：先加图层再 `fitBounds`
- `tileerror` / `tileload` 是 tileLayer 自己的事件，**不冒泡到 map**：`map.on('tileerror')` 收不到，要逐个挂到 tileLayer（layerGroup 用 `eachLayer`/`getLayers()`）
- GCJ-02 纠偏要覆盖**每一个**上图的几何入口——最容易漏的是 `L.geoJSON(原始数据)`、`L.polygon(原始坐标)` 这类直接吃数据的写法。画完抽查一条线的首点与 `wgs2gcj(原首点)` 是否一致（漏转偏差约 500–700 m，一眼可见）

## 图表 / 表格规范

- ECharts 颜色与外壳变量一致；手机关动画
- **表格只展示，不做数据导出**（复制 / CSV / Excel 均不做——用户决定）；需要原始数据的读者请联系编制者

## 受限模式（微信 / QQ / QQ空间 / TIM）

骨架自动识别 UA 并显示一条提示（`#wx-name` 显示来源），功能与普通浏览器一致。独立 QQ 浏览器不触发。发布说明必须写清：

- **发文件**：对方点开只能看到提醒 → 右上角「···」→ 用其他应用打开 → 浏览器
- **发链接**：内置浏览器（XWeb）完整运行；这是微信里的正确打开方式

## 更新已有成果

换数据只换数据块，代码不动：

```
python scripts/build_single_html.py --update 旧.html --payload 新.json [--geo 新.geojson] --bump patch --out dist
```

版本自动 +0.1（或 `--bump minor` 到下一主版本），日期更新，产出新文件名。**不要**为了更新数据重新生成视图代码。省略 `--geo` 时**继承旧文件的地理数据**（要清空就传一个空 FeatureCollection）；更新模式下 `--media`、`--title` 无效。更新完**重跑 check 与 verify**。

## 钩子约定（verify 脚本与骨架依赖）

- `window.__report` 由外壳在**启动末尾**赋值，业务区先执行——不要整体覆盖 `__report`；需要 `openStation` 时在 `HOOKS.map` 里写 `__report.openStation = function (name) { ... }`（无参打开默认项）
- 数据字段拼进 `innerHTML` 前一律 `esc()`；`buildTabs` 已对 label 转义
- `window.__report = { showView(id), drawerOpen(), openStation(name?), openDrawer(html), toGCJ, wgs2gcj }`——业务脚本若覆盖 `__report`，必须保留 `showView` 与 `drawerOpen`；`openStation` 无参时打开默认项
- `HOOKS[id]`：视图首次显示时执行一次；抛错时视图内会显示红色错误卡片（不冒泡、不翻出预览提醒）。打印前（`beforeprint`）外壳会把所有视图先初始化一遍，懒加载的地图/图表打印不空白
- `MEDIA_SRC[id] = { sel, type }`：**目标元素所在视图**首次显示时解码为 Blob URL（视图不必叫 media），`<span id="<媒体id>-size">` 自动填体积；解码后清空 base64 文本降内存

## 示例结构

- `examples/xiushui`（手写路线）：示例模板 `template.html` **由骨架生成，不要手改**：改 `views.html`（视图 HTML）、`business.js`（VIEWS/MEDIA_SRC/数据/HOOKS），然后 `python examples/xiushui/make_template.py`。测试会比对生成结果与提交的模板，防止外壳在示例里分叉。
- `examples/spec`（规格路线）：只有 `views.json` + `payload.json` + `assets/`，没有任何业务 JS；`python scripts/ship_report.py --spec examples/spec/views.json --payload examples/spec/payload.json --title 示例 --version 1.0 --author 示例 --out dist` 直接出成品，也是 `tests/test_gen_views.py` 的夹具。

## 发布前 checklist

- [ ] `ship_report.py` 一把过（自检 ERROR = 0 且验证 0 失败；它把 build/check/verify 串起来并只启一次浏览器）
- [ ] 验证要点：无红卡、地图容器里有 leaflet、图表容器里有 canvas、打印时视图全展开（verify 已断言，不用眼睛再看一遍）
- [ ] 拼图 `contact-sheet.jpg` 看过一遍，WARN 里的「图表全透明 / KPI 溢出 / 图例压页头 / 文本被裁」逐条判断过
- [ ] 要打印归档的，Ctrl+P 预览确认地图与图表有内容
- [ ] 美观微调不超过 2 轮；未解决的点已写入交付说明
- [ ] 无脚本截图只有"请用浏览器打开"提醒
- [ ] 手机实机矩阵（上表第 12 项）
- [ ] 要发微信：发链接试过一次
- [ ] 页脚：作者、日期、版本、数据来源都对
- [ ] 文件名 `<标题>_v<主.次>_<YYYYMMDD>.html`

## 脚本速查

| 脚本 | 作用 | 依赖 |
|---|---|---|
| `scripts/ship_report.py` | **一条命令**：组装 → 自检 → 验证 → 中文报告（含修复建议、耗时分解）；`--fast` 迭代、`--serve/--use` 常驻提速、`--update` 换数据、`--spec` 从声明式规格出成品 | 标准库（验证部分同 verify） |
| `scripts/gen_views.py` | `views.json` → `views.html` + `business.js` + `template.html`（生成期校验所有字段路径）；`--check` 只校验 | 标准库 |
| `templates/blocks.js` | 视图块运行时（九种块的渲染/缩放/换肤），由 `gen_views.py` 内联进模板，**不要手改**（改它等于改所有规格产物） | 无 |
| `scripts/build_single_html.py` | 组装 / `--update` 就地换数据 | 标准库 |
| `scripts/check_single_html.py` | 静态自检，ERROR → 退出 1 | 标准库 |
| `scripts/verify_single_html.py` | 浏览器自动化验证（**确定性离线**：阻断 file: 以外的请求，内网也能跑），7 个上下文**并发** + 无脚本；条件等待代替固定 sleep；截图拼成 `contact-sheet.jpg` | playwright + 系统 Edge（`channel="msedge"`）；离线横幅断言等待很短，`tileerror` 触发的提示不要加延迟 |
| `scripts/simplify_geojson.py` | DP 简化 + 坐标精度 | 标准库 |

耗时参考（本机 i7-12700 / Edge 无头，1.7 MB 产物，7 个上下文并发）：完整验证 **~8 s 冷启 / 3.6–4.3 s 常驻热跑**（旧版串行 31 s）；`--fast`（桌面 + 手机）~7.4 s 冷启 / **3.1 s 热**；回归 159 项 **~2.2 分钟**（旧版 114 项 7.5 分钟）。冷启的两笔固定成本是 Edge 启动 ~2.3–2.7 s + 首次解析 1.7 MB 里的 ECharts ~2.5 s——`--serve` 就是把这笔钱只付一次。注意 `--fast` 省的是上下文数，省不掉那 2.5 s 首次解析，所以**微调一律 `--serve` + `--use`**，别指望 `--fast` 冷启动。

回归：`python -m unittest discover -s tests -v`（含 `examples/xiushui` 重建；约 2 分钟，浏览器测试占大头）。**本机/CI 必须设 `SHT_REQUIRE_BROWSER=1`**：playwright 缺失时直接报错，而不是静默跳过让“全绿”失真。库版本与许可见 `vendor/VERSIONS.md`。

## 开发与发布（开发目录 `<开发目录>`（本仓库），安装目录 `~/.agents/skills/single-html-report`）

```
开发目录改 → SHT_REQUIRE_BROWSER=1 python -m unittest discover -s tests -v → git commit → powershell -NoProfile -ExecutionPolicy Bypass -File publish.ps1 -Test → cmp/哈希已由脚本比对
```
`publish.ps1 -Test` 先跑回归再发布，发布后逐文件 SHA-256 比对；`-WhatIf` 干跑。执行策略为 RemoteSigned 的机器要带 `-ExecutionPolicy Bypass`。公开仓库同步用 `sync_public.ps1`（从 `dev` 生成快照推到远端 `main`；本地没有 `main` 分支，开发历史不上传）。
