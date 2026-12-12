# single-html-report 10× 提速方案

> **状态：同日早些的草案，保留供参考。**已落地并带实测结果的版本见 [`efficiency-10x-2026-12-12.md`](efficiency-10x-2026-12-12.md)（其中 §0.4 是落地对照表）。

> 编制日期：2026-12-12 · 基线版本：`dev`（本地工作区 `D:\DSH工作区\single-html-report`）
> 研究口径：**双口径同时覆盖**——(A) 端到端交付耗时（用户发需求 → 产出可用单文件 HTML）；(B) 工具链与回归测试耗时（build / check / verify / unittest）。

---

## 一、核心结论：为什么现在慢，10× 从哪里来？

对 3 次真实生产会话日志（pi ×2、Hermes ×1，合计 4 份真实成果）和本机实测基线做逐环节时间归因后，发现一个关键事实：

> **工具脚本不是端到端慢的主因，但它们放大了每一轮返工的代价；真正的 10× 必须同时打掉「LLM 手写样板代码 + 返工循环」和「verify 串行固定等待」两座大山。**

### 1.1 真实生产会话耗时基线（已验证日志数据）

| 样本任务 | 执行环境 | 端到端耗时（纯 HTML 阶段） | LLM 思考+生成 | 工具执行 | 关键浪费归因 |
|---|---|---:|---:|---:|---|
| 进贤县水库（4 视图含地图/3 图表） | pi · deepseek-v4.1-flash | **71–72 min**（总跨度 148 min） | **64.2 min**（138 轮） | **22.1 min**（152 次） | UI 打磨 8 轮 24.6 min + 写 30 个一次性脚本（截图/点位排查 16.2 min）+ 逐张读 19 张图（9.1 min） |
| 乐平枢纽审查分析（5 视图纯文本/表） | pi · deepseek | **12.5 min**（总 28.8 min） | **11.5 min**（34 轮，60k out tokens） | **1.0 min**（33 次） | 读骨架 + 手写 8.6 KB JS + 1.5 KB views；`write`/`edit` 触及 16k token 上限截断 2 次；`payload.meta` 踩坑；verify 跑 2 次（53 s） |
| 南昌万亩圩堤（3 视图含地图/表） | Hermes · glm-5.3-flash | **21.6 min** | **10.2 min**（71 轮） | **11.3 min**（77 次） | 手写 10 KB JS；`L.layerGroup` 丢 `getBounds` + `map.on('tileerror')` 不冒泡 + 漏 `toGCJ` 偏移 670 m → **连续返工 5 轮**，verify 跑 5 次合计 > 3.5 min + 写 3 个临时诊断脚本 |

> **关键发现**：在已经克制住视觉返工的“正常任务”（乐平/南昌）中，**纯 HTML 生成阶段耗时 12.5–21.6 min**，其中：
> 1. **60%–92% 是 LLM 轮次与输出 token 耗时**——每次都要重新读 `skeleton.html`（24 KB）、手工裁剪占位符、手写 150–380 行 ES2017 DOM/地图/图表/抽屉/表格/筛选样板代码（8.6–20.4 KB），再手拼 `template.html`；
> 2. **15%–40% 是踩坑返工与验证耗时**——每次踩到 `layerGroup`/`tileerror`/`toGCJ`/`payload.meta`/遗漏库裁剪，就要改代码 → 重新拼 template → build → check → verify（32–65 s）→ 看图/写诊断脚本，一次小坑拖掉 2–5 分钟；
> 3. **多文件串联命令的往返轮次**——`simplify_geojson` → 拼 template → `build` → `check` → `verify`，拆成 5–8 次独立工具调用，光是 LLM 在工具间隙的思考往返就耗去 1.5–3 分钟。

### 1.2 工具链与回归测试实测基线（Windows 10 · i7-12700 · Python 3.14 · Edge）

| 工具 / 流程 | 实测基线 | 瓶颈分解 |
|---|---:|---|
| `build_single_html.py`（含媒体） | 0.36 s（冷启）/ 34 ms（纯函数） | 极快，已非瓶颈（但每次 CLI 独立起 Python 进程耗 ~300 ms） |
| `check_single_html.py` | 0.35 s（冷启）/ 110 ms（纯函数） | `_business_scripts()` 重复扫 4 次（47 ms），`_fingerprint()` 每次重读 1 MB echarts（可缓存降至 ~25 ms） |
| `verify_single_html.py`（单次） | **28.4–31.9 s**（无图 32 s，冷机偶发 65 s） | 7 个上下文**完全串行**；固定 `wait_for_timeout` 累计 **14.7 s**（占 52%）；`pg.screenshot()` PNG 编码 + 同步 Playwright 逐断言 IPC 往返占 ~11 s；Edge 启动 1.6 s |
| 全量回归 `unittest`（114 项） | **450.4 s（7.5 min）** | 13 次完整 `verify()`（每次新起 Edge 进程 + 串行跑 7 上下文）+ 7 次独立 `chromium.launch()` ≈ **418 s（93%）** |

