# single-html-report

把一份专业成果（调研方案、统计、图册、少量计算）做成**一个 HTML 文件**：零外链、离线可用、电脑和手机都能开、带交互（地图、图表、详情抽屉、音视频）。为 AI 编码助手（pi / Claude Code 等）设计的 skill，也可以当普通脚本工具用。

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

| 桌面 | 手机 |
|---|---|
| ![总览](docs/screenshots/desktop-overview.png) | <img src="docs/screenshots/mobile-map.png" width="260" alt="手机地图"> |

更多截图：[docs/screenshots](docs/screenshots)（地图、图表、详情抽屉）

## 为什么

- **一个文件就是全部**：数据、代码、库、图片、音视频都在里面，没有外部依赖。发文件、发链接都行，对方不用装任何东西。
- **AI 现写的网页质量靠运气**：这个项目把规范、静态自检、浏览器自动化验证做成三件套，让 AI 按规范生成的成果有**质量底线**——零外链、手机适配、微信预览降级、体积预算、页脚署名全部由脚本强制保证。
- **发文件 = 只读版，发链接 = 完整版**：微信/QQ 里直接点开 .html 文件会被当"文件预览"（不运行脚本），所以文件会显示一条"请用浏览器打开"的提醒；放到服务器/网盘发链接则完整交互。这是实测得出的分发规则，skill 已经内置处理。

## 特性

- **零外链、离线可用**：Leaflet + ECharts 本地内联，CSP `connect-src 'none'` 自证离线；在线底图（高德卫星/街道，GCJ-02 自动转换）需联网，无网时有提示
- **手机优先**：底部导航、全屏抽屉、返回键关抽屉、触控目标 ≥ 44px、`dvh` 带 `vh` 回退、禁长按菜单
- **微信 / QQ / 钉钉类 App 内置浏览器**自动识别并提示；文件预览模式下只显示纯 HTML 提醒
- **渐进增强**：脚本没启动时外壳全部隐藏，只剩提醒；启动后地图/图表在首次进入视图时才初始化；打印前自动初始化全部视图
- **数据与代码分离**：换数据只替换数据块并递增版本（`--update`），代码不动
- **声明式规格（可选）**：视图写进 `views.json`（九种块），`gen_views.py` 生成模板并在生成期把每个字段路径对着 payload 校验一遍；不需要逐站抽屉这类自定义交互时，业务代码 0 行就能出成品
- **两层自检**：`check_single_html.py`（外链、CSP、语法基线、体积、元信息、预览外壳…）+ `verify_single_html.py`（playwright 驱动 Edge：桌面/手机/微信/QQ/Q空间/深色/无脚本七类上下文，按视图截图拼成一张 `contact-sheet.jpg`，并断言画布尺寸、表格非空、触控尺寸、真实点击）
- 体积预算：单段视频 ≤ 15 MB、媒体合计 ≤ 20 MB、整文件 ≤ 30 MB（手机内存）；视频以 Blob URL 播放，解码后释放 base64 文本

## 快速开始

### 作为 AI skill

把仓库放到 AI 的 skills 目录（例如 `~/.agents/skills/single-html-report` 或 `~/.pi/agent/skills/`），然后对 AI 说：

> 把《XX 成果》做成单文件 HTML

AI 会按 [`SKILL.md`](SKILL.md) 的流程：读数据 → 复制骨架 `templates/skeleton.html` → 填 `PAYLOAD` 与视图 → 组装 → 静态自检 → 浏览器验证 → 命名输出。

### 作为脚本工具

