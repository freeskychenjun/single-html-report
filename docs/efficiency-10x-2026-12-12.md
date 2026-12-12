# single-html-report 10× 执行效率方案

- 日期：2026-12-12
- 状态：**P1 全部落地**；**P2 以「单命令 + 失败修复建议」的形式并进 `ship_report.py`**（原方案的 `sht` 子命令、预检规则表、`diagnose.json` 未单做）；**P3 落地**为 `gen_views.py` + `templates/blocks.js` + `examples/spec`（声明式规格，业务代码 0 行）；**P4 未做**
- 目标：把"用这个 skill 做一份单文件 HTML 成果"的执行效率提高 10 倍

---

## 0.4 落地结果（2026-12-12 实测，先看这一节）

已改的内容：

| 改动 | 文件 | 效果 |
|---|---|---|
| 验证器重写：7 上下文**并发** + 条件等待替代固定 sleep + CDP 截图 + 进程级共享会话 | `scripts/verify_single_html.py`（325 → ~770 行） | 单次完整验证 **31.4 s → ~8 s**（冷启）；同进程复用会话 **3.6–4.3 s** |
| 常驻验证服务（一行 JSON 协议，`--serve 8791` / `--use 8791`） | `scripts/ship_report.py` | 后续每轮 **3.6 s**（Edge 冷启 2.5 s + 首次解析 2.5 s 只付一次）；`--fast` 热跑 **3.1 s** |
| 单命令管线：build → check → verify → 中文报告（含**修复建议**、体积构成、耗时分解） | `scripts/ship_report.py`（新增 ~260 行） | 三次工具调用变一次；失败项直接给"改哪里" |
| 布局体检（KPI 溢出 / 图表全透明 / 图例压页头 / 文本被裁）升级为 WARN 不判失败 | `scripts/verify_single_html.py` | 保留人工复核该看的东西，不制造假失败 |
| 双 rAF 之后加一次 200 ms 有界 settle（并发下只付一次），兜住"首帧后 DOM 才变更"的页面 | `scripts/verify_single_html.py`（`SETTLE_MS`） | 保住旧版 200 ms/视图 的检出能力：注入的"100 ms 后清空表格"变异仍被抓到 |
| 回归测试共享一个浏览器会话（9 次 verify 全部热态） | 同上（`get_session()` + atexit） | 全量回归 **450.4 s → 133.4 s**（159 项全绿；比 P1 的 122.4 s 多出的是新增的 36 项规格模式测试） |
| SKILL.md 工作流 6–8 步改为单命令 + `--fast` + 止损规则 | `SKILL.md` | 少三次往返，明确"什么不必再看截图" |
| 声明式视图规格：`views.json` 九种块 → 生成 `views.html` + `business.js` + `template.html`，生成期把每个字段路径对着 payload 校验一遍 | `scripts/gen_views.py`（新增 ~540 行）+ `templates/blocks.js`（~380 行） | 业务代码 **0 行**出成品；字段拼错在生成期报「第几个视图第几个块」，不再等到浏览器变红卡 |
| 规格模式接进单命令：`ship_report.py --spec views.json --payload data.json ...`（自动生成模板、自动带上 `media[]`、`--spec`+`--update` 互斥） | `scripts/ship_report.py` | 规格产物走**同一套** build/check/verify，没有第二条质量线 |
| 规格模式回归样例与夹具 | `examples/spec/`（5 视图 10 块，0 行业务代码）+ `tests/test_gen_views.py`（31 项）+ `tests/test_ship.py` 的 SpecMode/BrowserSpec | 生成器行为与 id 约定被测试锁住；端到端含浏览器验证 |

实测对照（同一台机器、同一个 1.69 MB 样本、各跑 2–3 次取中位）：

| 口径 | 改造前 | 改造后 | 倍数 |
|---|---|---|---|
| 完整验证（冷启一次进程） | 31.4 s | **7.9–8.1 s** | **3.9×** |
| 完整验证（常驻服务热跑） | 31.4 s | **3.6–4.3 s** | **7.3–8.7×** |
| `--fast`（桌面 + 手机，常驻热跑） | 31.4 s（没有此模式） | **3.1 s** | **10.1×** |
| 一轮迭代的**墙钟**（含组装 + 自检） | 32.1 s | **3.6 s**（`--use` 热）/ **8.0 s**（冷启） | **8.9× / 4.0×** |
| 全量回归 | 450.4 s（114 项） | **133.4 s**（159 项） | **3.4×** |
| 交给 agent 看的图 | 21 张（逐张读） | **1 张拼图**（+ 需要时 1–2 张单图） | 读取成本 ~10× |

**没做到 10× 的两处，如实写在这里**：① 冷启单次验证只能 3.7×——Edge 启动 2.7 s 与首次解析 1.7 MB 里的 ECharts 2.5 s 是硬成本，除非进程常驻（`--serve` 已提供）；② 回归 3.4×，因为剩下的是 build/check/simplify 的纯 CPU 与用例本身，不再是等待。**要真正吃到 10×，必须用常驻服务跑迭代**——这也是 SKILL.md 6b 的推荐姿势。

