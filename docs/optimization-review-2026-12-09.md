# single-html-report 优化建议（代码审查）

> 第三方（MiniMax M4）对本项目的审查原文，保留作为记录；文中本机路径为审查时的环境，全部 22 条已处理。

- 审查日期：2026-12-09
- 审查范围：`scripts/` 四个脚本、`templates/skeleton.html`、`examples/xiushui/`、`tests/`、`SKILL.md`、`publish.ps1`、`vendor/VERSIONS.md`、`reference/README.md`
- 审查方式：通读源码 + 实测取证。取证脚本与截图全部写在系统临时目录，仓库未改动
- 结论：流水线可用，66 项回归全绿；主要风险是验证环节给出的信心高于实际覆盖，另有 4 处会产出错误产物或错误提示的缺陷

## 1. 基线

| 项目 | 实测结果 |
|---|---|
| 回归测试 | 66 项通过，耗时 188 s |
| 浏览器验证（示例产物 v0.8） | 通过，耗时 42 s（SKILL.md 写 15–20 s） |
| 安装副本一致性 | 20 个文件逐字节一致；`.gitignore`、`.gitattributes`、`publish.ps1` 为开发独有，符合设计 |
| 审查期间代码 | 未改动；本文件为本次新增（git status 仅显示 `?? docs/`） |

## 2. 问题清单

### P0　会产生错误产物或错误提示，现有检查抓不到

#### P0-1 示例模板是外壳的分叉副本，且丢了启动守卫

现象：`examples/xiushui/template.html:105` 的 head 错误处理没有骨架 `templates/skeleton.html:106` 里的 `window.__booted` 判断，启动段（:565）也从未设置该标志。

证据：页面正常运行后抛一个运行时错误，`#fallback` 的 display 由 `none` 变 `block`，`<html>` 的 class 由 `" js"` 变 `" "`——也就是在仍可用的页面顶部弹出“请用浏览器打开本文件”。同样操作对骨架无影响。

更普遍的问题：这个 44 KB 的示例自带整套外壳副本——工具函数 `esc`（:259）、`b64blob`（:262）、`wgs2gcj`（:274）、`toGCJ`（:282）、`isMobile`（:288），以及 `buildTabs`（:309）、`activate`（:316）、`detectApp`（:504）、`legacyCopy`（:516）、`csvText`（:530）、`ensureMedia`（:539）。它的 CSV 导出是 `rows.join(',')` 加 LF，没有骨架的 RFC4180 引号处理与 CRLF；`tests/test_skeleton.py:86` 的 GCJ-02 对拍只跑骨架构建产物，示例里这份 `wgs2gcj` 副本从未被验证。外壳一旦在骨架里修好，示例不会跟着变，回归测试也发现不了。

方案：把示例改回“骨架 + 三处编辑”的产物（业务段单独成文件，构建时拼装），并加一条测试比对示例与骨架的外壳段；至少先补上启动守卫。

#### P0-2 六张截图只覆盖地图视图且只拍首屏，verify 也不校验画布尺寸

现象：`scripts/verify_single_html.py:121-133` 逐视图只查可见性与横向溢出，截图在视图循环结束后统一拍（:143），而存在 `openStation` 时会先把视图切到 map（:136）。

证据：`desktop.png` 与 `mobile.png` 都是地图视图且带滚动位移；总览、图表、数据、媒体、计算五个视图从未被拍到。实测：把示例产物的图表容器高度改成 0（两个画布均为 332×0），verify 仍以退出码 0 判定“通过”；把测站表清空（`tbody` 0 行）后同样以退出码 0 通过。

方案：每个上下文按视图截图（桌面与手机至少各一屏，或 `full_page`），截图前 `scrollTo(0, 0)` 并回到初始视图；切视图后断言 `.view.on canvas` 与 `.leaflet-container` 的 clientWidth、clientHeight 大于 0，表格 `tbody` 行数大于 0，KPI 数量大于 0。