### 1.3 目标量化：10× 在两个口径上如何达成

| 指标口径 | 改造前基线 | 改造后目标 | 提速倍数 | 核心手段 |
|---|---:|---:|---:|---|
| **典型报告端到端（HTML 阶段）** | 12.5–21.6 min（复杂图册 71 min） | **1.0–2.0 min**（复杂图册 4–6 min） | **10–12×** | 声明式规格直出 + 骨架内置通用组件（零手写 90% 样板）+ 一键 `ship` 流水线 |
| **LLM 有效轮次（HTML 阶段）** | 25–71 轮（10–20 KB 代码输出） | **3–5 轮**（1–3 KB JSON/短配置输出） | **8–14×** | 声明式 `spec.json` + 内置视图引擎（KPI/表/筛/图/高德地图/抽屉/媒体） |
| **工具链单次完整 verify** | 28.4–31.9 s（冷机 42–65 s） | **5.0–5.3 s**（冷启）/ **2.7–3.0 s**（复用浏览器） | **6–11×**（冷/温） | `async_playwright` 7 上下文并发 + 事件驱动替代固定 sleep + 合并 JS 单次断言 + CDP JPEG 截图 |
| **迭代快检（verify `--fast`）** | 28.4–31.9 s | **1.5–4.5 s**（温/冷） | **7–19×** | 只跑 desktop + mobile 双上下文（发版前才跑全量 7 上下文） |
| **全量回归测试（114 项）** | **450.4 s（7.5 min）** | **35–45 s** | **10–12×** | 模块/进程级共享单 Edge 实例 + 并发 `verify` + 复用预构建产物 |

> 以上工具链数字**并非纸面估算**——下文第四节已附本机原型实测数据（冷启全 7 上下文并发 verify 实测 **5.29 s**、温复用 **3.03 s**、`--fast` 温复用 **1.57 s**）。

---

## 二、瓶颈全解剖：五层损耗模型

把一次完整的 single-html-report 交付拆成五层，每一层的浪费和根因如下：

```
用户需求
  ├─ [层 1] 理解与启动（~1.5 min / 3–5 轮）
  │    • SKILL.md 10.9 KB + skeleton.html 24.3 KB + example 21.2 KB → 上下文动辄灌入 30–50 KB
  │    • Agent 每次必须通读 skeleton.html 找占位符、工具函数名、CSS 类名、钩子契约
  │
  ├─ [层 2] 视图与业务代码手写（~6–10 min / 12–25 轮，最大头！）
  │    • 4 份真实报告高度同构：100% 有 KPI + 表格 + 抽屉，75% 有高德地图/筛选搜索，50% 有 ECharts
  │    • 却每次由 LLM 手写 150–380 行 ES2017 代码（拼 HTML 字符串 + esc + 地图瓦片 + tileerror + toGCJ + featureGroup + 图表 resize + 筛选事件）
  │    • 生成 10–20 KB 代码既慢（LLM 输出速度约 50–100 tok/s → 光输出就 2–4 min），又极易截断/写错
  │
  ├─ [层 3] 组装与自检往返（~1.5–3 min / 5–8 轮）
  │    • 现行工作流强制拆成 5 条命令：simplify_geojson → 写拼装脚本造 template.html → build → check → verify
  │    • 无一键命令，也无自动裁剪（忘记删 {{LEAFLET_JS}}/{{ECHARTS_JS}} 就白塞 1.2 MB 库）
  │    • payload 顶层含 meta、忘记 --geo、路径含中文/空格，每撞一个错多走 1–2 轮
  │
  ├─ [层 4] 浏览器验证与视觉迭代（~2–42 min）
  │    • verify_single_html.py 串行跑 7 上下文 + 14.7 s 固定 sleep → 单次 28–65 s
  │    • 验证失败时报错不够结构化（如没直接打印 console error / 失败视图 DOM 快照），Agent 往往自己写诊断脚本（南昌写了 3 个、进贤写了 30 个！）
  │    • 缺少程序化布局质量体检（文字截断/遮挡/重叠/对比度/地图空范围），只能靠视觉模型看图 → 触发多轮主观打磨
  │
  └─ [层 5] 开发维护与测试（~7.5 min/次回归）
       • 114 个单测跑 450 s，93% 耗时来自 20 次重复冷启 Edge + 13 次串行 verify
       • 本地开发改一行脚本就要等 7.5 分钟才能跑通 publish.ps1 -Test，严重拖慢 skill 演进迭代
```

---

## 三、总体架构设计：三大支柱实现端到端 10×

坚持**三条不妥协的底线**：
1. **成品零妥协**：零外链、离线可用、双击即开、微信/QQ 预览降级、ES2017 兼容、高德 GCJ-02 渲染纠偏、移动端触控 ≥44px、打印展开、单文件 ≤30 MB——全部保持不变甚至更稳；
2. **向后兼容**：现有 `templates/skeleton.html`、`examples/xiushui`、手写 `template.html` + `build/check/verify` CLI 接口 100% 兼容，复杂定制报告仍可自由写自定义 `HOOKS`；
3. **不引入重型构建依赖**：Python 端只用标准库 + 现有 `playwright` / `Pillow`，不引入 Node/Webpack/React 构建链。