---

## 0. 结论（TL;DR）

**能做到 10 倍的，是"每轮执行"；要做到端到端 10 倍，必须同时消灭返工轮次和手写代码量。**

| 口径 | 现状（实测） | 方案后（目标） | 倍数 | 依据 |
|---|---|---|---|---|
| 单轮工具链：build → check → verify | **32.1 s** | **2.0–3.0 s** | **10.6–15.7×** | 原型实测（热态 1.82–2.30 s） |
| 单视图定向复核 | 32.1 s（要跑全量） | **0.9 s** | **~35×** | 原型实测 |
| 本职段：数据已就绪 → 通过验证 + 拼图核对 | 12–21 min（三份真实会话） | **1.5–2.5 min** | **8–12×** | 见 §1.2 成本模型 |
| 端到端（含数据整理，72 min 那次） | 72 min | **10–12 min** | **6–7×** | 见 §3.2；数据适配器达标后 ~7 min |
| 全量回归 | 450 s | **< 60 s** | **7.5×** | verify 提速 + 并行 |

> 本节是**方案期的目标值**。已落地部分的实测对照见 §0.4：单轮压到 3.6 s（`--use` 热）/ 3.1 s（`--fast` 热），但「0.9 s 定向复核」与「回归 <60 s」没做到——前者需要按视图粒度缓存断言结果（P3 声明式视图才有意义），后者剩下的是纯 CPU，不是等待。

实现路径不是"把现有脚本调快一点"，而是换执行模型：

1. **常驻 + 并行的验证器**：6 个上下文同时跑，条件等待代替固定 sleep，截图只在失败时按需生成。
2. **文本诊断代替看图**：把"哪里错了、缺什么、改哪个文件哪一行"直接打出来（≤20 行 JSON/文本）；人眼只看一张交付拼图。
3. **声明式视图规格**：agent 写 60 行 `views.json`，生成器产出经过测试的 HTML/JS；把"手写 700 行 + 10 轮视觉微调"变成"填规格 + 一条命令"。
4. **数据预检前置**：类型、经纬度、空值、表格列数、媒体缺失在浏览器之前就报错，消灭"一次数据错误 = 一轮返工"。
5. **单入口 `sht`**：一条命令跑完 build + check + verify + 诊断，减少 3 次工具往返和 3 份输出。

**明确不做**：不删断言、不降低检查标准、不靠"少看图"换速度。速度来自"同样的断言、更少的等待与往返"。

---

## 1. 基线：现在慢在哪（全部实测）

### 1.1 工具链实测

环境：Windows 10 / i7-12700 / Python 3.14 / playwright + 系统 Edge；样本 `examples/xiushui/dist/修水水系成果示例_v1.3_20261212.html`（1.69 MB，6 视图）。

| 环节 | 实测 | 说明 |
|---|---|---|
| `build_single_html.py` | 0.05 s（进程内）/ 0.36 s（含启动） | 主要是拼接 + base64 |
| `check_single_html.py` | 0.18–0.35 s | 静态扫描 |
| `verify_single_html.py`（通过） | **31.4 s** | 6 上下文**串行**；`CONTEXTS` 见 `scripts/verify_single_html.py:19` |
| 其中：6 个上下文页面加载 | 8.5 s | desktop 2.87 / mobile 1.19 / wechat 1.13 / qq 1.11 / qzone 1.12 / dark 1.11 / nojs 0.19 |
| 其中：固定 sleep | ≈ 11 s | `wait_for_timeout(800)` ×6（`:67`）、每视图 200 ms（`:216`，desktop+mobile 共 12 次）、收尾 200 ms ×6（`:290`）、视频 600（`:238`）、离线 400（`:243`）、tab 300（`:254`）、抽屉 400+400（`:264-268`）、打印 400（`:273`） |
| 其中：截图 | 3–6 s | 每轮 **20 张**：逐视图 12（`:246-247`）+ 首屏 6（`:291`）+ print 1（`:288`）+ nojs 1（`:81`），再拼一张 `contact-sheet.jpg` |
| 全量回归 | **450.4 s / 114 tests** | 测试里有 **9 次 `v.verify()`** + 5 次单独 `chromium.launch`（`tests/test_verify.py`、`tests/test_skeleton.py`、`tests/test_example.py`）；verify 占 ~65% |

**关键事实**：页面加载并不慢（每上下文 1.1–2.9 s），31 s 里约 24 s 是"固定等待 + 逐项断言往返 + 截图"。也就是说，这 24 s 是纯工程浪费，不需要牺牲任何检查就能拿回来。

### 1.2 真实任务实测（会话日志归因）