#### P0-3 语法基线扫描有漏报也有误报

现象：`scripts/check_single_html.py:14` 的 `_strip_strings` 先删行注释、再删字符串字面量。

证据：注入片段确认落在被扫描的块内（`_business_scripts` 返回块长 44 与 563，剥离前 `?.` 出现 1 次、剥离后 0 次）。同一行出现含 `//` 的字符串（如 `'a//b'`）会让该行余下代码被当作注释删掉，`?.` 与 `??` 直接逃逸，`check` 返回空；而模板字符串里的 `x ?.y` 与正则字面量 `/a?.b/` 被误报为 ES2020。

方案：换成字符级状态机（区分字符串、模板、正则、注释）后再扫描，或改为运行时能力探测；为漏报和误报各补一条回归用例。

#### P0-4 simplify_geojson 的两个几何正确性问题

现象一：`scripts/simplify_geojson.py:80` 的 `_simplify_line` 把简化结果与“原序列前 N 个点”的附加维度按位置配对。实测输入 `[[0,0,100],[1,0.0001,200],[2,0,300],[3,0,400]]` 输出 `[[0,0,100],[3,0,200]]`，末点 z 应为 400。当前 `rivers.geojson` 的 1917 个点全是二维，所以这是潜伏缺陷，上游一旦给带高程的坐标就会静默写错。

现象二：默认 tolerance 下小面会被简化成非法几何，实测 5 点环变成 `[[0,0],[0,0]]`，而 Polygon 环至少需要 4 点且闭合。

方案：`simplify`（:22）返回保留索引，附加维度按索引取；环简化后点数少于 4 或面积过小时保留原环；CLI 报告回退的面数。

#### P0-5 check 放行空作者与占位文案

现象：`scripts/check_single_html.py:56` 只判断 `data-meta="author"` 是否存在。实测 `author=""` 时 ERROR 为 0；`templates/skeleton.html:158` 的“数据来源：在此写明。”同样能过。

方案：新增 `NONEMPTY_META`（author、date、version 值非空）与 `PLACEHOLDER_TEXT`（“在此写明”“TODO”“示例”）两项 ERROR。

#### P0-6 payload 顶层 meta 被构建元数据静默覆盖

现象：`scripts/build_single_html.py:45` 用 `{**payload, "meta": {...}}` 合并。实测 payload 里的 `{"meta": {"source": "水文局 2024"}}` 中 `source` 直接消失。

方案：检测到 payload 自带 `meta` 时报错退出，或改用保留字名并在 SKILL.md 写明。

### P1　规范与实现不一致、验证盲区

#### P1-1 体积预算自相矛盾

SKILL.md 同时写“整文件 ≤ 30 MB”和“视频单段 ≤ 30 MB、页面合计 ≤ 50 MB”，而 base64 膨胀约 33%：30 MB 视频产生约 40 MB 文件，必然触发 `check_single_html.py:98` 的 `SIZE_FILE`（默认 30）。

方案：统一口径（如媒体原始合计 ≤ 22 MB、单段 ≤ 20 MB），或把文件上限提到 40 MB 并同步 `check` 默认值与发布前 checklist。

#### P1-2 触控目标低于硬性清单

SKILL.md 第 3 条要求 ≥ 44×44。实测（390×844，iOS 与安卓微信 UA，逐视图切换并打开抽屉）：`.btn.sm` 一律 36px 高（地图三个按钮、CSV 两个、计算预设、抽屉内“查看图表”），抽屉“返回”48×36，`#wx-banner-x` 61×32，Leaflet 缩放按钮 30×30。

方案：把 sm 按钮与抽屉返回提到 44px，缩放按钮用 CSS 放大；把触控尺寸做成 verify 的自动断言。

#### P1-3 verify 的三处覆盖盲区