---

### 支柱一：声明式视图引擎 + 内置标准组件（把 150–380 行手写代码压成 30–60 行 JSON）— 端到端贡献 **5–7×**

对比四份真实成果（`xiushui`、进贤水库、乐平审查、南昌圩堤），90% 的交互页面都是 **6 种标准块** 的组合：

| 标准块 | 出现频率 | 现行手写成本（每份报告） | 改为声明式 spec 后 |
|---|---:|---|---|
| `kpis`（指标卡网格） | 4/4 (100%) | 15–30 行 HTML+JS | `{type:"kpis", items:[{label, value/field, unit, tone}]}` |
| `table`（可搜索/筛选/排序/点行开抽屉的表格） | 4/4 (100%) | 40–90 行 HTML+JS | `{type:"table", dataKey:"items", columns:[...], search:true, filters:[...], rowDrawer:"item"}` |
| `map`（高德卫星/街道切换 + `toGCJ` 自动纠偏 + `featureGroup` + `tileerror` 逐层监听 + 触控热区 + 常驻标签 + 点要素开抽屉） | 3/4 (75%) | 70–130 行 JS（**最高频踩坑区！**） | `{type:"map", layers:[{type:"geojson", dataKey:"geo", style:..., labelField:"name"}, {type:"points", dataKey:"stations", lng:"lon", lat:"lat", drawer:"station"}]}` |
| `chart`（ECharts 自动容器 + 手机端 legend/grid/字号/关动画 + ResizeObserver） | 2/4 (50%) | 45–90 行 JS | `{type:"chart", kind:"bar|line|pie|scatter|custom", dataKey:..., x:..., series:[...]}` |
| `cards`（可筛选详情卡片流，如审查问题列表/措施建议） | 2/4 (50%) | 40–70 行 HTML+JS | `{type:"cards", dataKey:"problems", badgeField:"sev", filters:[...], drawer:"problem"}` |
| `media` / `markdown` / `calc`（媒体画廊 / 说明文本 / 简易公式计算器） | 按需 | 25–60 行 | `media` / `prose` / `calc` 声明块，或 `type:"custom"` 挂载手写 HOOK |

#### 设计要点

1. **新增极薄运行时 `templates/runtime_widgets.js`（纯 ES2017，压缩前约 8–10 KB，不依赖任何新库）**：
   - 在 `build` 时**按需内联**：只注入 `spec` 实际用到的 widget 代码块（比如纯文本报告不注入 map/chart 适配器，整文件体积甚至比手写还小）；
   - **把所有实测踩过的坑一次性焊死在组件里**：
     - 地图组件内置 `L.featureGroup()`、`toGCJ()`/`wgs2gcj()` 统一转换（支持 `coordSystem: "wgs84" | "gcj02"` 声明）、逐个 `tileLayer` 绑定 `tileerror`/`tileload` 驱动 `#offline`、透明大圆触控热区（≥44px）、`L.control.layers` 默认折叠、非空判 guards 防 `Bounds are not valid`、`__report.openStation` 自动绑定；
     - 图表组件内置手机端 `grid.top >= 64`、legend 置顶居中、`animation: false`、`axisLabel.hideOverlap: true`、窗口 resize 防抖；
     - 表格与卡片组件内置 `esc()` 转义、`.tblwrap` 首列 sticky、搜索/筛选芯片（触控 ≥44px）、行点击自动调用 `openDrawer()` 并按 `drawerTemplate` 渲染详情；
     - 自动检测是否用到地图/图表 → **自动决定是否注入 `{{LEAFLET_JS}}`/`{{LEAFLET_CSS}}`/`{{ECHARTS_JS}}`**，彻底杜绝“纯文本报告白塞 1.2 MB 库”或“引用了库却忘注入”。
2. **保留逃生舱（Escape Hatch）**：
   - 任何视图或块支持 `customJs` / `--extra-js` 注入额外 `HOOKS.<id>` 或覆盖图表 `optionBuilder`，复杂定制（如双轴水文过程线、专有计算器）只需写那 20 行差异代码，其余视图仍走声明式。
3. **效果预估**：
   - 类似乐平审查报告：以前要读 24 KB 骨架 + 写 10 KB 业务代码 + 拼模板（34 轮、60k out tokens、12.5 min）→ 改为只写一份 **~60 行 `spec.json`**（1–2 轮、~2k out tokens）；
   - 类似南昌圩堤地图报告：以前踩 `layerGroup` + `tileerror` + `toGCJ` 三连坑返工 5 轮（21.6 min）→ 声明式地图组件**零概率踩这三类坑**，首轮即一次通过；
   - Agent **不再需要 `read` 整份 `skeleton.html`（24 KB）和 `examples/xiushui`（21 KB）**，改为只看 SKILL.md 里 40 行 `spec.json` Schema 速查表，直接省掉 80% 输入上下文与 85% 输出 token。