| 任务 | 总时长 | 分解 | 关键浪费 |
|---|---|---|---|
| 进贤县水库（pi + deepseek-v4.1-flash） | 72 min | **视觉迭代 42 min**（verify 4 次、自写 7 个截图脚本、逐张 read 21 张截图、微调 10 轮） | 每轮 ≈ 4.2 min；一次性脚本 30 个 |
| 乐平枢纽审查意见（pi） | 28.8 min | 数据准备 ~16 min；**HTML 阶段 12.5 min**（LLM 691.6 s / 34 轮 / 6.0 万输出 token；工具 57.2 s） | write 输出截断 2 次、payload 顶层 `meta` 被拒、纯文本报告忘删库占位符、verify ×2 = 52.7 s |
| 南昌万亩圩堤（Hermes） | — | HTML 段 LLM 613 s / 71 步 + 工具 680.9 s / 77 次 | verify 首次 65.6 s 失败（离线横幅 + `layerGroup.getBounds`）、返工 3 次 build、GCJ 偏移 670 m 被用户肉眼发现 |

**成本模型**（进贤县那次 42 min / 10 轮）：

```
一轮 = 改代码 60–90 s
     + build+check 0.7 s
     + verify 32 s（失败时 ×2）
     + 读 2–4 张 1280×900 截图（视觉 token + 往返延迟）10–40 s
     + 重新定位/思考 30–60 s
     ≈ 3.5–5 min   → 10 轮 ≈ 42 min
```

对照三份日志：**轮次就是成本单位**。10 倍 = 轮次 10→≤2，且每轮 4.2 min→~1.2 min。

### 1.3 为什么"脚本已经很快了"却仍然慢

- build+check 只有 0.7 s，但每轮还要 32 s 的 verify 和 20 张截图；
- verify 的失败信息指向"产物第 980 行"（`b64blob` 读 null），不指向源文件；
- 数据错误（空数组、经纬度颠倒、漏传媒体）要等浏览器渲染完才暴露；
- 每次都要重写 300–700 行 HTML/JS（示例 `examples/xiushui/business.js` 189 行只是 6 个视图的骨架），错误面大；
- SKILL.md 135 行 / 19 KB，每次会话先读一遍，再在 11 步里试错。

---

## 2. 瓶颈归因（按可压缩性排序）

| # | 瓶颈 | 证据 | 可压缩 |
|---|---|---|---|
| 1 | 验证器串行 + 固定 sleep + 冷启动/关闭 | 31.4 s；`launch` 3.0–3.5 s、`browser.close()` **6.6–7.2 s** | → 2.0–3.0 s |
| 2 | 每轮 20 张截图 + 逐张看图 | 42 min 里的大头；21 张 read | → 3 张 + 拼图 |
| 3 | 手写视图代码 | 示例 189 行；真实任务 300–700 行 | → 60 行规格 |
| 4 | 数据错误晚暴露 | 漏媒体 → 6 视图红卡；GCJ 偏移靠肉眼 | → preflight |
| 5 | 错误信息不指源码 | 产物行号 980 / 8000 | → file:line |
| 6 | 回归 450 s | 9 次 verify × 30 s | → <60 s |
| 7 | 文档 19 KB + 11 步 | 读+试错 | → 70 行执行卡 |

---

## 3. 目标与验收

### 3.1 硬指标（必须可测）

| 指标 | 现状 | 目标 | 测法 |
|---|---|---|---|
| `sht dev` 单轮（热态） | 32.1 s | **≤ 3.0 s** | 连续跑 3 次取中位数 |
| `sht dev` 单轮（冷态，无 daemon） | 32.1 s | ≤ 6.0 s | 停 daemon 后跑 |
| `sht dev --view map --ctx desktop,mobile` | 32.1 s | **≤ 1.0 s** | 同上 |
| build + check | 0.7 s | ≤ 0.4 s | 单元基准 |
| 全量回归 | 450 s | **≤ 60 s** | `SHT_REQUIRE_BROWSER=1` |
| 断言 parity | — | **100%** | 变异夹具全捕获（§5.6） |
| 真任务返工轮次 | 10 | **≤ 2** | 基准任务计时 |
| 本职段（数据就绪→通过+核对） | 12–21 min | **≤ 2.5 min** | 3 任务 × 3 次中位数 |
| 端到端 72 min 类任务 | 72 min | ≤ 12 min | 同上 |

### 3.2 端到端怎么到 10 倍（算术）

以 72 min 那次为例：

| 组成 | 现状 | P1+P2 | +P3 | 依据 |
|---|---|---|---|---|
| 数据整理 | 12 min | 6 min | 3 min | preflight + CSV/Excel 适配器 |
| 视图编写 | 10 min | 6 min | 2 min | `views.json` 规格 |
| 视觉迭代（10 轮） | 42 min | 10 min（4 轮） | 3 min（2 轮） | 每轮 1.2 min |
| 打印/实机/交付 | 8 min | 4 min | 2 min | `sht final` |
| **合计** | **72 min** | **26 min（2.8×）** | **10 min（7.2×）** | |