`verify_single_html.py:121` 只调 `__report.showView(...)`，真实的 tab 点击与事件委托从未被执行；:40 把所有非 `file:` 请求 abort 且不记录，外部脚本或图片被 CSP 与路由双重拦掉也不会报错，“零外链”实际只靠 CSP 兜底；上下文列表没有深色与打印。

方案：手机上下文至少真实点击一次 `.tabbar .tab`；在 route 里收集被拦截的 URL，只放行 `*.is.autonavi.com`，其余记 FAIL；增加 dark 与 print 上下文。

#### P1-4 打印时未访问过的视图是空的

`templates/skeleton.html:104` 的打印样式强制 `.view{display:block!important}`，但地图与图表首次进入才初始化。实测只访问过图表视图时，`view-map` 内 canvas 列表为空却照样被打印。

方案：加 `beforeprint` 钩子（临时激活全部视图，或对已有实例 `resize` / `invalidateSize`），并在打印上下文里断言各视图画布尺寸大于 0。

#### P1-5 媒体解码绑死在 id 为 media 的视图

`templates/skeleton.html:274` 写死 `id === 'media'`，视图不叫 media 时 `MEDIA_SRC` 永不解码。

方案：改为 `MEDIA_VIEWS` 集合，或按目标元素所在视图推导。

#### P1-6 手机 tab 的 label 未转义，与文档不符

`templates/skeleton.html:265` 手机分支直接拼 `v.label`，只有桌面分支用了 `esc()`；SKILL.md 却写“`buildTabs` 已对 label 转义”。

方案：统一 `esc(v.label)`，或修正文档表述。

#### P1-7 钩子抛错没有可见反馈，启动失败一律提示“换浏览器”

`templates/skeleton.html:273` 的 `HOOKS[id] = null; fn();` 没有 try/catch；数据块损坏或脚本出错时，去掉 `js` 后显示的是“请用浏览器打开”，属误导。

方案：钩子包 try/catch 并在视图内显示错误；`#fallback` 补一句“若已在浏览器中打开仍看到此提示，说明文件已损坏，请联系作者”。

#### P1-8 媒体内存峰值偏高

`b64blob`（:189）解码后 base64 文本仍留在 DOM，`ensureMedia`（:345）之后还要读它算大小；30 MB 视频的峰值约 100 MB。

方案：先记长度再清空 script 文本，并调整 `ensureMedia` 顺序。

#### P1-9 ECharts 无条件内联

`build_single_html.py` 无论模板是否用图表都注入 1.03 MB 的 `echarts.min.js`（示例产物里库占 1.20 MB / 1.69 MB）。

方案：加 `--no-echarts` / `--no-leaflet` 或按模板标记条件注入，`check` 校验“引用了但未注入”。

#### P1-10 受限模式的下载引导靠业务自觉

SKILL.md 要求受限模式点下载要显示 `#wx-hint`，但骨架的 `download()`（:333）不做判断，示例是在两个按钮里各写一次。

方案：把提示内置进 `download()` 与 `copyText()`。

### P2　文档、流程与工程卫生

#### P2-1 vendor/VERSIONS.md 与现行决定矛盾

仍写 Leaflet 用途为“地图（Esri 底图 + GeoJSON 矢量）”，与 2026-12-09“底图只有高德、Esri 已移除”的决定冲突。

方案：改为高德底图说明。

#### P2-2 规则由来存在仓库外

`reference/README.md` 的规则由来全部指向仓库外的 `C:\Users\Administrator\.pi\scratch\...`，且随包发布。

方案：把关键结论收进仓库 `docs/`，reference 只留指针。

#### P2-3 发布流程既不跑测试也不校验

`reference/README.md` 的“改 → commit → publish → 人工 cmp”没有测试环节；文档里的 `powershell -File publish.ps1` 在本机被直接拦下（执行策略 RemoteSigned、文件 NotSigned，报“无法在当前系统上运行该脚本”），加 `-ExecutionPolicy Bypass` 后 `-WhatIf` 才正常列出 20 个文件。