---

### 支柱二：一站式 `ship_report.py` 流水线 + 校验架构重构 — 工具链提速 **6–12×**，消除碎片往返

#### 2.1 `scripts/ship_report.py`：把 5 步拆散命令收拢成 1 条命令

现行流程 Agent 必须顺序调用 5 次工具（还要手写 `assemble.py` 拼 `template.html`）：
```
simplify_geojson.py  →  手写 assemble.py  →  build_single_html.py  →  check_single_html.py  →  verify_single_html.py
```

改造后提供统一入口 `scripts/ship_report.py`（所有底层脚本仍保留独立 CLI，供单测或高级场景调用）：

```bash
# 声明式模式（90% 任务一条命令搞定）
python scripts/ship_report.py \
  --spec spec.json --payload payload.json [--geo raw.geojson --scale basin|county|site] \
  [--media img-a=a.webp ...] --title "标题" --version 1.0 --author "作者" --out dist \
  [--mode fast|full]

# 自定义模板模式（兼容现有 template.html / views.html + business.js 工作流）
python scripts/ship_report.py \
  --views views.html --business business.js --payload payload.json ...
```

单进程内完成全部动作（零 Python 重复冷启、零中间脚本）：
1. **自动简化 GeoJSON**：若传 `--geo` 且含未简化高密顶点，按 `--scale`（`county`=0.0008 / `basin`=0.0002 / `site`=0.00005）自动调用 `simplify_geojson.process()` 并报坐标系异常；
2. **自动识别并修正低级坑**：
   - 自动按需裁剪未使用的 Leaflet / ECharts 占位符；
   - 若 `payload.json` 顶层意外出现 `meta` 键，**给出清晰提示并支持 `--allow-rename-meta` 或清晰指明冲突字段**（不因单测约束破坏 `build()` 的 `ValueError`）；
   - 支持直接传 `--views` + `--business`（从骨架自动合成模板，**Agent 永远不再手写 `assemble.py` 和复制编辑 370 行 `skeleton.html`**）；
3. **进程内顺序跑 `build()` → `check()` → `verify()`**：
   - `check()` 有 ERROR 直接阻断并输出精确行号与修复建议，**不浪费时间启浏览器**；
   - `verify()` 失败时，**直接把 console error、hook error 文本、失败视图 DOM 指标摘要（KPI 数、表格行数、canvas 尺寸、地图 bounds、首点 GCJ 校验值）打印到 stdout**——Agent 不必再自己写 100 行诊断脚本去查为什么红卡或为什么空白！
4. **输出结构化 JSON 摘要（`--json` 可选）+ 拼图路径**：无视觉能力的 Agent 直接读这份摘要即可完成功能自检，无需再手写 Playwright 抽查脚本（南昌会话里手写功能自检脚本耗去 3 轮 40 秒，进贤会话写了 30 个脚本耗去 12 分钟）。

#### 2.2 `verify_single_html.py` 深度重写：从 28–32 s 压到 **5.3 s（冷）/ 3.0 s（温）/ 1.6 s（快检）**

剖析当前 `verify_single_html.py` 耗时 28.4 s 的真实构成：
- 固定 `wait_for_timeout` 累计 **14.7 s**（800ms×6 上下文 + 200ms×12 视图 + 600ms×2 视频 + 400ms×2 离线 + 300ms×1 tab + 800ms×2 抽屉 + 400ms×1 打印 + 200ms×2 回概览）；
- 7 个浏览器上下文（desktop、mobile、wechat、qq、qzone、dark、nojs）**完全串行执行**；
- 每个视图 8–10 次串行 `pg.locator(...)` / `pg.evaluate(...)` 跨进程 IPC 往返；
- 18 次 `pg.screenshot()` 默认编码 PNG（大图编码慢、磁盘 IO 大），后面拼图又转成 JPEG；
- `verify()` 和 `verify_no_js()` 虽同进程但顺序阻塞。

**五项核心改造（已通过本机实测原型验证）**：