要稳定到 7.2 min（10×），还差 3 min，只能从"数据已结构化"里省：这要求适配器（CSV/Excel/SQLite → payload）覆盖常见数据源，属于 P3 的 stretch 项。
**但对多数任务（数据已在 Excel/JSON、视图 ≤4 个），本职段本来只有 12–20 min，P2 后即可做到 1.5–2.5 min，即 8–12×。**

---

## 4. 方案总览

```
report.json（meta + data + views）      media/  geo.json
        │                                   │
        ├── sht data   preflight（静态，<0.1s）── 类型/范围/经纬度/列数/媒体/路径
        │
        ├── sht lint   源文件扫描（<0.1s）──── ?./layerGroup/GCJ/100vh → file:line
        │
        └── sht dev ─ build(0.1s) ─ check(0.2s) ─ verify(daemon 并行 1.8–2.3s)
                              │                        │
                              └──── diagnose.json ─────┘
                                     （≤20 行文本；失败才截图）
        │
        └── sht shots（3 张 + 拼图） → sht final（打印检查/体积/命名/交付）
```

新增文件：

| 文件 | 作用 | 规模估计 |
|---|---|---|
| `scripts/sht.py` | 单入口 CLI（new/data/lint/dev/verify/shots/final/bench/serve/doctor） | ~350 行 |
| `scripts/verifyd.py` | 常驻验证器（CDP 复用 + 并行上下文 + 诊断） | ~450 行 |
| `scripts/diagnose.py` | 失败码 → 提示 → 源位置；文本/JSON 渲染 | ~200 行 |
| `scripts/preflight.py` | 数据预检规则 | ~250 行 |
| `scripts/spec.py` | `views.json` → `views.html` + `hooks.gen.js` | ~500 行 |
| `templates/blocks.js` | 运行时 block 渲染（kpi/table/chart/map/figure/notes/calc） | ~300 行 |
| `reference/*.md` | 从 SKILL.md 拆出的细则 | — |
| `bench/` | 3 个基准任务 + 计时脚本 | ~200 行 |

不动的：`build_single_html.py` / `check_single_html.py` / `verify_single_html.py` 的公开函数与 CLI 保持兼容（`sht` 只做编排），`publish.ps1 -Test` 仍可跑。

---

## 5. P1：验证器 10×（1.5 天）

### 5.1 并行上下文（已用原型验证）

`asyncio.gather` 同时开 6 个 context（desktop/mobile/wechat/qq/qzone/dark）+ nojs，共用一次 Edge 启动。原型实测：

| 场景 | 实测 |
|---|---|
| 冷启动一轮（含 launch + close） | 13.0 s（launch 3.03 + gather 到 8.98 + close 6.6） |
| 热态全量一轮 | **1.82–2.30 s** |
| 定向 2 上下文 × 1 视图 | **0.9 s** |
| 失败检出 | 在漏媒体的坏产物上报红卡/空表/console.error，与旧 verify 同类 |

注意：并行只解决"串行"，不解决"启动/关闭"。`browser.close()` 实测 6.6–7.2 s，必须靠 daemon 摊掉（§5.4）。

### 5.2 条件等待替代 sleep

```python
# 现在：sleep 800ms + 每视图 200ms，共 ~11 s
pg.wait_for_timeout(800)

# 改为：等状态，超时即失败并带选择器
await pg.wait_for_function("typeof window.__report === 'object'", timeout=3000)
await pg.wait_for_selector("#map .leaflet-container", state="attached", timeout=2000)
await pg.wait_for_function("document.querySelector('#view-map').classList.contains('on')", timeout=1500)
```

超时不是"静默放过"，而是产生一条 `TIMEOUT` 失败项（带 selector 和当前状态），比 sleep 更快也更严格。

### 5.3 截图策略：20 张 → 3 张

| 场景 | 现在 | 改为 |
|---|---|---|
| 通过 | 20 张 + 拼图 | 交付时 3 张（desktop / mobile / nojs）+ 拼图 |
| 失败 | 20 张 | 只截失败上下文 + 失败视图，`clip` 到元素 bbox 外扩 40px |
| 调试 | — | `--shots all` 恢复全量 |

拼图从 20 张变 3 张后，看图 token 和"找不到重点"的问题一起消失。

### 5.4 常驻验证器（daemon）

```
sht serve                     # 启动一次 Edge（3.0–3.5 s），监听 127.0.0.1:9333
sht dev / sht verify          # connect_over_cdp（~0.1 s），建 context、跑、关 context，进程退出
```

- 握手：`{pid, version, skill_hash}`；版本不符自动重启。
- 空闲 30 min 自动退出；`--no-daemon` 退回一次性进程。
- 关闭时 `context.close()` 后直接 `proc.kill()`，不等 `browser.close()` 的 7 s。
- 失败兜底：端口占用/Edge 更新/崩溃 → 自动 kill 残留进程并冷启动一次。

### 5.5 定向验证与结果缓存

- `--view map --ctx desktop,mobile`：只跑目标视图，0.9 s；调试单视图时用。
- 缓存键 `(html_sha256, ctx, view)`：`--update` 只改数据时，未变视图的结构断言直接复用（~0.5 s）。
- `--changed`（配合 git diff）：只跑受影响的视图。

