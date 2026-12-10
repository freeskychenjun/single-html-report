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
6. **组装**：`python scripts/build_single_html.py --template template.html --payload payload.json [--geo rivers.geojson] [--media id=路径 ...] --title 标题 --version 0.1 --author 作者 --out dist`
7. **静态自检**：`python scripts/check_single_html.py dist/<文件>.html`（ERROR 必须清零）
8. **浏览器验证**：运行前确认解释器带 playwright（`python -c "import playwright"`），没有就换有的解释器或 `pip install playwright`。`python scripts/verify_single_html.py dist/<文件>.html --shots shots`（桌面/手机/微信/QQ/Q空间/深色/无脚本 上下文，约 1 分钟）。**没有视觉能力的 agent**：不要跳过核对，改用 playwright 读 DOM 做功能级自检（KPI 数量、表格行数、抽屉开关、标签数量）替代看图。结束后看**一张拼图** `shots/contact-sheet.jpg`——它已把全部截图拼好；需要看细节再读单张。verify 已断言的东西（画布尺寸、表格非空、触控尺寸、横向溢出、外链）**不要再靠截图人工复核**。
9. **视觉核对与止损**：看拼图只修**阻断性问题**——空白/未渲染、文字重叠到不可读、内容被裁掉看不见、地图缩放明显不对。**美观类微调（颜色、间距、字号、图例位置、标签措辞）最多 2 轮**，每轮 = 改 → build → check → verify → 看拼图；2 轮后仍不满意的点写进交付说明的"可继续优化项"直接交付，verify 通过即为完成。不要为像素级完美反复截图。
9b. **打印**：文件要归档打印时，在浏览器里按一次 Ctrl+P 看预览——`beforeprint` 会先强制显示全部视图并初始化，地图与图表应当有内容（骨架已处理；这是以前会空白的地方）。
10. **实机**：手机 Chrome/Safari 开一次；要发微信就同时确认"发链接"能开。
11. **命名与发布**：产物自动命名 `<标题>_v<主.次>_<YYYYMMDD>.html`。**发文件 = 只读版（显示提醒）；发链接 = 完整版**——放到内网/网盘/OSS 后发链接或二维码。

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

## 示例结构（examples/xiushui）

示例模板 `template.html` **由骨架生成，不要手改**：改 `views.html`（视图 HTML）、`business.js`（VIEWS/MEDIA_SRC/数据/HOOKS），然后 `python examples/xiushui/make_template.py`。测试会比对生成结果与提交的模板，防止外壳在示例里分叉。

## 发布前 checklist

- [ ] `check_single_html.py` ERROR = 0（外链、CSP、viewport、页脚三项、视频用法、语法基线、dvh 回退、占位符、外壳 hidden、体积）
- [ ] `verify_single_html.py` 全过（含“无红卡/地图有 leaflet/图表有 canvas”三条），拼图 `contact-sheet.jpg` 看过一遍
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
| `scripts/build_single_html.py` | 组装 / `--update` 就地换数据 | 标准库 |
| `scripts/check_single_html.py` | 静态自检，ERROR → 退出 1 | 标准库 |
| `scripts/verify_single_html.py` | 浏览器自动化验证（**确定性离线**：阻断 file: 以外的请求，内网也能跑），截图拼成 `contact-sheet.jpg` | playwright + 系统 Edge（`channel="msedge"`）；离线横幅断言等待很短，`tileerror` 触发的提示不要加延迟 |
| `scripts/simplify_geojson.py` | DP 简化 + 坐标精度 | 标准库 |

回归：`python -m unittest discover -s tests -v`（含 `examples/xiushui` 重建；约 6–7 分钟，浏览器测试占大头）。**本机/CI 必须设 `SHT_REQUIRE_BROWSER=1`**：playwright 缺失时直接报错，而不是静默跳过让“全绿”失真。库版本与许可见 `vendor/VERSIONS.md`。

## 开发与发布（开发目录 `<开发目录>`（本仓库），安装目录 `~/.agents/skills/single-html-report`）

```
开发目录改 → SHT_REQUIRE_BROWSER=1 python -m unittest discover -s tests -v → git commit → powershell -NoProfile -ExecutionPolicy Bypass -File publish.ps1 -Test → cmp/哈希已由脚本比对
```
`publish.ps1 -Test` 先跑回归再发布，发布后逐文件 SHA-256 比对；`-WhatIf` 干跑。执行策略为 RemoteSigned 的机器要带 `-ExecutionPolicy Bypass`。公开仓库同步用 `sync_public.ps1`（从 `dev` 生成快照推到远端 `main`；本地没有 `main` 分支，开发历史不上传）。