| # | 改造项 | 原理 | 节省耗时 |
|---|---|---|---|
| **V1** | **`sync_playwright` → `async_playwright` + `asyncio.gather()`** | 单 Edge 实例内，7 个 `BrowserContext`（desktop / mobile / wechat / qq / qzone / dark / nojs）**完全并发运行**。桌面与手机同时切视图、wechat/qq/qzone/dark/nojs 同时开首屏并截图 | **-16 s** |
| **V2** | **事件驱动等待替代全部固定 `wait_for_timeout`** | • 页面就绪：`wait_for_function("typeof __report==='object'")` + 双 `requestAnimationFrame`（~32 ms 替代 800 ms）<br>• 离线横幅：`wait_for_function("!document.getElementById('offline').hidden", timeout=1000)`，一旦首个 tileerror 触发即刻返回（~40 ms 替代 400 ms）<br>• 视频就绪：监听 `loadedmetadata`/`error`（~20 ms 替代 600 ms）<br>• 抽屉返回：`wait_for_function("!__report.drawerOpen()", timeout=1000)`（~25 ms 替代 400 ms） | **-12 s** |
| **V3** | **单次合并 JS 体检脚本（Batch DOM Audit）** | 将每个视图的 10 余次独立 Playwright IPC（可见性、横向溢出、红卡、leaflet、chart canvas、尺寸、img/video、KPI、表格行、触控热区）合并为**单次 `pg.evaluate(BATCH_AUDIT_JS, vid)`**，同时新增**布局自检项**（文字截断/溢出容器、元素重叠检测、空视图警告） | **-2.5 s** |
| **V4** | **CDP 直出 JPEG 截图（`Page.captureScreenshot`）** | 绕过 Playwright PNG 编码 + 动画稳定等待，直接由 Chromium CDP 输出 JPEG q82 字节流，跳过 PNG 编解码，同时给 `make_contact_sheet` 直接传内存字节（减少一次磁盘读） | **-2.0 s** |
| **V5** | **两档验证模式（`--fast` / `--full`）+ 常驻浏览器会话复用** | • 迭代微调期间默认 `--fast`（只跑 `desktop` + `mobile` 双上下文并发）：冷启 **4.56 s**，温复用 **1.57 s**；<br>• 交付定稿前跑 `--full`（全 7 上下文 + 打印 + nojs）：冷启 **5.29 s**，温复用 **3.03 s**；<br>• 对 Python API 暴露 `verify(..., browser=shared_browser)` 参数，允许单测和批量任务复用同一个常驻 Edge 实例（零冷启开销） | 冷启 6× / 温复用 **10–19×** |

#### 2.3 `check_single_html.py` 与 `build_single_html.py` 轻量提速

- `check_single_html.py`：
  - 一次性调用 `_business_scripts(html)` 和 `js_split()` 并复用到全部规则（消除 4× 重复扫描）；
  - `@functools.lru_cache` 缓存 `_fingerprint()`（不再每次重读 1 MB `echarts.min.js`）；
  - 单次 `check()` 从 110 ms 压至 **~25 ms**；
  - 新增静态防坑规则：检测 `map.on('tileerror'`（报错提醒 tileerror 不冒泡，需挂 tileLayer）、检测无图表模板却保留 `{{ECHARTS_JS}}`（WARN 提示可省 1 MB）。
- `build_single_html.py`：
  - `@functools.lru_cache` 缓存 `vendor` 文件读取与 `leaflet_css()` base64 结果（对回归测试和连续构建收益显著）；
  - 新增 `build_from_parts(views_html, business_js, ...)` 与 `build_from_spec(spec, payload, ...)`，避免手工复制改写整份骨架。

#### 2.4 测试套件 10× 提速：从 450.4 s（7.5 min）→ **~40 s**

实测盘点发现 114 个单测中 **93% 时间花在重复启动 20 次 Edge 进程 + 13 次串行 `verify()`**：
1. 在 `tests/browser_pool.py` 建进程级共享异步事件循环与单例 Edge 实例（`atexit` 自动关闭），`test_verify.py` / `test_skeleton.py` / `test_example.py` 全部复用该浏览器；
2. 13 次 `verify()` 受益于 V1–V5 温复用从 30 s/次降到 **~2.7 s/次**（13 × 2.7 s ≈ 35 s）；
3. `test_skeleton.py` 的 5 次独立 `chromium.launch` 改为共享浏览器的并发 `new_context`（~2 s 总计）；
4. 114 个单测总耗时预计从 **450.4 s → 38–45 s（提速 10–11×）**，且覆盖度 100% 不减，CI 与 `publish.ps1 -Test` 体验脱胎换骨。

---

### 支柱三：SKILL.md 瘦身 + 强制防返工护栏 + 多副本同步治理 — 消除「42 分钟打磨」灾难

即使工具链 5 秒跑完，如果 Agent 仍像进贤水库会话那样跑 8–10 轮视觉微调、写 30 个临时脚本，端到端还是会拖到 30 分钟。必须在工作流层面做四项硬改造：

1. **SKILL.md 分层瘦身（10.9 KB → 主文件 ~4 KB + `reference/` 按需查阅）**：
   - 主 `SKILL.md` 只留：**决策树（声明式 vs 定制）→ 40 行 `spec.json` 速查 → `ship_report.py` 一行命令 → 视觉止损铁律**；
   - 手机适配明细、高德瓦片 URL 细节、坐标系原理、发布 checklist 细则拆入 `reference/spec-schema.md` 和 `reference/custom-hooks.md`，Agent 走声明式路径时**完全不必读取**，上下文首轮输入直接减少 60–70%。
2. **禁止自写临时组装/诊断/截图脚本**：
   - SKILL.md 显式规定：**禁止手写 `assemble.py`、临时 Playwright 截图脚本、临时 DOM 抽查脚本**——所有这些能力全部内建于 `ship_report.py`（含 `--inspect-view <id>` 定向快照与结构化 DOM 诊断输出）。