### 5.6 断言 parity：先建变异夹具，再换实现

把每条断言做成"应当失败"的坏样本，新旧验证器都要抓到，且失败码一致：

| 夹具 | 预期失败码 |
|---|---|
| 删掉 `window.__report` 赋值 | `HOOK_MISSING` |
| 表格 tbody 清空 | `TABLE_EMPTY` |
| `#map` 容器存在但无 leaflet | `MAP_NO_LEAFLET` |
| `.c` 无 canvas / 0×0 | `CANVAS_MISSING` / `CANVAS_ZERO` |
| 触控目标 40×40 | `TAP_SMALL` |
| 打印时 `.view` 隐藏 | `PRINT_HIDDEN` |
| 注入外链 | `EXTERNAL_REQUEST` |
| `L.layerGroup` + `getBounds` | `LAYERGROUP_BOUNDS` |
| `L.geoJSON` 未 `toGCJ` | `GCJ_RAW_GEOMETRY` |
| 受限模式横幅缺失/名称错 | `WX_BANNER` / `WX_NAME` |
| 视频 error | `VIDEO_ERROR` |
| 离线横幅不显示 | `OFFLINE_BANNER` |

原型已发现一个真实缺陷：`[data-hook-error]` 是全局查询，一个红卡会被算成 6 个视图失败 → 必须限定在 `#view-<id>` 内。这类问题只有做 parity 才会暴露。

### 5.7 参考实现骨架（约 40 行核心）

```python
async def run(browser, url, name, kw, deep):
    ctx = await browser.new_context(**kw)
    await ctx.route("**/*", block_external)          # 只放行 file:/data:/blob: 与高德底图
    page = await ctx.new_page()
    page.on("pageerror", collect); page.on("console", collect)
    await page.goto(url)
    await page.wait_for_function("typeof window.__report === 'object'", timeout=3000)
    shell = await page.evaluate(SHELL_PROBE)          # 一次往返拿全部外壳指标
    for vid in views if deep else views[:1]:
        await page.evaluate("(v) => __report.showView(v)", vid)
        await page.evaluate(RENDER)                   # 双 rAF，替代 200ms sleep
        info = await page.evaluate(VIEW_PROBE, vid)   # 一次往返拿全部视图指标
        fails += judge(name, vid, info)
    if need_shot: await shot(page, name, ...)
    await ctx.close()

async with async_playwright() as pw:
    browser = await pw.chromium.connect_over_cdp(DAEMON_URL)
    await asyncio.gather(*[run(browser, url, n, kw, deep) for n, kw, deep in CONTEXTS])
```

要点：**每个视图只做 1 次 `evaluate`**（现在 6–8 次 locator/evaluate 往返）；把所有指标塞进一个 JS 探针，Python 侧只做判断。

---

## 6. P2：单命令 + 文本诊断 + 预检（2 天）

**落地状态（2026-12-12）：部分落地**。「一条命令 + 失败项修复建议（`hint_for`）+ 体积/耗时分解 + `--json`」已并进 `scripts/ship_report.py`；原方案里的独立 `sht` 子命令族（`data`/`lint`/`dev`/`shots`/`final`）、`preflight.py` 规则表、`diagnose.json` **没有单做**——理由是 P3 的生成期校验把"数据/字段错"提前到了写规格时，而构建期错误由 `check` 的 20 多条规则覆盖，再加一层预检的边际收益不足以抵消多一个入口的学习成本。下面保留原方案作为后续可选方向。

### 6.1 `sht` CLI

| 命令 | 作用 | 耗时 |
|---|---|---|
| `sht new <dir> --title ...` | 脚手架：`report.json` + `media/` + `views.json` 模板 | <0.1 s |
| `sht data` | 预检 + 数据字典 + 建议 | <0.1 s |
| `sht lint` | 源码扫描（JS 词法 + HTML 规则），输出 `file:line` | <0.1 s |
| `sht dev` | lint + data + build + check + verify + 诊断 | 2.0–3.0 s |
| `sht dev --view map --ctx desktop,mobile` | 定向 | 0.9 s |
| `sht shots` | 3 张 + 拼图 | ~1 s |
| `sht final --out dist` | 打印检查 + 体积 + 命名 + 复制 | ~2 s |
| `sht serve` | 启停 daemon | 3.5 s 一次 |
| `sht bench` | 跑基准任务 | — |
| `sht doctor` | playwright/Edge/Pillow/ffmpeg 自检 | <1 s |

退出码：`0` 通过、`1` 失败、`2` 环境缺失（沿用现有约定）。

### 6.2 诊断输出（替代看图）

`diagnose.json`：