```bash
# 一条命令：组装 → 自检 → 浏览器验证 → 中文报告（体积、ERROR/WARN、失败项修复建议、拼图、耗时）
python scripts/ship_report.py --template template.html --payload data.json --geo rivers.geojson \
    --media img-x=map.webp --media v-x=video.mp4 --title "成果名" --version 0.1 --author "作者" --out dist

# 反复微调：起一次常驻服务（浏览器与页面解析只付一次钱），之后每轮加 --use
python scripts/ship_report.py --serve 8791          # 后台跑
python scripts/ship_report.py ... --out dist --fast --use 8791

# 分步用法
python scripts/build_single_html.py --template template.html --payload data.json --geo rivers.geojson \
    --media img-x=map.webp --media v-x=video.mp4 --title "成果名" --version 0.1 --author "作者" --out dist

# 静态自检（ERROR 必须为 0）
python scripts/check_single_html.py dist/成果名_v0.1_20260101.html

# 浏览器自动化验证（需 playwright + 系统 Edge；确定性离线，内网也能跑）
python scripts/verify_single_html.py dist/成果名_v0.1_20260101.html --shots shots

# 换数据不换代码
python scripts/build_single_html.py --update 旧.html --payload 新.json --bump patch --out dist

# 声明式规格：视图写进 views.json（九种块），业务代码 0 行
python scripts/gen_views.py --spec views.json --payload data.json --out build/spec        # 生成 + 校验
python scripts/ship_report.py --spec views.json --payload data.json \
    --title "成果名" --version 0.1 --author "作者" --out dist                            # 一条命令出成品
```

依赖：Python 3.8+（标准库）；`verify` 需要 `pip install playwright` 和本机 Edge。

速度（本机 i7-12700 / 无头 Edge / 1.7 MB 产物）：完整验证把 7 个上下文改成**并发**，冷启约 **8 s**（Edge 启动 ~2.5 s + 首次解析 ECharts ~2.5 s 是固定成本），常驻服务热跑 **3.6–4.3 s**，`--fast`（桌面 + 手机）热跑 **3.1 s**。旧版串行 + 固定 sleep 是 31 s。

## 示例

[`examples/xiushui`](examples/xiushui)：修水水系成果示例——13 条河道、7 个测站、汛期水位流量降水过程、洪水要素摘录、地图/图表/表格/音视频/计算六个视图。

[`examples/spec`](examples/spec)：规格路线示例——只有 `views.json` + `payload.json`，5 个视图 10 个块、业务代码 0 行，一条 `ship_report.py --spec` 命令出成品。九种块：`kpi / table / chart / map / figure / notes / steps / calc / raw`。

> 示例中的**数据为合成示意**：河道线、站名、站码是公开基础地理信息；测站坐标已沿河道平移，水位/流量/降水由 [`make_synthetic_data.py`](examples/xiushui/make_synthetic_data.py) 按真实量级参数化生成，不代表任何实测资料。

示例模板由骨架生成（`views.html` + `business.js` → `make_template.py`），也是"业务段怎么写"的参考。

## 目录

```
SKILL.md                 规范正文：工作流、外壳/数据/媒体/地图规则、手机清单、checklist
templates/skeleton.html  骨架：外壳 + 预览提醒 + 受限模式 + HOOKS/MEDIA_SRC 约定
templates/blocks.js      视图块运行时（九种块的渲染/缩放/换肤），由 gen_views.py 内联
scripts/
  ship_report.py         一条命令：组装 + 自检 + 验证 + 中文报告（--serve 常驻加速、--spec 规格模式）
  gen_views.py           views.json → views.html + business.js + template.html（生成期校验字段路径）
  build_single_html.py   组装 / --update 就地换数据
  check_single_html.py   静态自检
  verify_single_html.py  浏览器自动化验证（七类上下文并发）
  simplify_geojson.py    Douglas-Peucker 几何简化
vendor/                  Leaflet 1.9.4、ECharts 5.5.1（本地内联，许可见 VERSIONS.md）
examples/xiushui/        回归样例（手写路线，合成数据）
examples/spec/           回归样例（规格路线：views.json + payload.json，无业务 JS）
tests/                   unittest，含样例重建与浏览器验证
docs/                    设计要点、第三方审查记录、效率改造方案与截图
```

## 开发

```bash
SHT_REQUIRE_BROWSER=1 python -m unittest discover -s tests -v   # 约 2 分钟；缺 playwright 直接报错
powershell -NoProfile -ExecutionPolicy Bypass -File publish.ps1 -Test   # 跑回归 → 发布到 ~/.agents/skills → SHA-256 校验
```

规则由来见 [`docs/design-notes.md`](docs/design-notes.md)；一次完整的第三方审查及其处理见 [`docs/optimization-review-2026-12-09.md`](docs/optimization-review-2026-12-09.md)。

## 许可

MIT。`vendor/` 内的 Leaflet（BSD-2-Clause）与 ECharts（Apache-2.0）保留各自许可。