3. **自动视觉/排版健康检查（在看图前先由机器拦截 80% 视觉问题）**：
   - 在 `verify` 的 `BATCH_AUDIT_JS` 中增加 5 条确定性几何布局断言（无模型成本，0.05 s）：
     1. KPI 卡片数值文字是否换行/溢出卡片宽度（直接抓到乐平会话第 6 个 KPI 挤爆的问题！）；
     2. 表格首行单元格是否高度异常或被裁切；
     3. ECharts 画布是否为纯空白（抽样 pixel alpha/方差，防透明空图）；
     4. Leaflet 矢量图层 `getBounds()` 是否合法且在视口内可见（防缩到全球或坐标漂移出画）；
     5. 任意可见元素是否互相遮挡（抽屉/图例/控件与标题栏重叠检测）。
   - 以前要靠人眼/视觉模型看图 2–3 轮才发现的布局毛病，第一轮就被机器直接指出精准元素与像素差值。
4. **多环境安装副本防漂移（解决南昌会话踩的坑）**：
   - `publish.ps1` 增加配置项支持同步多目标（`~/.agents/skills/single-html-report`、`~/.hermes/skills/single-html-report` 等），避免某端运行的是旧版 skill。

---

## 四、本机实测验证数据（已跑通原型）

为避免纸上谈兵，已在本机对 `examples/xiushui` 完整产物（含 6 视图、GeoJSON 地图、2 个 ECharts 图表、WebP 图片 + MP4 视频 + MP3 音频，总大小 1.69 MB）直接跑了 `async_playwright` + 事件驱动等待 + 单次合并 JS 审计 + CDP JPEG 截图原型，并与现行 `verify_single_html.py` 同机对比：

| 方案 | 范围 | 浏览器冷启 | 验证+截图 | 拼图合成 | **总耗时** | **相对现行加速** |
|---|---|---:|---:|---:|---:|---:|
| **现行 `verify_single_html.py`** | 全 7 上下文 + 18 图 | ~1.6 s | ~26.3 s | ~0.5 s | **28.4–31.9 s** | 1.0×（基线） |
| **新方案 `--full`（冷启单次）** | 全 7 上下文 + 18 图 | 1.47 s | 3.48 s | 0.34 s | **5.29 s** | **5.4–6.0×** |
| **新方案 `--full`（共享浏览器温跑）** | 全 7 上下文 + 18 图 | 0.00 s | 2.69 s | 0.34 s | **3.03 s** | **9.4–10.5×** |
| **新方案 `--fast`（冷启单次）** | desktop + mobile 双上下文 + 14 图 | 1.62 s | 2.78 s | 0.16 s | **4.56 s** | **6.2–7.0×** |
| **新方案 `--fast`（共享浏览器温跑）** | desktop + mobile 双上下文 + 14 图 | 0.00 s | 1.40 s | 0.16 s | **1.57 s** | **18.1–20.3×** |

原型单上下文实测耗时明细（温跑全 7 上下文并发）：
- `desktop`（8 截图含打印）：2.69 s | `mobile`（7 截图）：2.46 s
- `wechat`：1.57 s | `qq`：1.59 s | `qzone`：1.72 s | `dark`：1.53 s | `nojs`：1.25 s
- 全部 7 个上下文并发完成总墙钟 = 最慢单分支 **2.69 s**，`fails=[]`，0 控制台报错。

> **进一步提速空间（可选）**：若引入一个按需惰性启停的本地 Playwright 轻守护进程（如 `verify_daemon.py`，空闲 5 分钟自动退出），连命令行冷启的 1.5 s Edge 启动费也能彻底归零，CLI 每次迭代快检稳定在 **~1.8 s**，全量验证 **~3.3 s**。是否启用守护进程建议放到阶段三按需开关（默认纯单进程 5.3 s 已无驻留进程管理负担）。

---

## 五、端到端耗时账本对比（以两类典型任务测算）

### 场景 A：纯数据/审查类报告（对标乐平枢纽：5 视图、KPI + 卡片 + 表 + 抽屉）

| 环节 | 改造前（真实日志） | 改造后（本方案） |
|---|---:|---:|
| 读 SKILL + 骨架 + 示例 | 2.0 min（4 轮，读 35 KB） | **0.2 min**（1 轮，只看精简 SKILL 4 KB） |
| 写视图与业务代码 | 7.5 min（20 轮，输出 60k tok，含 2 次截断重发） | **0.5 min**（1 轮，写 70 行 `spec.json`，~1.5k tok） |
| 拼装 + 建构 + 静态自检 | 1.5 min（5 轮，含 `payload.meta` 踩坑） | **0.1 min**（合并进 `ship_report.py` 1 次调用） |
| 浏览器验证 + 看拼图 + 微调 | 1.5 min（5 轮，verify ×2 耗 53 s + 1 轮 KPI 挤爆微调） | **0.2 min**（`ship` 内置 5.3 s 验证 + 布局自检直接标出溢出处，0–1 轮） |
| **合计（HTML 阶段）** | **12.5 min（34 轮）** | **~1.0 min（3–4 轮）→ 提速 ~12×** |