```json
{
  "ok": false, "elapsed_ms": 1900, "file": "dist/进贤县_v0.1_20261212.html", "bytes": 1298601,
  "failures": [
    {"ctx": "mobile", "view": "map", "code": "CANVAS_ZERO",
     "selector": "#map canvas", "actual": "0×0",
     "hint": "地图在隐藏视图里初始化；改为 showView 之后再 init，或在 beforeprint 里先加 printing 类",
     "src": "business.js:102"},
    {"ctx": "desktop", "view": "chart", "code": "TABLE_EMPTY",
     "selector": "#t-rain tbody", "actual": "0 行",
     "hint": "P.rain 不存在（P.rainfall 才有）；preflight 已提示",
     "src": "views.html:44"}
  ],
  "views": [
    {"id": "overview", "height": 1830, "content_ratio": 0.72, "overflow_x": 0, "blank_ratio": 0.18, "kpi": 4, "tables": [12, 8]}
  ],
  "shots": ["shots/desktop.png", "shots/mobile.png"],
  "needs_eyes": false
}
```

文本渲染（agent 读这个，不读图）：

```
✗ 2 项失败（1.9s, warm）
  [mobile]  map    CANVAS_ZERO   #map canvas 0×0        → 隐藏时初始化；business.js:102
  [desktop] chart  TABLE_EMPTY   #t-rain tbody 0 行      → P.rain 不存在；views.html:44
布局：overview 高 1830 / 内容占比 0.72 / 留白 0.18；mobile 无溢出
看这里：shots/desktop.png（只有 2 张）
```

`needs_eyes` 的判定：只有"布局指标全部正常但用户观感仍需确认"或"渲染类失败"才为 true；断言类失败一律 false。

### 6.3 把"好不好看"变成可判定指标

每视图输出：内容高度、内容占视口比、横向溢出、留白比、最长文本宽度、被裁剪文本、元素重叠对。
阈值告警：内容高度 < 0.6×视口（单薄）、留白 > 0.45（空洞）、表格列 > 6（手机溢出）、文本 overflow（截断）。
这些指标能替代大部分"看一眼觉得空/挤"的微调轮次；最终仍保留一次人眼看拼图。

### 6.4 数据预检规则（`sht data`）

| 规则 | 例子 | 防的返工 |
|---|---|---|
| payload 顶层禁 `meta` | 直接报错 | 已踩过（乐平） |
| 路径存在性 | `views.json` 引用的 `P.stats.area` 不存在 | 运行时红卡 |
| 数值合法性 | NaN/null/字符串数字/负面积 | 图表空白 |
| 经纬度范围与顺序 | 江西 lon 108–118 / lat 24–31；lat>60 视为颠倒 | 点位跑到境外 |
| 日期格式 | `2026-1-1` → 统一 ISO | 排序错乱 |
| 重复 id | 站点 code 重复 | 抽屉串数据 |
| 表格列数 | >6 列警告（手机横向溢出） | verify 才发现的溢出 |
| 空数组/空表 | `towns: []` 警告 | TABLE_EMPTY |
| 字符串长度 | KPI 值 >12 字警告 | 卡片换行 |
| 媒体 | 文件缺失 / >15 MB / 时长 / 编码 | 漏传 `--media` 的红卡 |
| GeoJSON | 无 geometry / 坐标越界 / 面积 0 / 环未闭合 | 地图空白 |

输出格式：`✓ 数据 12 项检查通过` 或 `✗ 3 项需处理` + 每项 `path` + 建议。

### 6.5 错误定位到源文件

现在 check/verify 只认产物（1.7 MB 单行/长行 HTML），报"第 980 行"。两条改造：

1. `sht lint` 直接扫 `views.html` / `business.js`，同一套规则，报 `business.js:102`。
2. build 时给每个插入块打标记 `<!--@src business.js:102-->`；verify 的失败经标记反查回源文件行。

### 6.6 SKILL.md 瘦身（135 行 / 19 KB → ~70 行）

新结构（每条命令 + 期望输出 + 失败怎么办）：

```
1. sht new  → 2. 填 report.json / views.json → 3. sht data → 4. sht dev
5. 修到绿（看文本诊断，不看图）→ 6. sht shots 看一张拼图（美观微调 ≤2 轮）
7. sht final → 8. 命名发布
```

细则拆到 `reference/`：`blocks.md`（block 语法）、`troubleshooting.md`（失败码 → 修法）、`media.md`（转码/体积）、`design.md`（配色/字体/留白规则）。
"禁止事项"写进执行卡：不写一次性截图脚本；不逐张读图；不在 `sht data` 通过前开浏览器；不手写 kpi/table/chart 布局。

---

## 7. P3：声明式视图规格（3 天）

**落地状态（2026-12-12）：已实现**，代码在 `scripts/gen_views.py`（生成器 + 生成期校验）、`templates/blocks.js`（九种块的运行时）、`examples/spec/`（夹具与演示）。**权威 schema 以 `examples/spec/views.json` 与 `gen_views.py` 顶部注释为准**，与下面草案的差异：