方案：文档写明可用调用方式；`publish.ps1` 增加 `-Test` 预检与发布后逐文件哈希比对。

#### P2-4 更新模式的三个小问题

`update_payload`（`build_single_html.py:144`）用全局正则替换版本号，标题或正文里的同形文本会被顺带改写；页面内“本文件约 X MB”自述不刷新（实测更新后仍显示旧值）；`main()` 用正则从全文取标题（:184），payload 自带 `title` 或含转义引号时会取错文件名。

方案：只替换 `<title>`、`data-meta="version"`、fallback 三处；更新后重算 SIZE_INFO；标题从 `meta` 里精确取。

#### P2-5 耗时与重复计算

verify 的 42 s 主要来自固定 sleep（`verify_single_html.py:121/127/132/137/140` 的 350/400/600/800 ms）；`build()` 里 base64 编了三次（:78、:85、:92）。

方案：改条件等待（`wait_for_function`），回归里复用 browser；base64 只算一次并缓存。

#### P2-6 无 CI，跳过项不可见

playwright 缺失时浏览器测试 `skipUnless` 静默跳过，“全绿”可能一次浏览器都没跑。

方案：CI 里把 playwright 缺失视为失败，或在测试汇总里显式打印“跳过 N 项浏览器测试”。

## 3. 建议落地顺序

| 批次 | 内容 | 预估 | 理由 |
|---|---|---|---|
| 第一批 | P0-1、P0-3、P0-5、P0-6 | 半天 | 改动小、风险低，直接堵住漏报与误导提示 |
| 第二批 | P0-2、P0-4 | 1–2 天 | 需要配套测试：按视图截图加尺寸断言、几何简化的索引与环合法性 |
| 第三批 | P1 全部 + P2 随手清 | 按需 | 体积口径、触控尺寸、真实点击与外部请求记录、打印钩子 |

## 4. 取证方法（可复现）

- 回归：`python -m unittest discover -s tests`
- 浏览器验证：`python scripts/verify_single_html.py examples/xiushui/dist/修水水系成果示例_v0.8_20261209.html --shots <临时目录>`
- 语法扫描漏报与误报：向 `tests/fixtures/mini_template.html` 构建产物的业务脚本注入 `var u = 'a//b'; (P.a)?.b`，先用 `check_single_html._business_scripts` 确认注入片段位于被扫描块内，再跑 `check`
- 几何简化：直接调用 `simplify_geojson._simplify_line` 与 `simplify_geojson.process`
- 触控尺寸：390×844、iOS 与安卓微信 UA 下逐视图切换并打开抽屉，遍历可见交互元素取 `getBoundingClientRect`
- 启动守卫：加载示例产物后用 `setTimeout` 抛错，比较 `#fallback` 的 display 与 `<html>` 的 class
- 零高图表：在示例产物的 `</head>` 前插入 `<style>.charts .c{height:0!important;min-height:0!important;padding:0!important}</style>`，跑 verify，实测退出码 0、画布 332×0
- 空表格：在示例产物**最后一个** `</body>` 前插入一段脚本，把 `#t-stations` 的 `tbody` 清空，跑 verify，实测退出码 0（注意产物里 `</body>` 出现 2 次，首个位于库代码字符串内，注入那里会破坏页面）
- 安装副本一致性：逐文件比较开发目录与 `~/.agents/skills/single-html-report` 的 SHA-256
- 发布脚本：`powershell -NoProfile -ExecutionPolicy Bypass -File publish.ps1 -WhatIf`

## 5. 未验证范围

- 真机（iOS Safari 与微信、安卓 Chrome 与微信、国产浏览器）未验证，UA 相关结论来自 Edge 模拟
- 高德瓦片在线可用性未验证（verify 本身阻断网络）
- 触控与画布数据来自示例产物 v0.8；骨架未逐项实测的结论按代码推断