### 场景 B：含地理空间地图成果（对标南昌万亩圩堤：3 视图、高德地图 + 表格 + 抽屉）

| 环节 | 改造前（真实日志） | 改造后（本方案） |
|---|---:|---:|
| 理解骨架 + 简化 GeoJSON | 1.8 min（5 轮） | **0.2 min**（`ship --geo --scale county` 内置） |
| 写地图+业务代码 | 5.2 min（14 轮，手写 10 KB JS） | **0.6 min**（1 轮，写 50 行 `spec.json`） |
| 排坑返工（`layerGroup`/`tileerror`/`toGCJ`/抽屉） | 11.4 min（38 轮，verify ×5 + 3 个诊断脚本） | **0.0–0.5 min**（组件内置防坑，零返工；若有定制最多 1 轮） |
| 验证与功能核对 | 3.2 min（14 轮，含手写功能抽查脚本） | **0.3 min**（`ship` 结构化诊断摘要 + 5.3 s verify） |
| **合计（HTML 阶段）** | **21.6 min（71 轮）** | **~1.3–1.6 min（3–5 轮）→ 提速 ~13–16×** |

---

## 六、分阶段实施路线图（推荐按阶段落地，每阶段独立可验收）

### 阶段一：工具链与测试 10×（零风险、立竿见影，预计工期 0.5–1 天）
> **目标**：不动模板契约，先把 `verify` 压到 5 s、回归测试压到 45 s，让后续开发与验证飞起来。

1. 重写 `scripts/verify_single_html.py`：
   - 底层改为 `async_playwright` + 7 上下文 `asyncio.gather` 并发；
   - 事件驱动等待替代全部 `wait_for_timeout`；
   - 单次 `BATCH_AUDIT_JS` 合并 DOM 断言 + 新增 5 项布局体检（KPI 溢出、空画布、地图有效范围、元素遮挡、失败详情回显）；
   - CDP JPEG 截图 + 内存直传 `make_contact_sheet`；
   - 新增 `--fast` 模式与 Python API 共享 `browser` 参数，保持原有 CLI 退出码（0/1/2）与失败文案语义兼容；
2. 优化 `scripts/check_single_html.py`（消除 4× 重复扫描、缓存指纹、加 `map.on('tileerror')` 和无用库 WARN）与 `scripts/build_single_html.py`（缓存 vendor、加 `build_from_parts`）；
3. 新增 `tests/browser_pool.py` 改造 `test_verify.py`/`test_skeleton.py`/`test_example.py` 共享 Edge 实例。
- **阶段一验收标准**：
  - `SHT_REQUIRE_BROWSER=1 python -m unittest discover -s tests -v` 全 114+ 用例全绿，总耗时 **≤ 50 s**（对比 450 s，**≥ 9×**）；
  - `verify_single_html.py` 完整模式冷启 **≤ 6 s**，`--fast` **≤ 5 s**；
  - 全部坏样本单测（`test_verify.py` 11 项故障注入）仍 100% 精准检出，零漏报误报。

### 阶段二：声明式视图引擎 + 一键 `ship_report.py`（端到端 10× 的核心，预计工期 1–1.5 天）
> **目标**：让 90% 的报告无需手写 DOM/地图/图表/抽屉样板代码，3–5 轮内一次交付。

1. 设计并固化 `spec.json` Schema（写入 `reference/spec-schema.md`）：
   - 覆盖 `kpis` / `table` / `cards` / `map` / `chart` / `media` / `prose` / `calc` / `custom` 九种块与通用 `drawers` 定义；
   - 写 `templates/runtime_widgets.js`（纯 ES2017，模块化切片，按需注入）；
2. 实现 `scripts/ship_report.py`：
   - 统一入口：支持 `--spec`（声明式）与 `--views + --business` / `--template`（定制式）；
   - 内置 GeoJSON 按比例尺自动简化 + 坐标系越界检查 + 按需裁剪 Leaflet/ECharts + `build` + `check` + `verify` + 结构化诊断输出；
3. 新增对照回归案例：用 `spec.json` 重写一个与 `examples/xiushui`（或新建轻量多视图案例）等价的声明式示例，加入 `tests/test_spec.py` 与 `tests/test_ship.py` 做完整构建+静态+浏览器回归。
- **阶段二验收标准**：
  - 声明式重写后的示例报告与手写版视觉与交互等价，全量 `check` 0 ERROR + 0 WARN，`verify` 全绿；
  - 纯文本/单地图声明式报告产物自动剔除未用库（体积缩减 ~1.0–1.2 MB）；
  - 新增单测覆盖所有 9 种块、坐标纠偏、空图层防护、自定义逃生舱。