| 草案 | 落地实现 | 原因 |
|---|---|---|
| `view.title` | `view.label`（tab 文字） | 与外壳 `VIEWS` 的现有字段一致，少一层映射 |
| 输出 `hooks.gen.js` | 输出 `business.js`（`VIEWS`/`MEDIA_SRC`/`HOOKS` 整段） | 直接替换骨架 BUSINESS 区，不需要第二套约定 |
| `calc` 单 formula | `inputs[]` + `outputs[]`（每个 output 自带 `formula/unit/digits`） | 一个视图里常要同时给「洪峰模数」「径流系数」两个结果 |
| `map.geo: true` | `map.geo: "<payload 路径>"`、`points: "<路径>"`、`popup: [{key,label,unit,digits}]`、`legendNote`、`hint`、`typeKey` | 生成期要能校验 geo/points 真的存在，不能只给布尔 |
| — | 每个 block 生成时自动补 `dom` 字段（容器 id） | 生成器与 `blocks.js` 的唯一约定：R() 按 `dom` 取容器，任何块类型都不会取错 |
| — | 文本禁 `</script` / `<!--`；`notes` 标签白名单；媒体块只能挂一个元素；一个文档只能一张地图 | 这些错误会截断内联脚本或让 verify 静默失败，必须在生成期拦住 |

### 7.1 `views.json`（草案；实际写法以 `examples/spec/views.json` 为准）

```json
{
  "views": [
    {"id": "overview", "title": "总览", "blocks": [
      {"type": "kpi", "items": [
        {"label": "流域面积", "path": "stats.area", "unit": "km²", "digits": 0},
        {"label": "雨量站", "path": "stats.n_stations", "unit": "个"}]},
      {"type": "table", "path": "towns", "caption": "表1 各乡镇基本情况",
       "columns": [{"key": "name", "label": "乡镇"}, {"key": "area", "label": "面积", "unit": "km²", "digits": 1}],
       "total": true}
    ]},
    {"id": "map", "title": "水系", "blocks": [
      {"type": "map", "geo": true, "points": "stations", "label": "name", "popup": ["name", "level"]}]},
    {"id": "chart", "title": "降水", "blocks": [
      {"type": "chart", "kind": "line", "x": "months",
       "series": [{"path": "rain", "name": "月降水"}], "yName": "mm"}]},
    {"id": "calc", "title": "换算", "blocks": [
      {"type": "calc", "inputs": [{"id": "q", "label": "流量", "unit": "m³/s", "value": 120}],
       "formula": "q*3600*24/10000", "unit": "万m³", "digits": 1}]}
  ]
}
```

### 7.2 block 覆盖矩阵

| block | 覆盖场景 | 生成内容 |
|---|---|---|
| `kpi` | 首屏指标 | 卡片行 + 数字格式 |
| `table` | 清单/统计表 | 表格 + 合计行 + 数字右对齐 |
| `chart` | 过程线/柱状/多轴 | ECharts option + resize + 打印重绘 |
| `map` | 河系/站点/面 | Leaflet + `toGCJ` + `featureGroup` + fitBounds + 离线横幅 |
| `figure` | 图片/视频 | 懒加载 + 说明 + 打印占位 |
| `notes` | 结论/说明 | 富文本块（受限标签） |
| `steps` | 流程/时间线 | 列表/时间轴 |
| `calc` | 简单换算 | 输入 + 公式 + 结果（无 JS 手写） |
| `raw` | 逃生口 | 自定义 HTML/JS，照旧验证 |

目标覆盖真实任务的 ≥85% 视图；剩下 15% 用 `raw`，不强行抽象。

### 7.3 生成器

- 输入 `views.json` + 数据，输出：
  - `views.html`：`<section class="view" id="view-map">…` + 底部 tabbar 项；
  - `hooks.gen.js`：每个 block 调 `BLOCKS.render(el, spec, P)`；
  - `blocks.js`：一次性写好、单测覆盖的运行时。
- 校验：`sht data` 检查每个 `path` 可解析；解析失败在构建期报 `views.json:12`，不进浏览器。
- 兼容 ES2017（禁用 `?.`/`??`），沿用现有 `check` 规则。

### 7.4 示例迁移对比

`examples/xiushui` 6 视图：

| 项 | 现在 | 规格化后 |
|---|---|---|
| views.html | 95 行 | 生成（0 行手写） |
| business.js | 189 行 | 0 行（calc 用 `calc` block） |
| views.json | — | ~65 行 |
| 单测 | 覆盖 business.js 行为 | 覆盖 blocks.js（一次写对） |

### 7.5 预期收益 vs 实测