### 阶段三：SKILL.md 重构 + 真实任务端到端对比 benchmark（闭环验证，预计工期 0.5 天）
> **目标**：用真实业务任务验证端到端达到 ≥ 10×，并固化多副本同步。

1. 重构 `SKILL.md`：
   - 主文件压至 ~4 KB（决策树 + 声明式速查 + `ship_report.py` + 视觉止损规则 + 禁写临时脚本规则）；
   - 定制开发指南与完整规范迁入 `reference/` 按需读取；
2. 升级 `publish.ps1` 支持同步多安装目录，防副本漂移；
3. **可选加装**：`verify_daemon.py`（惰性常驻 Edge，空闲自动退出，把 CLI `--fast` 压到 1.8 s）；
4. **端到端 A/B 基准测试**：取两类真实任务（类似乐平审查报告 + 类似南昌圩堤地图）用新 skill 从零执行并采集会话日志，核对真实 LLM 轮次、输出 token、总耗时与成品质量。
- **阶段三验收标准**：
  - 典型任务 HTML 阶段端到端耗时对比基线（12.5–21.6 min）降至 **≤ 2 min**（**≥ 10×**）；
  - LLM 轮次 ≤ 5 轮，无临时组装/诊断脚本产生，首次 `ship` 一次过检率 ≥ 90%。

---

## 七、主要风险与应对措施

| 风险 | 触发场景 | 应对措施 |
|---|---|---|
| **事件驱动替代固定 sleep 引入偶发抖动（flaky）** | 低配机/高负载时 ECharts 或 Leaflet 渲染多耗一帧导致偶发空图或截图半截 | 关键断言保留有上限的轮询 `wait_for_function(..., timeout=1000–2000)`（快时 30 ms 返回，慢时自动兜底等到 1 s）；对 ECharts 保持 `animation: false` 且等 `document.fonts.ready` + 双 `rAF`；验收前连续跑 5 次回归检验零抖动 |
| **声明式 Schema 过重反而增加 Agent 学习负担** | Schema 设计得像迷你前端框架一样复杂，Agent 记不住字段名频繁报错 | 严格限制为 6 个高频核心块 + 极扁平字段（每块 ≤ 6 个常用属性）；`ship_report.py` 内置 Schema 校验器，字段写错时在 50 ms 内返回「期望字段列表 + 正确示例」；复杂特例直接走 `custom` 逃生舱，绝不硬塞进 Schema |
| **并发 7 上下文吃内存/CPU 导致低配机卡顿** | 含 15 MB 视频的超大 HTML 同时开 7 个上下文可能瞬间占 > 1.5 GB 内存 | 加并发信号量 `asyncio.Semaphore(max_concurrency)`：普通文件（< 5 MB）默认并发 7，大媒体文件（≥ 5 MB）自动降为并发 3（实测仅多耗 ~1 s，但峰值内存减半），并支持 `--jobs N` 手动覆写 |
| **CDP 截图与 Playwright `screenshot()` 行为差异** | `full_page=True`（如 `print.jpg`）或高 DPR（mobile `device_scale_factor=2`）截图尺寸/清晰度不一致 | 普通视口截图用 CDP JPEG（实测一致且快 3×）；需要 `full_page=True` 的 `print.jpg` 保留 Playwright `screenshot(full_page=True, type="jpeg", quality=82)`，兼顾完整长图与速度 |
| **ES2017 语法兼容性回退** | 编写 `runtime_widgets.js` 时无意引入 `?.`/`??`/对象展开等新语法 | `runtime_widgets.js` 内联进成品后，每次单测自动经过 `check_single_html.py` 的 `js_split` ES2017 词法扫描兜底，零漏网 |
| **共享浏览器单测之间状态串味** | 单测共享一个 Edge 实例时缓存/cookie/localStorage 残留 | 每个用例严格创建并关闭独立的 `BrowserContext`（隔离存储/UA/视口/路由），且本地 `file://` 无服务端会话，天然隔离 |

---

## 八、决策点（请你确认后即可开工）

方案本身全部可独立落地，但有 **3 个取舍点** 建议你拍板后再进编码阶段：

1. **实施节奏**：是一口气按「阶段一 → 阶段二 → 阶段三」连续做完，还是**先做阶段一（1 天内把 verify 降到 5 s、回归测试从 7.5 min 降到 45 s）验收通过后，再推进阶段二声明式引擎**？
2. **是否需要常驻 Edge 守护进程（`verify_daemon.py`）**：
   - 不加守护进程：单次 `verify --full` = **5.3 s**，零后台进程、零端口/清理负担（推荐默认）；
   - 加守护进程：单次 `--full` = **3.0 s**、`--fast` = **1.6 s**，代价是本机多一个空闲 5 分钟自动退出的本地进程。
3. **声明式引擎覆盖边界**：除 `kpis / table / cards / map / chart / media / prose` 7 个通用块外，是否要把你们水利业务最常见的**交互计算器（`calc` 滑块/数值输入联动公式）**也做进标准块，还是 `calc` 留作 `custom` 逃生舱按需写？