- agent 输出 token 从 ~6k 降到 ~1.5k（少写 4/5 代码）——**实测**：`examples/spec` 全部内容 = `views.json`（~120 行声明）+ `payload.json`，业务 JS 0 行；对照 `examples/xiushui` 的 `views.html` 95 行 + `business.js` 189 行；
- 红卡/GCJ/layerGroup/空表类错误**在结构上消失**——**实测**：首轮端到端只暴露了一个生成器自身的 id 约定 bug（`dom`），修完后同一份规格直接全绿；`gen_views.py` 的 31 项单测覆盖了字段拼错、长度不匹配、公式变量不存在、标签越界等 15 类错误，全部在生成期报「views[i]「id」.blocks[j](kind)」定位；
- 布局由模板固定，不再每份成果重新设计 → 消灭"审美微调"轮次——**部分**：9 种块的排版固定，但配色/信息取舍仍会各花心思，止损规则（≤2 轮）照旧适用；
- 端到端实测：`ship_report.py --spec` 一条命令 **8.5 s**（组装 0.0 + 自检 0.2 + 完整验证 8.3，冷启 Edge），产物过与手写路线**同一套** verify；
- 代价：模板化后个性弱 → 用 2 套皮肤 + `raw` 逃生口保留差异（`raw` 块支持原样 HTML 与内联 JS，仍受同一套 check/verify 约束）。

---

## 8. P4：测试与基准（1 天）

### 8.1 回归 450 s → <60 s

- verify 提速后自然降到 ~120 s（9 次 verify × 2.5 s + 其余）；
- 测试模块并行（`pytest -n auto` 或 unittest 分模块 `multiprocessing`），浏览器测试共享一个 daemon；
- `test_skeleton.py` 的 5 次单独 `chromium.launch` 改为共享 browser/context；
- 保留 `SHT_REQUIRE_BROWSER=1` 的硬失败语义。

### 8.2 基准任务

`bench/tasks/{small,medium,large}`：

| 任务 | 内容 | 用途 |
|---|---|---|
| small | 1 屏 KPI + 1 表 | 验证"1 分钟出成果" |
| medium | 3 视图 + 地图 + 折线 | 验证常规任务 |
| large | 6 视图 + 媒体 + 计算 | 对齐 72 min 那类任务 |

计时协议：每个任务跑 3 次，记录 `sht dev` 墙钟、轮次、失败码数量；同时对 DSH 会话日志做阶段归因（`session.v4.jsonl.zstd` 用 `compression.zstd` 解），输出"数据/编写/验证/看图/交付"各占多少。

---

## 9. 排期

| 阶段 | 内容 | 工期 | 交付 |
|---|---|---|---|
| P0 | 基准任务 + 变异夹具 + 会话日志解析脚本 | 0.5 d | 可复现基线 |
| P1 | 验证器：并行、条件等待、截图策略、daemon、诊断、parity | 1.5 d | verify 31.4→≤3 s |
| P2 | `sht` CLI、preflight、lint、源映射、SKILL 瘦身 | 2 d | 单命令 2–3 s，轮次下降 |
| P3 | `views.json` + blocks + 示例迁移 + 文档 | 3 d | 编写量 -70% |
| P4 | 测试并行、基准复测、调优 | 1 d | 指标验收 |

合计 ~8 人日（1.5–2 周，按半天投入）。

---

## 10. 风险与回退

| 风险 | 影响 | 对策 |
|---|---|---|
| 断言漏移植 | 假绿 | 变异夹具 100% 捕获；保留旧 verify 一个版本作 `--legacy` |
| 并行在低配机器退化 | 反而更慢 | 并发数 = `min(6, cpu//2)`；不足则退化为串行 |
| daemon 端口/崩溃/Edge 更新 | 卡住 | 握手 + TTL + 自动 kill 重启 + `--no-daemon` |
| 规格抽象过度 | 表达力不足 | 只覆盖高频 block；`raw` 逃生口；先迁移示例验证 |
| 模板化导致千篇一律 | 观感下降 | 2 套皮肤 + 主题变量；保留手写布局能力 |
| SKILL.md 瘦身丢知识 | 犯错 | 内容移 `reference/` 不删除；真实任务回归 |
| 截图减少漏掉视觉问题 | 质量下降 | 布局量化指标兜底 + 交付时人眼一次 |

---

## 11. 附录：测量原始数据

**A. 逐上下文页面加载（旧 verify，串行）**：desktop 2.87 s、mobile 1.19、wechat 1.13、qq 1.11、qzone 1.12、dark 1.11、nojs 0.19 → 合计 8.5 s。

**B. 原型（并行 + 单次探针 + 3 张截图）**：
- 冷启动一轮 13.0 s（launch 3.03 / gather 8.98 / close 6.6）；
- 热态第一轮 3.9 s，第二轮 2.3 s；
- 定向 2 上下文 × 1 视图 0.9 s；
- 失败检出：漏媒体的坏产物上报红卡、空表、console.error。

**C. 组合单轮**：build 0.05 s + check 0.18 s + verify 1.82 s ≈ 2.05 s（热态）。

**D. 回归**：114 tests / 450.4 s；其中 9 次 `v.verify()`、5 次单独 launch。

**E. 原型位置**：`%TEMP%\shtbench\fastverify.py`（一次性原型，未入库；P1 按其结构重写为 `scripts/verifyd.py`）。

> 注：1.8–2.3 s 是"已移植约 85% 断言"的原型数字；P1 的验收线是"100% 断言 + 变异夹具全绿"的前提下 ≤3 s。
